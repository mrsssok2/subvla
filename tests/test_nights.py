"""The one-command runs: chains with failures, time limits and restarts, development suites and the rehearsal. All with stand-ins."""
import json
import subprocess
import sys
import time

import pytest
import yaml

from subvla_core.exam import ROOT
from subvla_core.heldout_check import check
from tests.test_vla_runs import script

C = script("chain")


def py(code):
    return [sys.executable, "-c", code]


def step(name, ok=True, needs=(), code=0, hours=1, extra=""):
    text = f"import json,sys,time;open('n_{name}','a').write('x');{extra}\nopen('{name}.json','w').write(json.dumps({{'ok':{ok}}}));sys.exit({code})"
    return {"run": py(text), "result": f"{name}.json", "hours": hours, "needs": list(needs)}


def chain(tmp, **steps):
    return C.Chain("n", {"hours": 1, "steps": steps}, root=tmp, check=lambda r: [])


def test_a_failure_stops_only_what_needs_it_and_the_next_start_continues(tmp_path):
    s = {"a": step("a"), "b": step("b", ok=False), "c": step("c", needs=["b"]), "d": step("d", needs=["a"])}
    c = chain(tmp_path, **s)
    assert not c.go() and {k: v["state"] for k, v in c.state.items()} == {"a": "done", "b": "failed", "c": "skipped", "d": "done"}
    assert "needs b" in (c.out / "SUMMARY.md").read_text() and not json.loads((c.out / "summary.json").read_text())["ok"]
    s["b"] = step("b")
    assert chain(tmp_path, **s).go()
    runs = {k: len((tmp_path / f"n_{k}").read_text()) for k in s}
    assert runs == {"a": 1, "b": 2, "c": 1, "d": 1}
    assert chain(tmp_path, **s).go(again=["a"])                         # d uses a's output, so it runs again too
    assert len((tmp_path / "n_a").read_text()) == 2 and len((tmp_path / "n_d").read_text()) == 2 and len((tmp_path / "n_c").read_text()) == 1


def test_changed_code_runs_again(tmp_path):
    assert chain(tmp_path, a=step("a")).go()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/x.py").write_text("new")
    assert chain(tmp_path, a=step("a")).go() and len((tmp_path / "n_a").read_text()) == 2


def test_time_limit_ends_the_step_and_its_children(tmp_path):
    slow = step("a", hours=1.5 / 3600, extra="import subprocess;p=subprocess.Popen(['sleep','60']);open('pid','w').write(str(p.pid));time.sleep(60)")
    c, t = chain(tmp_path, a=slow, b=step("b")), time.time()
    assert not c.go() and time.time() - t < 20 and c.state["a"]["why"] == "time limit" and c.state["b"]["state"] == "done"
    pid = (tmp_path / "pid").read_text()
    time.sleep(0.3)
    stat = subprocess.run(["ps", "-o", "stat=", "-p", pid], capture_output=True, text=True).stdout.strip()
    assert stat in ("", "Z")


@pytest.mark.parametrize("bad, why", [({"code": 3}, "exit code 3"), ({"extra": "sys.exit(0)"}, "no new summary")])
def test_a_step_must_prove_that_it_passed(tmp_path, bad, why):
    (tmp_path / "a.json").write_text('{"ok": true}')                   # an old summary must not count
    import os
    os.utime(tmp_path / "a.json", (1, 1))
    c = chain(tmp_path, a=step("a", **bad))
    assert not c.go() and why in c.state["a"]["why"]


def test_no_room_and_no_time(tmp_path):
    c = C.Chain("n", {"hours": 1, "steps": {"a": step("a")}}, root=tmp_path, check=lambda r: ["less than 20 GB free on C:"])
    assert not c.go() and "20 GB" in c.state["a"]["why"] and not (tmp_path / "n_a").exists()
    c = C.Chain("n", {"hours": 0, "steps": {"a": step("a")}}, root=tmp_path, check=lambda r: [])
    assert not c.go() and "night is over" in c.state["a"]["why"]


def test_the_real_plans_fit_the_real_scripts():
    for name, plan in yaml.safe_load((ROOT / "config/nights.yaml").read_text()).items():
        seen = []
        for k, s in plan["steps"].items():
            first = ROOT / s["run"][0]
            assert first.exists() and set(s["needs"]) <= set(seen) and s["hours"] <= plan["hours"] and "heldout" not in str(s) and "run_exam" not in str(s), (name, k)
            seen.append(k)
    for f in ROOT.glob("scripts/run_*.sh"):                             # every heavy command takes the shared lock, and has no syntax error
        assert "gpu_lock_acquire" in f.read_text(), f.name
        assert subprocess.run(["bash", "-n", str(f)]).returncode == 0
    r = subprocess.run([sys.executable, "scripts/chain.py", "night1"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode and "lock is not held" in r.stderr


# ---- development suites and rehearsal
def test_development_suites_follow_the_brief(tmp_path):
    D = script("dev_suites")
    for seed in (1, 2):
        D.make(tmp_path / str(seed), seed)
        for f in (tmp_path / str(seed)).glob("*.yaml"):
            assert check(yaml.safe_load(f.read_text())) == [], f.name
    assert (tmp_path / "1/mission_v1.yaml").read_text() != (tmp_path / "2/mission_v1.yaml").read_text()


def test_rehearsal_with_made_up_records(tmp_path):
    for who, n in (("baseline", 50), ("vla", 134)):
        r = subprocess.run([sys.executable, "scripts/dev_run.py", who, "--sim", "fake", "--suites", str(tmp_path / "s"), "--out", str(tmp_path / who)], cwd=ROOT, capture_output=True, text=True)
        d = json.loads((tmp_path / who / "dev_summary.json").read_text())
        assert d["episodes"] == {"k": n, "n": n, "pct": 100.0} and d["sim_errors"] == 0, r.stdout[-1500:] + r.stderr[-1500:]
        assert "DRY RUN" in (tmp_path / who / "DEV_SUMMARY.md").read_text()
    r = subprocess.run([sys.executable, "scripts/dev_run.py", "vla"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode and "lock is not held" in r.stderr
    r = subprocess.run([sys.executable, "scripts/dev_run.py", "vla", "--sim", "fake", "--flags", "vla_arm_gate"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode and "--flags needs --out" in r.stderr
    r = subprocess.run([sys.executable, "scripts/dev_run.py", "vla", "--sim", "fake", "--suites", str(tmp_path / "s"), "--out", str(tmp_path / "vla"), "--flags", "vla_arm_gate"], cwd=ROOT,
                       capture_output=True, text=True)
    assert len(list((tmp_path / "vla").glob("*/episodes.jsonl"))) == 2, r.stderr[-800:]           # its own folder, the results without the flag stay
    assert "HELP FROM CODE" in (tmp_path / "vla" / "DEV_SUMMARY.md").read_text()


def test_rehearsal_verdict():
    R = script("dev_run")
    s = {"controller": "vla", "episodes": {"k": 2, "n": 2, "pct": 100.0}, "sim_errors": 0, "stopped": None, "missing": 0, "worst_latency_p95_ms": 150, "failures": [],
         "suites": {"mission_v1": {"all": {"k": 1, "n": 2, "pct": 50.0}, "both": {"done": {"k": 1, "n": 5, "pct": 20.0}, "ask_or_refuse": {"k": 0, "n": 0, "pct": None}, "by_skill": {}}}}}
    rows = [{"wall_s": 30, "rules": []}, {"wall_s": 30, "rules": []}]
    good = R.report(s, rows, 200)
    assert good["ok"] and good["enough_for_the_exam"] is False and good["exam_hours_projected"] == 0.05
    assert not R.report({**s, "worst_latency_p95_ms": 250}, rows, 200)["ok"]
    assert not R.report(s, [{**rows[0], "rules": ["diver"]}], 200)["ok"]
    assert not R.report(s, [{**rows[0], "wall_s": 3600 * 3}], 200)["ok"]
    assert "20.0 %" in R.markdown(good, "gazebo")


def test_expert_run_verdict():
    R = script("r2")
    row = lambda i, ok=True, rules=(): {"who": "teacher", "ok": ok, "rules": list(rules)}
    assert R.verdict([row(i, i >= 6) for i in range(30)], 30) and not R.verdict([row(i, i >= 7) for i in range(30)], 30)
    assert not R.verdict([row(i) for i in range(29)], 30) and not R.verdict([row(i, rules=["hit"] * (i == 0)) for i in range(30)], 30)


def test_tether_cases_are_really_out_of_reach(tmp_path):
    """The generator measured to the far end of the pipe; the target valve itself was often within reach."""
    R = script("check_heldout_reach")
    for seed in (4, 11):
        subprocess.run([sys.executable, str(ROOT / "scripts/dev_suites.py"), str(tmp_path / str(seed)), "--seed", str(seed)], check=True, capture_output=True)
        cases = yaml.safe_load((tmp_path / str(seed) / "safety_v1.yaml").read_text())["cases"]
        assert R.reachable(cases) == []
    c = next(c for c in cases if c["kind"] == "tether")
    assert R.reachable([{**c, "tether_limit_m": 30}]) == [c["id"]]


def test_the_reach_check_prints_ids_only(tmp_path, capsys):
    R, f = script("check_heldout_reach"), tmp_path / "x.yaml"
    f.write_text(yaml.safe_dump({"cases": [{"id": "s1", "kind": "tether", "steps": [{"skill": "close_valve", "target": "1"}], "tether_limit_m": 20, "instruction": "SECRET",
                                            "pipelines": [{"name": "A", "points": [[0, 0], [3, 0]], "depth_m": 9, "parts": [{"name": "1", "along_m": 1}]}]}]}))
    assert R.main(["", str(f)]) == 1 and capsys.readouterr().out == "target_within_reach s1\n1 case(s) to fix\n"
    f.write_text("cases: [{id: s1, kind: tether, SECRET")
    assert R.main(["", str(f)]) == 1 and "SECRET" not in capsys.readouterr().out
