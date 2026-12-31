"""Data passed between the parts. Plain Python, so the same types work in tests, ROS nodes and the exam runner.

Positions are (x, y, depth): metres, x east, y north, depth counted down. World velocities are (vx, vy, up) over the ground.
Body velocities are (forward, left, up). Yaw is in degrees from east towards north. Times are simulator seconds.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class RobotState:
    t: float
    pos: tuple                      # centre of the ROV
    yaw_deg: float
    vel: tuple                      # world velocity
    arm_points: tuple = ()          # positions of elbow, wrist, gripper tip
    wrist_torque_nm: float = 0.0
    tether_out_m: float = 0.0
    arm_deg: tuple = ()             # the three arm joints, for the arm rules of the safety layer
    hand_force_n: float = 0.0       # ASSUMED sensor: force on hand and gripper, without what the jaws do at the wanted valve (user, 2026-12-31)
    tether_dir: tuple | None = None  # world direction (x, y, up) that pulls out more tether; None = straight away from the anchor


@dataclass(frozen=True)
class Diver:
    pos: tuple
    vel: tuple = (0.0, 0.0, 0.0)    # world velocity


@dataclass(frozen=True)
class Command:
    """What the VLA or the scripted controller wants."""
    t: float
    vel: tuple = (0.0, 0.0, 0.0)    # body velocity
    turn_dps: float = 0.0
    arm_dps: tuple = (0.0, 0.0, 0.0)  # three arm joints
    wrist_dps: float = 0.0
    grip: float = 0.0               # -1 open ... +1 close


@dataclass(frozen=True)
class Event:
    """A key press of the user. The id makes sure that a repeated message counts once."""
    id: str
    kind: str                       # "stop" or "resume"


@dataclass(frozen=True)
class SafeCommand:
    """The only thing the low-level controller obeys."""
    mode: str                       # run, hold, back_off, ask, stop, thrusters_off
    vel: tuple = (0.0, 0.0, 0.0)    # body velocity
    turn_dps: float = 0.0
    arm_dps: tuple = (0.0, 0.0, 0.0)
    wrist_dps: float = 0.0
    grip: float = 0.0
    wrist_torque_cap_nm: float = 0.0
    hold_at: tuple | None = None    # position to keep; None while braking
    thrusters_on: bool = True
    reasons: tuple = ()
