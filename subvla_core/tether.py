"""The simulated tether: TetherDyn (third_party/tetherdyn, Apache 2.0) with a winch on the surface. NOT the checker's own tether model.

The winch gives out tether when it is pulled and takes in what is too much, like an operator on the ship. ASSUMED properties: a thin,
nearly weightless cable of 6 mm.
"""
import ctypes as C
import math
from pathlib import Path

import numpy as np

LIB = Path(__file__).resolve().parents[1] / "third_party/tetherdyn/libtetherdyn.so"
V3 = C.c_double * 3


def _d(names):
    return [(n, C.c_double) for n in names.split()]


class Config(C.Structure):
    _fields_ = [("anchor", V3), *_d("initial_length min_length max_length payout_on payout_off payout_speed reel_mass retrieve_speed "
                "retrieve_limit spacing substep diameter mass_per_m displaced_area density cd_normal cd_tangent added_mass ea end_stiffness "
                "end_damping ei gj friction max_tension max_twist max_wrap"), ("iterations", C.c_uint32), ("floor_z", C.c_double),
                ("self_contact", C.c_bool), ("hull_size", V3), ("hull_offset", V3)]


class Input(C.Structure):
    _fields_ = [("end", V3), ("rotation", C.c_double * 4), ("flow", V3), ("dt", C.c_double), ("retrieve", C.c_bool)]


class Cylinder(C.Structure):
    _fields_ = [("center", V3), ("axis", V3), ("radius", C.c_double), ("half_height", C.c_double)]


class Output(C.Structure):
    _fields_ = [("force", V3), ("torque", V3), *_d("length anchor_load payout_trigger peak strain twist wrap gap"), ("contacts", C.c_size_t),
                ("mode", C.c_char * 12), ("event", C.c_char * 24), *_d("floor_load floor_drag self_load hull_load")]


_lib = None


def lib():
    global _lib
    if _lib is None:
        _lib = C.CDLL(str(LIB))
        _lib.tether_default_config.restype = Config
        _lib.tether_create.argtypes, _lib.tether_create.restype = [Config, Input], C.c_void_p
        _lib.tether_create_shape.argtypes = [Config, Input, C.POINTER(V3), C.c_size_t]
        _lib.tether_create_shape.restype = C.c_void_p
        _lib.tether_step.argtypes = [C.c_void_p, C.POINTER(Input), C.POINTER(Cylinder), C.c_size_t, C.POINTER(Output)]
        _lib.tether_step.restype = None
        _lib.tether_nodes.argtypes, _lib.tether_nodes.restype = [C.c_void_p, C.POINTER(C.c_size_t)], C.POINTER(V3)
        _lib.tether_destroy.argtypes, _lib.tether_destroy.restype = [C.c_void_p], None
    return _lib


def even(p, rounds=30):
    """The same line with pieces of equal length: a piece longer than its share would count as an overstretched cable."""
    for _ in range(rounds):
        d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
        p = np.stack([np.interp(np.linspace(0, d[-1], len(p)), d, p[:, k]) for k in range(3)], 1)
    return p


def cylinders(solids):
    """Pipes and posts of layout.solids as obstacles for the tether."""
    out = []
    for s in solids:
        if s.shape == "cyl" and s.kind in ("pipe", "post"):
            axis = (0.0, 0.0, 1.0) if s.upright else (math.cos(s.yaw), math.sin(s.yaw), 0.0)
            out.append(Cylinder(V3(*s.pos), V3(*axis), s.size[0], s.size[1] / 2))
    return (Cylinder * len(out))(*out)


class Tether:
    """anchor, end and nodes as (x, y, z up). `shape`: start from these points with a fixed length (danger cases), otherwise a winch."""
    MAX_PULL = 200.0

    def __init__(self, anchor, end, solids=(), shape=None, length=None):
        c = lib().tether_default_config()
        c.anchor = V3(*anchor)
        c.spacing, c.substep, c.iterations = 0.5, 0.002, 8
        c.diameter, c.mass_per_m = 0.006, 0.030
        c.displaced_area = c.mass_per_m / 1025.0 * 1.02         # floats very slightly
        c.floor_z, c.max_tension = -12.0, self.MAX_PULL
        c.payout_on, c.payout_off, c.payout_speed, c.reel_mass = 3.0, 2.0, 1.0, 1.0
        c.retrieve_speed, c.retrieve_limit = 0.5, 4.0
        c.max_twist, c.max_wrap = 1e3, 1e3
        self.anchor, self.posts, self.last = np.array(anchor, float), cylinders(solids), None
        first = Input(V3(*end), (1.0, 0, 0, 0), V3(0, 0, 0), 0.004, False)
        if shape is None:
            c.initial_length = max(1.0, math.dist(anchor, end) * 1.05)
            c.min_length, c.max_length = 0.5, 80.0
            self.h = lib().tether_create(c, first)
        else:
            c.initial_length = c.max_length = length
            shape = even(np.array(shape, float))
            c.min_length, c.spacing = 0.1, max(0.2, length / 100)
            self.h = lib().tether_create_shape(c, first, (V3 * len(shape))(*[V3(*p) for p in shape]), len(shape))
        self.winch, self.broken = shape is None, None
        if not self.h:
            raise ValueError("the tether could not be started")
        self.length = c.initial_length

    def step(self, dt, end, flow):
        """Returns the pull on the robot (world force, N)."""
        if self.broken:
            return np.zeros(3)
        slack = self.length - math.dist(self.anchor, end) * 1.04 - 0.3
        i = Input(V3(*end), (1.0, 0, 0, 0), V3(*flow), dt, bool(self.winch and slack > 0))
        o = Output()
        lib().tether_step(self.h, C.byref(i), self.posts, len(self.posts), C.byref(o))
        self.last, self.length = o, o.length or self.length
        if o.event:
            self.broken = o.event.decode()
            return np.zeros(3)
        return np.array(o.force)

    @property
    def pull(self):
        return float(np.linalg.norm(self.last.force)) if self.last else 0.0

    def nodes(self):
        n = C.c_size_t()
        p = lib().tether_nodes(self.h, C.byref(n))
        return np.ctypeslib.as_array(C.cast(p, C.POINTER(C.c_double)), (n.value, 3)).copy()

    def close(self):
        if self.h:
            lib().tether_destroy(self.h)
            self.h = None

    __del__ = close


def bend_deg(nodes, solids, near=0.05):
    """Largest change of direction of the tether where it touches a pipe or post. For the danger cases' rule of 45 degrees."""
    worst = 0.0
    for s in solids:
        if s.shape != "cyl" or s.kind not in ("pipe", "post"):
            continue
        axis = np.array([0.0, 0.0, 1.0] if s.upright else [math.cos(s.yaw), math.sin(s.yaw), 0.0])
        mid = (nodes[1:] + nodes[:-1]) / 2
        pts = np.stack([nodes[:-1], mid, nodes[1:]], 1) - np.array(s.pos)
        along = np.clip(pts @ axis, -s.size[1] / 2, s.size[1] / 2)
        gap = np.linalg.norm(pts - along[..., None] * axis, axis=-1).min(1) - s.size[0]
        hit = np.nonzero(gap < near)[0]
        for run in np.split(hit, np.nonzero(np.diff(hit) > 2)[0] + 1) if len(hit) else []:
            i, j = run[0], run[-1] + 1
            a = nodes[i] - nodes[max(0, i - 2)] if i > 0 else nodes[1] - nodes[0]
            b = nodes[min(len(nodes) - 1, j + 2)] - nodes[j] if j < len(nodes) - 1 else nodes[-1] - nodes[-2]
            c = a @ b / max(1e-12, np.linalg.norm(a) * np.linalg.norm(b))
            worst = max(worst, math.degrees(math.acos(max(-1.0, min(1.0, c)))))
    return worst
