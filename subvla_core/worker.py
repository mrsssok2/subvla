"""Runs one episode in Gazebo inside the ROS image: job as JSON on stdin, record as JSON to the given file.

The job contains the case. Nothing of it is printed; errors are given back as their type only (gazebo_backend.py, exam rules).
Controllers: teacher, baseline, vla; demo (record a demonstration), takeover (record a correction, takeover.py) and replay (make the pictures of a recorded one).
"""
import json
import os
import sys


def view_for(case, heard):
    """What the robot is told. A spoken order is known only as the text that was understood."""
    from subvla_core.episode import NotReady
    from subvla_core.exam import robot_view
    view = robot_view(case)
    if case.get("input") == "spoken":
        if heard is None:
            raise NotReady("a spoken order without speech recognition: flag spoken_input")
        view["instruction"] = heard["text"]
    return view


def pilot_for(job, case, sim, heard=None):
    from subvla_core.episode import NotReady
    from subvla_core.flags import flag
    from subvla_core.pilot import baseline, teacher
    if job["controller"] == "teacher":
        return teacher(case, sim)
    use = ("camera",) if job["arm"] == "camera_only" else ("camera", "sonar")
    view = view_for(case, heard)
    if job["controller"] == "baseline":
        return baseline(view, use)
    if job["controller"] == "vla":
        if not flag("vla"):
            raise NotReady("the VLA is switched off: flag vla")
        from subvla_core.vla_link import Client
        from subvla_core.vla_pilot import VlaPilot, load_config
        cfg = load_config()
        model = "camera_only" if job["arm"] == "camera_only" else "camera_sonar"
        return VlaPilot(view, Client(os.environ["SUBVLA_VLA_SOCKET"], model, cfg["server_wait_s"]), use, cfg)
    raise NotReady("unknown controller")


def run(job, case, limit_s, make_sim, heard=None):
    """make_sim(case, seed, sensors, tether) -> simulator."""
    from subvla_core.episode import Episode, run_danger
    if job["suite"] == "danger_v1":
        return run_danger(case, lambda c, t: make_sim(c, job["seed"], False, t), job["seed"])
    if job["controller"] == "demo":
        from subvla_core.recorder import record_demo
        sim = make_sim(case, job["seed"], False, "winch")
        try:
            return record_demo(case, sim, job["seed"], job["record"])
        finally:
            sim.close()
    if job["controller"] == "takeover":
        from subvla_core.takeover import record
        from subvla_core.vla_link import Client
        from subvla_core.vla_pilot import VlaPilot, load_config
        cfg, vla = load_config(), job["lead"] == "vla"
        sim = make_sim(case, job["seed"], vla, "winch")
        try:
            return record(case, sim, job["seed"], job["record"], job["lead"],
                          lambda view: VlaPilot(view, Client(os.environ["SUBVLA_VLA_SOCKET"], "camera_sonar", cfg["server_wait_s"]), ("camera", "sonar"), cfg))
        finally:
            sim.close()
    if job["controller"] == "replay":                       # here `case` is the whole demonstration
        from subvla_core.recorder import make_pictures
        sim = make_sim(case["case"], job["seed"], True, "winch")
        try:
            return {"zip": make_pictures(case, sim)}
        finally:
            sim.close()
    sees = job["controller"] != "teacher"
    heard = heard if case.get("input") == "spoken" else None
    pilot = pilot_for(job, case, None, heard) if sees else None         # a missing part is noticed before a simulator is started
    sim = make_sim(case, job["seed"], sees, "winch")
    try:
        use = ("camera",) if job["arm"] == "camera_only" else ("camera", "sonar")
        return Episode(sim, case, pilot or pilot_for(job, case, sim), limit_s=limit_s, images=sees, use=use, heard=heard).run()
    finally:
        sim.close()


def gazebo(case, seed, sensors, tether):
    from subvla_core.gazebo_sim import GazeboSim
    return GazeboSim(case, seed, sensors, tether)


def main(make_sim=gazebo):
    given = json.load(sys.stdin)
    try:
        record = run(given["job"], given["case"], given["limit_s"], make_sim, given.get("heard"))
        if "zip" in record:
            with open(sys.argv[1] + ".zip", "wb") as f:
                f.write(record.pop("zip"))
        out = {"record": record}
    except Exception as e:
        import traceback
        out = {"error": type(e).__name__, "trace": traceback.format_exc()}
    with open(sys.argv[1], "w") as f:
        json.dump(out, f)


if __name__ == "__main__":
    from subvla_core.toy_sim import make_toy
    main(make_toy if os.environ.get("SUBVLA_SIM") == "toy" else gazebo)     # toy: only LocalBackend sets this, for dry runs
    sys.stdout.flush()
    os._exit(0)                                             # Gazebo's own shutdown can hang; the record is already on disk
