"""Runs after -> baseline one after another (before is complete); finished cases are kept (the runner resumes).
guarded.py --trial 10: only that many new cases of "after", then it stops. Every 5 s it logs temperature and power to results/dev/seed4251/temperature_3.csv and pauses the run (as Ctrl-C) for:
  hot       GPU > 85 C twice in a row, or Windows' heat sensor (zone) > 85 C once, or either unreadable 4 times -> after the current case
  too hot   GPU >= 90 C -> at once (that case is run again)
  no mains  charger unplugged -> after the current case, at once under 30 % battery
  disk      C: under 20 GB -> at once
  break     5 minutes after every 30 minutes of running -> after the current case
The first start needs 90 % battery, later ones 50 %. While it runs, the processor's turbo is off; restored at the end.
Never starts by itself after a shutdown.
Goes on when: GPU <= 65 C, zone < 70 C, on mains, C: over 22 GB."""
import argparse, json, os, re, shutil, signal, subprocess, sys, threading, time
from pathlib import Path
R = Path(__file__).resolve().parents[2]; D = R / "results/dev/seed4251"
HOT, TOO_HOT, COOL, ZONE_HOT, ZONE_COOL, STOP, GO, WAIT_H = 85, 90, 65, 85, 70, 20, 22, 12
RUN_S, BREAK_S, BATTERY_FIRST, BATTERY_LATER = 1800, 300, 90, 50
PS = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
now = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
say = lambda *a: print(now(), *a, flush=True)


def ask(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30, cwd="/mnt/c").stdout.strip()
    except Exception:
        return ""


class Sensors:
    """One PowerShell stays open and sends the heat sensor every 4 s (starting a new one each time would itself heat the processor)."""
    def __init__(self):
        self.zone, self.zone_at = None, 0
        loop = "while($true){[Console]::Out.WriteLine((Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation).HighPrecisionTemperature);[Console]::Out.Flush();Start-Sleep 4}"
        self.p = subprocess.Popen([PS, "-NoProfile", "-Command", loop], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd="/mnt/c")
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        for line in self.p.stdout:
            if line.strip().isdigit():
                self.zone, self.zone_at = round(int(line) / 10 - 273.15, 1), time.time()

    def close(self): self.p.terminate()

    def __call__(self):
        g = [float(x) for x in re.findall(r"[\d.]+", ask(["nvidia-smi", "--query-gpu=temperature.gpu,clocks.gr,power.draw", "--format=csv,noheader,nounits"]))]
        g = g if len(g) == 3 else [None] * 3
        p = Path("/sys/class/power_supply")
        return {"gpu": g[0], "mhz": g[1], "watt": g[2], "zone": self.zone if time.time() - self.zone_at < 30 else None, "mains": (p / "AC1/online").read_text().strip() == "1",
                "battery": int((p / "BAT1/capacity").read_text()), "c_gb": round(shutil.disk_usage("/mnt/c").free / 2**30, 1)}


class Turbo:
    """with Turbo(): the processor's turbo is off on mains power, afterwards the old values are back.
    The old values are kept in turbo_before.json until then, so a shutdown during a run cannot lose them (guarded.py --restore-turbo).
    Measured: the well-known "maximum processor state 99 %" alone does nothing here, because it does not reach the fast cores."""
    OFF = {"PERFBOOSTMODE": 0, "PROCTHROTTLEMAX": 99, "PROCTHROTTLEMAX1": 99}

    def __init__(self, keep=None): self.keep = keep or D / "turbo_before.json"

    def cfg(self, *a): return ask(["/mnt/c/Windows/System32/powercfg.exe", *a])

    def get(self, name):
        m = re.search(r"Current AC Power Setting Index: 0x([0-9a-f]+)", self.cfg("/qh", "SCHEME_CURRENT", "SUB_PROCESSOR", name))      # h: hidden ones too
        return int(m[1], 16) if m else None

    def set(self, values):
        for n, v in values.items(): self.cfg("/setacvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", n, str(v))
        self.cfg("/setactive", "SCHEME_CURRENT")
        got = {n: self.get(n) for n in values}
        say("processor settings now:", got)
        return got == values

    def __enter__(self):
        if not self.keep.exists():
            old = {n: self.get(n) for n in self.OFF}
            if None in old.values(): sys.exit(f"cannot read the processor settings: {old}")
            self.keep.write_text(json.dumps(old))
        say("processor settings before:", self.keep.read_text())
        if not self.set(self.OFF):
            self.restore(); sys.exit("turbo could not be switched off")

    def restore(self):
        if self.keep.exists():
            ok = self.set(json.loads(self.keep.read_text())); say("turbo restored:", ok)
            if ok: self.keep.unlink()

    def __exit__(self, *_): self.restore()


class Judge:
    """decide(reading) -> (None | 'case' | 'now', why)"""
    def __init__(self): self.hot = self.blind = 0

    def __call__(self, s):
        g, z = s["gpu"], s["zone"]
        self.hot = self.hot + 1 if g is not None and g > HOT else 0
        self.blind = self.blind + 1 if g is None or z is None else 0
        if s["c_gb"] < STOP: return "now", f"C: {s['c_gb']} GB free"
        if g is not None and g >= TOO_HOT: return "now", f"GPU {g} C"
        if not s["mains"]: return ("now" if s["battery"] < 30 else "case"), f"no mains power, battery {s['battery']} %"
        if self.hot >= 2 or (z is not None and z > ZONE_HOT): return "case", f"hot: GPU {g} C, zone {z} C"
        if self.blind >= 4: return "case", "temperature unreadable"
        return None, ""


def may_start(s, battery=0):
    why = [t for bad, t in ((s["c_gb"] < GO, f"C: {s['c_gb']} GB free"), (s["gpu"] is None or s["gpu"] > COOL, f"GPU {s['gpu']} C"),
                            (s["zone"] is None or s["zone"] >= ZONE_COOL, f"zone {s['zone']} C"), (not s["mains"], f"no mains power, battery {s['battery']} %"),
                            (s["battery"] < battery, f"battery {s['battery']} %, needs {battery} %")) if bad]
    return ", ".join(why)


def cases(folder):
    return sum(p.read_bytes().count(b"\n") for p in Path(folder).glob("*/episodes.jsonl"))


def part(name, cmd, sensors, every=5, wait_h=WAIT_H, d=D, quick=1, trial=None, run_s=RUN_S, break_s=BREAK_S):
    def read():
        s = sensors()
        f = d / "temperature_3.csv"
        new = not f.exists()
        with open(f, "a") as h:
            if new: h.write("at,part," + ",".join(s) + "\n")
            h.write(f"{now()},{name}," + ",".join(str(v) for v in s.values()) + "\n"); h.flush(); os.fsync(h.fileno())
        return s
    first, goal, rest = True, trial and cases(d / name) + trial, 0
    while True:
        t0, told = time.time(), ""
        while why := may_start(read(), BATTERY_FIRST if first else BATTERY_LATER) or ("planned break" if time.time() < rest else ""):
            if not told: say(name, "waits:", why); told = why
            if time.time() - t0 > wait_h * 3600: say(name, "GAVE UP waiting:", why); return None
            time.sleep(every)
        say(name, "starts, finished cases:", cases(d / name))
        judge, sent, want, n0, first, begun, planned = Judge(), False, None, 0, False, time.time(), False
        with open(d / f"{name}.out", "a") as f:
            p = subprocess.Popen(cmd, cwd=R, stdout=f, stderr=subprocess.STDOUT, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler))
        next_read = 0
        while p.poll() is None:
            if time.time() >= next_read:
                next_read = time.time() + every
                do, why = judge(read())
                if do and not want: say(name, f"will pause ({'after this case' if do == 'case' else 'at once'}):", why); want, n0 = do, cases(d / name)
                elif do == "now": want = do
                elif not want and time.time() - begun > run_s: say(name, "planned break after this case"); want, n0, planned = "case", cases(d / name), True
            if not want and trial and cases(d / name) >= goal: want, n0 = "case", goal - 1
            if want and not sent and (want == "now" or cases(d / name) > n0):
                p.send_signal(signal.SIGINT); sent = True
            time.sleep(quick)
        if not sent: say(name, "ended, exit", p.returncode, "finished cases:", cases(d / name)); return p.returncode
        say(name, "paused, finished cases:", cases(d / name))
        if trial and cases(d / name) >= goal: return "trial"
        rest = time.time() + (break_s if planned else 0)


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("--trial", type=int); a.add_argument("--restore-turbo", action="store_true"); a = a.parse_args()
    if a.restore_turbo: sys.exit(Turbo().restore())
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    s = ["--suites", "results/dev_suites/seed4251", "--out"]; run = ["nice", "-n", "5", "scripts/run_dev.sh"]
    sensors = Sensors(); time.sleep(8)
    try:
        told = False
        while (b := sensors()["battery"]) < BATTERY_FIRST:          # turbo stays on until the run can start
            if not told: say(f"waits for the battery: {b} %, needs {BATTERY_FIRST} %"); told = True
            time.sleep(30)
        with Turbo():
            for name, more in (("after", ["vla", *s, "results/dev/seed4251/after", "--flags", "vla_steady_still,vla_arm_gate"]), ("baseline", ["baseline", *s, "results/dev/seed4251/baseline"])):
                r = part(name, run + more, sensors, trial=a.trial)
                if r in (None, "trial"): sys.exit(0 if r else 1)
    finally:
        sensors.close()
