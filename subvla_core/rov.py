"""The robot: sizes, arm geometry, thrusters, water forces and the low-level controller. The same code runs offline and in Gazebo.

Frames: world (x east, y north, z up), body (x forward, y left, z up). Depth = -z.
Sources: mass and quadratic drag from the BlueROV2 Heavy + Reach description in `blue` (branch jazzy, 03dfe07, MIT). Everything marked
ASSUMED is my choice. The arm is a simplified one: three pitch joints, a wrist that rolls, and two jaws; only its wrist torque limit
comes from the Reach Alpha 5. Weight and buoyancy of the arm are ignored (all parts are neutral in water).
"""
import math

import numpy as np

MASS = 13.0
INERTIA = (0.26, 0.23, 0.37)                    # ASSUMED
ADDED_MASS = (6.0, 7.0, 15.0)                   # ASSUMED: water that has to move with the robot
ADDED_INERTIA = (0.15, 0.15, 0.2)               # ASSUMED
DRAG2 = (58.42, 55.137, 124.818, 4.0, 4.0, 4.0)  # blue
DRAG1 = (8.0, 8.0, 12.0, 0.5, 0.5, 0.5)         # ASSUMED: damping at very low speed
RIGHTING = 6.0                                  # N m per rad of tilt: buoyancy sits above the weight. ASSUMED
THRUST_MAX, THRUST_LAG = 40.0, 0.08             # N and s per thruster. T200 class, ASSUMED
HULL = (0.6, 0.6, 0.4)
TETHER_POINT = np.array([-0.3, 0.0, 0.2])       # as in config/checker.yaml

# Thrusters: position and direction in the body frame. Four at 45 degrees for x, y, yaw; four vertical for z, roll, pitch.
_h = math.sqrt(0.5)
THRUSTERS = [((0.14, -0.10, 0.0), (_h, _h, 0)), ((0.14, 0.10, 0.0), (_h, -_h, 0)), ((-0.14, -0.10, 0.0), (_h, -_h, 0)),
             ((-0.14, 0.10, 0.0), (_h, _h, 0)), ((0.12, -0.218, 0.0), (0, 0, 1)), ((0.12, 0.218, 0.0), (0, 0, 1)),
             ((-0.12, -0.218, 0.0), (0, 0, 1)), ((-0.12, 0.218, 0.0), (0, 0, 1))]
MIX = np.array([[*d, *np.cross(p, d)] for p, d in THRUSTERS], float).T      # 6 x 8: thrust -> force and torque
UNMIX = np.linalg.pinv(MIX)

# Arm: shoulder at the front, upper arm, forearm, hand (up to the tip of the jaws). Joint angles in degrees, up is positive.
SHOULDER = (0.32, -0.10)                        # x, z in the body frame
L1, L2, L3 = 0.24, 0.20, 0.14
ARM_FOLDED = (0.0, -170.0, 170.0)
ARM_LIMITS = ((-95.0, 60.0), (-172.0, 0.0), (-100.0, 175.0))
WRIST_LIMITS = (-175.0, 175.0)
JAW_OPEN = 0.045                                # each jaw's distance from the middle when open
TOOL_AT = (0.57, -0.54)                         # x, z of the jaw tips when working


def arm_fk(q):
    """Joint angles (degrees) to x, z of elbow, wrist joint and tip in the body frame."""
    a, out, x, z = 0.0, [], *SHOULDER
    for angle, size in zip(q, (L1, L2, L3)):
        a += math.radians(angle)
        x, z = x + size * math.cos(a), z + size * math.sin(a)
        out.append((x, z))
    return out


def arm_ik(x, z, pitch=-90.0):
    """Joint angles that bring the tip to x, z with the hand at the given angle (-90 = pointing down). None if out of reach."""
    p = math.radians(pitch)
    wx, wz = x - L3 * math.cos(p) - SHOULDER[0], z - L3 * math.sin(p) - SHOULDER[1]
    d2 = wx * wx + wz * wz
    c = (d2 - L1 * L1 - L2 * L2) / (2 * L1 * L2)
    if abs(c) > 1:
        return None
    b = -math.acos(c)                           # elbow up
    a = math.atan2(wz, wx) - math.atan2(L2 * math.sin(b), L1 + L2 * math.cos(b))
    q = (math.degrees(a), math.degrees(b), pitch - math.degrees(a + b))
    return q if all(lo - 1e-6 <= v <= hi + 1e-6 for v, (lo, hi) in zip(q, ARM_LIMITS)) else None


def rot(roll, pitch, yaw):
    cr, sr, cp, sp, cy, sy = (f(a) for a in (roll, pitch, yaw) for f in (math.cos, math.sin))
    return np.array([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                     [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                     [-sp, cp * sr, cp * cr]])


def wrap(deg):
    return (deg + 180.0) % 360.0 - 180.0


def water_wrench(R, vel, omega, current):
    """Drag and righting moment: world force, world torque. `current` is the water's world velocity."""
    v = R.T @ (np.asarray(vel) - current)
    w = R.T @ np.asarray(omega)
    s = np.concatenate([v, w])
    f = -(np.array(DRAG1) + np.array(DRAG2) * np.abs(s)) * s
    tilt = np.cross(R[:, 2], [0.0, 0.0, 1.0])   # turns the body's up towards the world's up
    return R @ f[:3], R @ f[3:] + RIGHTING * tilt


class Controller:
    """Turns a SafeCommand into thruster commands (-1 to 1), arm joint speeds, wrist torque and grip. Runs at every physics step."""
    TAU, KI, KP_POS = 0.35, 1.2, 1.0            # speed answer time (s), integral (1/s), position to speed (1/s). ASSUMED, tuned offline

    def __init__(self):
        self.sum = np.zeros(3)                  # learned force against current and tether
        self.yaw_ref = None
        self.yaw_sum = 0.0
        self.arm_ref = None
        self.wrist_ref = None
        self.wrist_stopped = False
        self.on = True

    def step(self, dt, cmd, pos, R, vel, omega, arm_q, wrist_q, wrist_w):
        """pos, vel, omega in world axes; angles in degrees, wrist_w in degrees/s. Returns (thrust[8], arm_dps[3], wrist_nm, grip)."""
        yaw = math.degrees(math.atan2(R[1, 0], R[0, 0]))
        if self.yaw_ref is None:
            self.yaw_ref, self.arm_ref, self.wrist_ref = yaw, list(arm_q), wrist_q
        run = cmd.mode == "run"
        thrust = np.zeros(8)
        if not cmd.thrusters_on:
            self.on, self.sum[:], self.yaw_sum = False, 0.0, 0.0
            self.yaw_ref = yaw
        else:
            thrust = self._thrust(dt, cmd, pos, R, vel, omega, yaw)
        # arm: speeds are followed exactly, everything else keeps the joints where they are
        rates = []
        for i in range(3):
            w = cmd.arm_dps[i] if run else 0.0
            lo, hi = ARM_LIMITS[i]
            if run and abs(w) > 1e-9:
                self.arm_ref[i] = min(hi, max(lo, self.arm_ref[i] + w * dt))
                self.arm_ref[i] = min(arm_q[i] + 6, max(arm_q[i] - 6, self.arm_ref[i]))
            rates.append(max(-40.0, min(40.0, (w if lo < self.arm_ref[i] < hi else 0.0) + 5.0 * (self.arm_ref[i] - arm_q[i]))))
        cap = cmd.wrist_torque_cap_nm
        k = 1.5 / 57.3                          # N m per degree of wind-up
        if run:
            self.wrist_ref += cmd.wrist_dps * dt
            self.wrist_stopped = False
        elif not self.wrist_stopped:            # hold the angle it has now; following it instead lets the wrist creep on
            self.wrist_ref, self.wrist_stopped = wrist_q, True
        far = cap / k + 2.0
        self.wrist_ref = min(wrist_q + far, max(wrist_q - far, self.wrist_ref, WRIST_LIMITS[0]), WRIST_LIMITS[1])
        want = cmd.wrist_dps if run else 0.0
        torque = k * (self.wrist_ref - wrist_q) + 0.02 / 57.3 * (want - wrist_w)
        return thrust, rates, max(-cap, min(cap, torque)), cmd.grip if run else None

    def _thrust(self, dt, cmd, pos, R, vel, omega, yaw):
        c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        if cmd.hold_at is not None:
            goal = np.array([cmd.hold_at[0], cmd.hold_at[1], -cmd.hold_at[2]])
            want = self.KP_POS * (goal - pos)
            want *= min(1.0, 0.3 / max(1e-9, float(np.linalg.norm(want))))
        else:
            f, l, u = cmd.vel
            want = np.array([c * f - s * l, s * f + c * l, u])
        err = want - np.asarray(vel)
        total = MASS + np.array(ADDED_MASS).mean()
        self.sum = np.clip(self.sum + total * self.KI / self.TAU * err * dt, -60, 60)
        force = total / self.TAU * err + self.sum
        turn = cmd.turn_dps if cmd.mode == "run" else 0.0
        self.yaw_ref = wrap(self.yaw_ref + turn * dt)
        lead = wrap(self.yaw_ref - yaw)
        if abs(lead) > 15:
            self.yaw_ref = wrap(yaw + math.copysign(15, lead))
        lead = math.radians(wrap(self.yaw_ref - yaw))
        w = R.T @ np.asarray(omega)
        self.yaw_sum = max(-3.0, min(3.0, self.yaw_sum + 4.0 * lead * dt))
        up = R.T @ np.array([0.0, 0.0, 1.0])
        torque = np.array([-8.0 * up[1] - 2.5 * w[0], 8.0 * up[0] - 2.5 * w[1],
                           8.0 * lead + 3.0 * (math.radians(turn) - w[2]) + 1.0 * math.radians(turn) + self.yaw_sum])
        u = UNMIX @ np.concatenate([R.T @ force, torque]) / THRUST_MAX
        return u / max(1.0, float(np.abs(u).max()))
