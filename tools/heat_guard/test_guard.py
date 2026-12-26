"""Checks the guard with made-up sensors and a made-up run (about 40 s, no Gazebo, no GPU): .venv/bin/python tools/heat_guard/test_guard.py"""
import sys, tempfile, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import guarded as G
ok = dict(gpu=60, mhz=1, watt=1, zone=60, mains=True, battery=90, c_gb=30)
FAKE = '''import sys,time,pathlib
p=pathlib.Path(sys.argv[1]);p.mkdir(parents=True,exist_ok=True);f=p/"episodes.jsonl"
try:
  while (f.read_bytes().count(b"\\n") if f.exists() else 0)<6:
    time.sleep(.5);open(f,"a").write("x\\n")
except KeyboardInterrupt: print("int")
'''
def go(script, **k):
    d = pathlib.Path(tempfile.mkdtemp()); (d/"fake.py").write_text(FAKE)
    it = iter(script); last = [ok]
    def sens():
        last[0] = {**ok, **next(it, {})}; return last[0]
    r = G.part("before", [sys.executable, str(d/"fake.py"), str(d/"before/x")], sens, every=.2, d=d, quick=.02, **k)
    return r, G.cases(d/"before"), (d/"before.out").read_text().count("int"), len((d/"temperature_3.csv").read_text().splitlines())
print("normal", go([]))
print("hot", go([{}, {}, {"gpu": 87}, {"gpu": 87}] + [{"gpu": 80}]*8))
print("one spike", go([{}, {}, {"gpu": 87}, {}]))
print("too hot", go([{}, {}, {"gpu": 91}, {"gpu": 91}]))
print("unplugged at start and in the run", go([{"mains": False}, {}, {}, {"mains": False}, {"mains": False}]))
print("blind", go([{}] + [{"gpu": None}]*5))
print("disk", go([{}, {}, {"c_gb": 19}, {"c_gb": 21}]))
print("zone 84 goes on", go([{}, {}, {"zone": 84}, {"zone": 84}, {"zone": 85}]))
print("zone 86 pauses, waits until under 70", go([{}, {}, {"zone": 86}] + [{"zone": 78}]*8 + [{"zone": 70}, {"zone": 69}]))
print("zone unreadable", go([{}] + [{"zone": None}]*5))
print("battery 80 waits, 90 starts", go([{"battery": 80}, {"battery": 89}, {"battery": 90}]))
print("trial of 2", go([], trial=2))
print("break after 1 s, 1 s long", go([], run_s=1, break_s=1))
z = G.Sensors(); import time; time.sleep(9); print("real", z()); z.close()
print("turbo setting now", {n: G.Turbo().get(n) for n in G.Turbo.OFF})
