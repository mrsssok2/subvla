"""Runs inside the speech container (subvla_core/speech.py). One JSON line in, one out. Keeps nothing."""
import json
import sys
import time

import numpy as np


def resample(x, a, b):
    """Linear, after a short average against aliasing."""
    k = max(1, round(a / b))
    x = np.convolve(x, np.ones(k) / k, "same") if k > 1 else x
    return np.interp(np.arange(0, len(x) / a, 1 / b), np.arange(len(x)) / a, x).astype(np.float32)


def main():
    from faster_whisper import WhisperModel
    from piper import PiperVoice
    voice = PiperVoice.load("/tts/piper-lessac.onnx")
    ears = WhisperModel("/stt", device="cpu", compute_type="int8")
    for line in sys.stdin:
        try:
            order = json.loads(line)
            audio = np.concatenate([c.audio_float_array for c in voice.synthesize(order["text"])]).astype(np.float32)
            rate = int(voice.config.sample_rate)
            t0 = time.perf_counter()
            parts, _ = ears.transcribe(resample(audio, rate, 16000), language="en", beam_size=1, temperature=0.0, initial_prompt=order["prompt"],
                                       condition_on_previous_text=False)
            text = " ".join(p.text.strip() for p in parts)
            out = {"text": text, "audio_s": round(len(audio) / rate, 2), "stt_s": round(time.perf_counter() - t0, 2)}
        except Exception as e:
            out = {"error": type(e).__name__}
        print(json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
