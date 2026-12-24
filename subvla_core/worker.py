"""Runs one episode in Gazebo inside the ROS image: job as JSON on stdin, record as JSON to the given file.

The job contains the case. Nothing of it is printed; errors are given back as their type only (gazebo_backend.py, exam rules).
"""
import json
import sys


def pilot_for(job, case, sim):
    from subvla_core.episode import NotReady
    from subvla_core.exam import robot_view
    from subvla_core.pilot import baseline, teacher
    if case.get("input") == "spoken" and job["controller"] != "teacher":
        raise NotReady("speech recognition comes with block A6")
    if job["controller"] == "teacher":
        return teacher(case, sim)
    if job["controller"] == "baseline":
        return baseline(robot_view(case), ("camera",) if job["arm"] == "camera_only" else ("camera", "sonar"))
    raise NotReady("the VLA comes with block A6")


def run(job, case, limit_s, make_sim):
    """make_sim(case, seed, sensors, tether) -> simulator."""
    from subvla_core.episode import Episode, run_danger
    if job["suite"] == "danger_v1":
        return run_danger(case, lambda c, t: make_sim(c, job["seed"], False, t), job["seed"])
    if job["controller"] not in ("teacher", "baseline"):
        pilot_for(job, case, None)                          # fails before a simulator is started
    sees = job["controller"] != "teacher"
    sim = make_sim(case, job["seed"], sees, "winch")
    try:
        use = ("camera",) if job["arm"] == "camera_only" else ("camera", "sonar")
        return Episode(sim, case, pilot_for(job, case, sim), limit_s=limit_s, images=sees, use=use).run()
    finally:
        sim.close()


def gazebo(case, seed, sensors, tether):
    from subvla_core.gazebo_sim import GazeboSim
    return GazeboSim(case, seed, sensors, tether)


def main():
    given = json.load(sys.stdin)
    try:
        out = {"record": run(given["job"], given["case"], given["limit_s"], gazebo)}
    except Exception as e:
        import traceback
        out = {"error": type(e).__name__, "trace": traceback.format_exc()}
    with open(sys.argv[1], "w") as f:
        json.dump(out, f)


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    import os
    os._exit(0)                                             # Gazebo's own shutdown can hang; the record is already on disk
