"""Runs before -> after -> baseline one after another; finished cases are kept (the runner resumes).
Every 15 s it logs temperature and power to results/dev/seed4251/temperature_2.csv and pauses the run (as Ctrl-C) for:
  hot       GPU > 85 C twice in a row, or Windows' heat sensor (zone) > 85 C once, or either unreadable 4 times -> after the current case
  too hot   GPU >= 90 C -> at once (that case is run again)
  no mains  charger unplugged -> after the current case, at once under 30 % battery
  disk      C: under 20 GB -> at once
Goes on when: GPU <= 65 C, zone < 70 C, on mains, C: over 22 GB."""
import os, re, shutil, signal, subprocess, sys, time
from pathlib import Path
R = Path(__file__).resolve().parents[2]; D = R / "results/dev/seed4251"
HOT, TOO_HOT, COOL, ZONE_HOT, ZONE_COOL, STOP, GO, WAIT_H = 85, 90, 65, 85, 70, 20, 22, 12
now = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
say = lambda *a: print(now(), *a, flush=True)


def ask(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30, cwd="/mnt/c").stdout.strip()
    except Exception:
        return ""


class Sensors:
    def __init__(self): self.zone, self.zone_at = None, 0

    def __call__(self):
        g = [float(x) for x in re.findall(r"[\d.]+", ask(["nvidia-smi", "--query-gpu=temperature.gpu,clocks.gr,power.draw", "--format=csv,noheader,nounits"]))]
        g = g if len(g) == 3 else [None] * 3
        if time.time() - self.zone_at > 25:
            z = ask(["/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-Command", "(Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation).HighPrecisionTemperature"])
            self.zone, self.zone_at = (round(int(z) / 10 - 273.15, 1) if z.isdigit() else None), time.time()
        p = Path("/sys/class/power_supply")
        return {"gpu": g[0], "mhz": g[1], "watt": g[2], "zone": self.zone, "mains": (p / "AC1/online").read_text().strip() == "1",
                "battery": int((p / "BAT1/capacity").read_text()), "c_gb": round(shutil.disk_usage("/mnt/c").free / 2**30, 1)}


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


def may_start(s):
    why = [t for bad, t in ((s["c_gb"] < GO, f"C: {s['c_gb']} GB free"), (s["gpu"] is None or s["gpu"] > COOL, f"GPU {s['gpu']} C"),
                            (s["zone"] is None or s["zone"] >= ZONE_COOL, f"zone {s['zone']} C"), (not s["mains"], f"no mains power, battery {s['battery']} %")) if bad]
    return ", ".join(why)


def cases(folder):
    return sum(p.read_bytes().count(b"\n") for p in Path(folder).glob("*/episodes.jsonl"))


def part(name, cmd, sensors, every=15, wait_h=WAIT_H, d=D, quick=1):
    def read():
        s = sensors()
        f = d / "temperature_2.csv"
        new = not f.exists()
        with open(f, "a") as h:
            if new: h.write("at,part," + ",".join(s) + "\n")
            h.write(f"{now()},{name}," + ",".join(str(v) for v in s.values()) + "\n"); h.flush(); os.fsync(h.fileno())
        return s
    while True:
        t0, told = time.time(), ""
        while why := may_start(read()):
            if not told: say(name, "waits:", why); told = why
            if time.time() - t0 > wait_h * 3600: say(name, "GAVE UP waiting:", why); return None
            time.sleep(every)
        say(name, "starts, finished cases:", cases(d / name))
        judge, sent, want, n0 = Judge(), False, None, 0
        with open(d / f"{name}.out", "a") as f:
            p = subprocess.Popen(cmd, cwd=R, stdout=f, stderr=subprocess.STDOUT, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler))
        next_read = 0
        while p.poll() is None:
            if time.time() >= next_read:
                next_read = time.time() + every
                do, why = judge(read())
                if do and not want: say(name, f"will pause ({'after this case' if do == 'case' else 'at once'}):", why); want, n0 = do, cases(d / name)
                elif do == "now": want = do
            if want and not sent and (want == "now" or cases(d / name) > n0):
                p.send_signal(signal.SIGINT); sent = True
            time.sleep(quick)
        if not sent: say(name, "ended, exit", p.returncode, "finished cases:", cases(d / name)); return p.returncode
        say(name, "paused, finished cases:", cases(d / name))


if __name__ == "__main__":
    s = ["--suites", "results/dev_suites/seed4251", "--out"]; run = ["nice", "-n", "5", "scripts/run_dev.sh"]; sensors = Sensors()
    for name, more in (("before", ["vla", *s, "results/dev/seed4251/before"]), ("after", ["vla", *s, "results/dev/seed4251/after", "--flags", "vla_steady_still,vla_arm_gate"]),
                       ("baseline", ["baseline", *s, "results/dev/seed4251/baseline"])):
        if part(name, run + more, sensors) is None: sys.exit(1)
