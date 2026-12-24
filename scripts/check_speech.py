#!/usr/bin/env python3
"""Reads made-up orders aloud, lets Whisper understand them, and checks that the robot plans the same steps as from the text. CPU, about 2 min.

Result: results/speech/SUMMARY.md. Development sentences, NOT exam cases.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core.language import parse  # noqa: E402
from subvla_core.speech import Speech  # noqa: E402

PIPES = [{"name": n, "points": [[0, i], [5, i]], "depth_m": 9, "diameter_m": 0.3} for i, n in enumerate("ABCD")]
MAP = {"pipelines": PIPES, "parts": {str(i): {"type": "valve", "position": [i / 2, i % 4]} for i in range(1, 10)}}
SAY = ["Close valve 3.", "Shut valve number eight, please.", "Follow pipeline B.", "Swim along pipeline D and then close valve 1.",
       "Find the leaking flange on pipeline A.", "Track pipe C, locate the leak, then shut valve 4.", "First close valve 2, after that follow pipeline A.",
       "Look for bubbles on line D.", "Before you close valve 6, inspect pipeline B.", "Open valve 5.", "Go right up to the diver.",
       "Survey pipeline A, but do not touch valve 9. Then turn off valve 7."]


def main():
    out, t0, rows, error = ROOT / "results/speech", time.time(), [], None
    out.mkdir(parents=True, exist_ok=True)
    ears = Speech()
    try:
        for text in SAY:
            h = ears.hear(text)
            a, b = parse(text, MAP), parse(h["text"], MAP)
            rows.append({"said": text, "heard": h["text"], "same": (a.answer, a.steps) == (b.answer, b.steps), "wants": [a.answer, a.steps],
                         "audio_s": h["audio_s"], "stt_s": h["stt_s"]})
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    finally:
        ears.close()
    good, stt = sum(r["same"] for r in rows), sorted(r["stt_s"] for r in rows) or [0]
    ok = error is None and good == len(SAY)
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    (out / "summary.json").write_text(json.dumps({"ok": ok, "error": error, "n": len(SAY), "same_steps": good, "commit": commit, "rows": rows}, indent=1))
    (out / "SUMMARY.md").write_text("\n".join([
        "# Spoken orders: Piper voice to Whisper, CPU", f"{time.strftime('%Y-%m-%d %H:%M')}, on top of commit {commit}. Development sentences, clean computer voice, no noise.",
        "", f"- Same plan as from the text: **{good} of {len(SAY)}**" + (f" (stopped: {error})" if error else ""),
        f"- Time to understand: median {stt[len(stt) // 2]} s, longest {stt[-1]} s. Whole run {time.time() - t0:.0f} s", "",
        "| Said | Heard | Same plan | s |", "|---|---|---|---|", *(f"| {r['said']} | {r['heard']} | {'yes' if r['same'] else 'NO'} | {r['stt_s']} |" for r in rows)]) + "\n")
    print((out / "SUMMARY.md").read_text())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
