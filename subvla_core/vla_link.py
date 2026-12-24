"""Connection to the model server: a Unix socket in a shared folder, because the simulator's container has no network.

One message = 4 bytes length, a JSON head, then the raw arrays. No pickle: a message can only ever be numbers and text.
"""
import json
import os
import socket
import struct
import time

import numpy as np

MAX_BYTES = 50_000_000


class LinkError(Exception):
    """The model server did not answer properly."""


def _read(sock, n):
    out = bytearray()
    while len(out) < n:
        part = sock.recv(min(1 << 20, n - len(out)))
        if not part:
            raise LinkError("connection closed")
        out += part
    return bytes(out)


def send(sock, head, arrays=None):
    arrays = {k: np.ascontiguousarray(v) for k, v in (arrays or {}).items()}
    text = json.dumps({**head, "arrays": [[k, v.dtype.str, v.shape] for k, v in arrays.items()]}).encode()
    sock.sendall(struct.pack(">I", len(text)) + text + b"".join(v.tobytes() for v in arrays.values()))


def receive(sock):
    size = struct.unpack(">I", _read(sock, 4))[0]
    if size > 1_000_000:
        raise LinkError("head too long")
    head, arrays = json.loads(_read(sock, size)), {}
    for name, kind, shape in head.pop("arrays"):
        if kind not in ("|u1", "<f4"):
            raise LinkError("array type")
        n = int(np.prod(shape, dtype=np.int64)) * int(kind[2])
        if not 0 <= n <= MAX_BYTES:
            raise LinkError("array too big")
        arrays[name] = np.frombuffer(_read(sock, n), kind).reshape(shape)
    return head, arrays


def serve(path, policy, ready=lambda: None, stop=lambda: False):
    """policy.names: models. policy.plans(model, text, state, images, n, seed) -> float32 [n, frames, actions]. One client at a time."""
    if os.path.exists(path):
        os.unlink(path)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.bind(path)
        os.chmod(path, 0o666)
        s.listen(4)
        s.settimeout(0.5)
        ready()
        while not stop():
            try:
                c, _ = s.accept()
            except TimeoutError:
                continue
            c.settimeout(None)
            with c:
                try:
                    while True:
                        _answer(c, policy, *receive(c))
                except (LinkError, OSError):
                    pass                        # this client is gone


def _answer(c, policy, head, arrays):
    t0 = time.perf_counter()
    try:
        if head["op"] == "hello":
            return send(c, {"ok": True, "models": sorted(policy.names)})
        state = arrays.pop("state")
        out = np.asarray(policy.plans(head["model"], head["text"], state, arrays, int(head["n"]), int(head["seed"])), np.float32)
        send(c, {"ok": True, "ms": round(1000 * (time.perf_counter() - t0), 2)}, {"plans": out})
    except (LinkError, OSError):
        raise
    except Exception as e:                      # the model failed: tell the pilot, keep serving
        send(c, {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"})


class Client:
    def __init__(self, path, model, wait_s=5.0):
        self.model = model
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(wait_s)
        try:
            self.sock.connect(str(path))
            send(self.sock, {"op": "hello"})
            models = receive(self.sock)[0]["models"]
        except (OSError, KeyError, ValueError) as e:
            self.close()
            raise LinkError(f"no model server ({type(e).__name__})") from None
        if model not in models:
            self.close()
            raise LinkError(f"the server does not have the model {model}")

    def plans(self, text, state, images, n, seed):
        try:
            send(self.sock, {"op": "plans", "model": self.model, "text": text, "n": n, "seed": seed}, {"state": np.asarray(state, np.float32), **images})
            head, arrays = receive(self.sock)
        except (OSError, ValueError) as e:
            raise LinkError(f"no answer ({type(e).__name__})") from None
        if not head.get("ok"):
            raise LinkError(head.get("error", "unknown"))
        return arrays["plans"]

    def close(self):
        self.sock.close()
