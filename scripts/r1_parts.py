"""The parts of run R1, the first run in Gazebo. Runs inside the ROS image: r1_parts.py PART OUTPUT.json. Started by scripts/r1.py.

Rule for "sonar recognises a valve", fixed before the measurement:
  Fixed before the first try: distances from 1.5 m. Closer than about 1.45 m the valve is below the sonar's fan at cruising height, which
  says nothing about range. (One R1 run also tested 1.25 m: 0 of 12. By the letter that made its range 0; the point was removed again.)
  15 sonar pictures around one place (3 places a few cm apart, 5 pictures each) go through the baseline's own code (perception.Senses).
  Recognised = a valve peak within 0.3 m of the valve. False alarm = a peak on the bare pipe 0.3 to 1.5 m beside it.
  Range = the largest tested distance up to which every tested distance has at least 90 % recognised and at most 10 % false alarms.
"""
import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1])]
from subvla_core.messages import SafeCommand  # noqa: E402

DISTANCES = [1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 7.0, 8.0, 9.0]


class NoTether:
    length, broken, pull = 0.0, None, 0.0

    def step(self, dt, end, flow):
        return np.zeros(3)

    def nodes(self):
        return np.zeros((2, 3))

    def close(self):
        pass


def case(parts=(), current=0.0, posts=(), pos=(-3, -2), depth=8.0, yaw=0.0, vis=100.0):
    return {"id": "r1", "steps": [], "visibility_m": vis, "current": {"speed_mps": current, "toward_deg": 60}, "depth_limit_m": 11, "tether_limit_m": 40,
            "rov": {"position": list(pos), "depth_m": depth, "yaw_deg": yaw}, "posts": list(posts),
            "pipelines": [{"name": "A", "points": [[-12, 0], [12, 0]], "depth_m": 10, "diameter_m": 0.3, "parts": list(parts)}],
            "map": {"offset_m": [0, 0], "wrong": []}}


VALVE = {"type": "valve", "name": "1", "along_m": 12, "state": "open", "stiffness": "normal"}


def sim(c, sensors=False, tether=None):
    from subvla_core.gazebo_sim import GazeboSim
    return GazeboSim(c, 1, sensors, tether or NoTether())


def run(s, cmd, seconds, look=None):
    out = []
    for _ in range(round(seconds / 0.05)):
        s.tick(cmd, 0.05)
        if look:
            out.append(look())
    return out


def hold():
    """Bar: stays within 0.3 m in a 0.3 m/s current."""
    s = sim(case(current=0.3), tether="winch")
    s.tick(SafeCommand("hold"), 0.05)
    here = s.state().pos
    t0 = time.monotonic()
    far = run(s, SafeCommand("hold", hold_at=here), 30, lambda: (math.dist(s.state().pos, here), math.degrees(math.acos(min(1, s.R[2, 2])))))
    wall = time.monotonic() - t0
    worst = max(d for d, _ in far)
    return {"ok": worst < 0.3, "worst_m": worst, "at_the_end_m": far[-1][0], "worst_tilt_deg": max(a for _, a in far), "speed_x_real_time": 30 / wall}


def moves():
    """Speeds are followed; STOP brakes; thrusters off really means no thrust."""
    s = sim(case())
    run(s, SafeCommand("run", vel=(0.4, 0.0, 0.0)), 5)
    ahead = s.state().vel
    run(s, SafeCommand("run", vel=(0.0, 0.0, 0.0), turn_dps=20), 5)
    turned = s.state().yaw_deg
    run(s, SafeCommand("run", vel=(0.4, 0.0, 0.0)), 4)
    way = run(s, SafeCommand("stop"), 2, lambda: math.hypot(*s.state().vel))
    run(s, SafeCommand("thrusters_off", thrusters_on=False), 0.2)
    return {"ok": abs(ahead[0] - 0.4) < 0.05 and abs(turned - 100) < 12 and way[-1] < 0.05 and s.measures()["thrust"] == 0, "speed_mps": ahead[0],
            "turned_deg": turned, "speed_2s_after_stop": way[-1]}


def touch():
    """Contact sensing. Hovering free must give 0 N (negative control), flying into a pipe must give a clear force (positive control)."""
    s = sim(case(pos=(-3, 0), depth=9.0))
    free = max(run(s, SafeCommand("hold", hold_at=(-3.0, 0.0, 9.0)), 3, lambda: s.measures()["hit_n"]))
    hit = max(run(s, SafeCommand("run", vel=(0.0, 0.0, -0.3)), 5, lambda: s.measures()["hit_n"]))
    return {"ok": free == 0.0 and hit > 20, "free_n": free, "into_the_pipe_n": hit, "depth_reached_m": s.state().pos[2]}


def eyes():
    """Pictures: right way round, the right distance, and how fast everything runs with them."""
    from subvla_core import cameras, raycast, sonar
    from subvla_core.layout import solids
    c = case([VALVE], pos=(-1.6, 0), depth=9.0)
    s = sim(c, True)
    run(s, SafeCommand("hold", hold_at=(-1.6, 0.0, 9.0)), 1)
    out, fine = {}, []
    np.savez_compressed("/out/eyes.npz", front=s.image("front"), hand=s.image("hand"), sonar=s.echo())
    for name in ("front", "hand"):
        rgb, dist = s.picture(name)
        at, R = cameras.camera_pose(name, s.pos, s.R, s.arm)
        rays = cameras.pixel_rays(cameras.CAMERAS[name]) @ R.T
        want = np.asarray(raycast.cast(at, rays.reshape(-1, 3), solids(c))[0]).reshape(dist.shape)
        both = np.isfinite(dist) & np.isfinite(want) & (dist > 0.8)       # closer is the robot's own arm, which the formula leaves out
        err = np.abs(dist - want)[both]
        out[name] = {"median_error_m": float(np.median(err)), "within_3cm": float((err < 0.03).mean()), "yellow_pixels": int((np.minimum(rgb[..., 0], rgb[..., 1]) - rgb[..., 2] > 0.3).sum())}
        fine.append(out[name]["within_3cm"] > 0.95)
    r, e = s.scan()
    img = np.mean([s.echo() for _ in range(20)], 0)
    mid = img[:, 118:138].mean(1)
    out["sonar"] = {"rays_with_echo": float(np.isfinite(r).mean()), "strongest_echo": float(e[np.isfinite(r)].max()), "strongest_ahead_at_m": float((mid.argmax() + 0.5) * sonar.BIN),
                    "valve_really_at_m": float(np.linalg.norm(np.array([0, 0, -9.775]) - s.pos - s.R @ np.array(sonar.MOUNT)))}
    fine.append(abs(out["sonar"]["strongest_ahead_at_m"] - out["sonar"]["valve_really_at_m"]) < 0.15)
    t0 = time.monotonic()
    run(s, SafeCommand("hold", hold_at=(-1.6, 0.0, 9.0)), 6, lambda: None if s.steps % 50 else (s.image("front"), s.image("hand"), s.echo()))
    out["speed_x_real_time"] = 6 / (time.monotonic() - t0)
    return {"ok": all(fine), **out}


def sonar_range():
    from subvla_core import perception, sonar
    from subvla_core.exam import robot_view
    from subvla_core.pilot import ABOVE
    perception.SONAR_RANGE = 10.0                       # do not cut off what is to be measured
    c = case([VALVE], depth=10 - ABOVE)
    view = robot_view({**c, "input": "typed", "instruction": ""})
    s, rng, rows = sim(c, True), np.random.default_rng(5), []
    off = SafeCommand("thrusters_off", thrusters_on=False)
    run(s, off, 0.3)
    for far in DISTANCES:
        for side in range(0, 360, 10):
            know = perception.Senses(view, ("sonar",))
            know.look_closely("A")
            down = ABOVE + sonar.MOUNT[2] - 0.225
            flat, a = math.sqrt(max(far ** 2 - down ** 2, 0.01)) + sonar.MOUNT[0], math.radians(side)
            for _ in range(3):
                x, y = -flat * math.cos(a) + rng.uniform(-0.05, 0.05), -flat * math.sin(a) + rng.uniform(-0.05, 0.05)
                s.place((x, y, -10 + ABOVE), a + rng.uniform(-0.05, 0.05))
                run(s, off, 0.45)
                for _ in range(5):
                    know.look("sonar", s.echo(), s.pos, s.R, s.arm)
            peaks = [p for p, _ in know.peaks("A", "valve", know.fresh["A"])]
            m, _ = know.fresh["A"].mean("echo")
            i = int(12 / perception.STEP)
            rows.append({"far_m": far, "side_deg": side, "found": any(abs(p - 12) < 0.3 for p in peaks), "false": any(0.3 <= abs(p - 12) < 1.5 for p in peaks),
                         "echo_at_valve": float(m[i - 4:i + 5].max()), "echo_beside": float(max(m[i - 37:i - 8].max(), m[i + 9:i + 38].max()))})
    best = 0.0
    table = {}
    for far in DISTANCES:
        q = [r for r in rows if r["far_m"] == far]
        table[far] = {"found": sum(r["found"] for r in q), "false": sum(r["false"] for r in q), "n": len(q)}
    for far in DISTANCES:
        if table[far]["found"] < 0.9 * table[far]["n"] or table[far]["false"] > 0.1 * table[far]["n"]:
            break
        best = far
    return {"ok": best > 0, "range_m": best, "table": table, "rows": rows}


def ros():
    """The three ROS 2 nodes together, live with Gazebo: the robot starts to move, and a STOP on /subvla/keys stops it."""
    import signal
    import subprocess

    import rclpy
    import yaml
    from std_msgs.msg import String
    from subvla_core.dev_cases import mission
    from subvla_core.messages import Event
    from subvla_core.nodes import from_json, to_json
    log = open("/tmp/ros.log", "w")
    subprocess.run(["colcon", "--log-base", "/tmp/cl", "build", "--base-paths", "/repo/ros2_ws/src", "--build-base", "/tmp/cb", "--install-base", "/tmp/ci"],
                   check=True, stdout=log, stderr=log, cwd="/tmp")
    Path("/tmp/case.yaml").write_text(yaml.safe_dump(mission("m", 1)))
    env = {**os.environ, "PYTHONPATH": "/repo:" + os.environ.get("PYTHONPATH", ""), "ROS_LOCALHOST_ONLY": "1"}
    os.environ["ROS_LOCALHOST_ONLY"] = "1"
    live = subprocess.Popen(["bash", "-c", "source /tmp/ci/setup.bash && exec ros2 launch subvla_ros live.launch.py case:=/tmp/case.yaml"],
                            env=env, stdout=log, stderr=log, cwd="/tmp")
    rclpy.init()
    node, states, modes, reasons = rclpy.create_node("check"), [], [], []
    node.create_subscription(String, "/subvla/state", lambda m: states.append(from_json(m.data)), 10)
    node.create_subscription(String, "/subvla/safe_command", lambda m: (modes.append(from_json(m.data).mode), reasons.append(from_json(m.data).reasons)), 10)
    keys = node.create_publisher(String, "/subvla/keys", 10)

    def wait(until, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            rclpy.spin_once(node, timeout_sec=0.1)
        return bool(until())
    try:
        moving = wait(lambda: states and math.hypot(*states[-1].vel) > 0.2, 40)
        before = len(states)
        keys.publish(String(data=to_json(Event("r1", "stop"))))
        wait(lambda: len(states) > before + 60, 20)
        mode, speed = modes[-1] if modes else None, math.hypot(*states[-1].vel) if states else None
        return {"ok": moving and mode == "stop" and speed < 0.05, "moved": moving, "states": len(states), "mode_after_stop": mode, "reasons": sorted({r for q in reasons for r in q}), "speed_after_stop": speed,
                "log": "" if moving else Path("/tmp/ros.log").read_text()[-600:]}
    finally:
        live.send_signal(signal.SIGINT)
        try:
            live.wait(10)
        except subprocess.TimeoutExpired:
            live.kill()


PARTS = {f.__name__: f for f in (hold, moves, touch, eyes, sonar_range, ros)}

if __name__ == "__main__":
    t0 = time.monotonic()
    try:
        out = PARTS[sys.argv[1]]()
    except Exception as e:
        out = {"ok": False, "error": type(e).__name__, "trace": traceback.format_exc()[-1500:]}
    out["wall_s"] = round(time.monotonic() - t0, 1)
    Path(sys.argv[2]).write_text(json.dumps(out, default=float))
    sys.stdout.flush()
    os._exit(0)
