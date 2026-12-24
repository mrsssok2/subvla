"""Writes the Gazebo world for one case, from the same list of solids that the offline simulator uses (layout.py)."""
import math
from dataclasses import replace

from subvla_core import cameras, sonar
from subvla_core.layout import COLOR, ECHO, FRICTION_NM, solids
from subvla_core.rov import (ADDED_INERTIA, ADDED_MASS, ARM_FOLDED, HULL, INERTIA, JAW_OPEN, L1, L2, MASS, SHOULDER)

STEM_GAP = 0.003                                # m between a valve's stem and its handle
STEP = 0.004                                    # s per physics step
IMAGE_HZ = 5
ARM_KG = {"upper": 0.35, "fore": 0.30, "hand": 0.25, "tool": 0.15, "jaw_l": 0.05, "jaw_r": 0.05}
JAW = (0.06, 0.008, 0.05)                       # length along the tool, thickness, width
TOOL_X, JAW_X = 0.05, 0.03                      # tool joint on the hand, jaws on the tool: together with JAW[0] this is rov.L3
TOUCH = ("base", *ARM_KG)
COLLIDE = {"pipe", "valve", "flange", "post", "diver", "seabed"}


def n(*v):
    return " ".join(f"{x:.6g}" for x in v)


def material(kind):
    c = n(*COLOR[kind])
    return f"<material><ambient>{c} 1</ambient><diffuse>{c} 1</diffuse><specular>0.05 0.05 0.05 1</specular></material>"


def shape(s):
    if s.shape == "box":
        return f"<geometry><box><size>{n(*s.size)}</size></box></geometry>"
    if s.shape == "ball":
        return f"<geometry><sphere><radius>{n(s.size[0])}</radius></sphere></geometry>"
    return f"<geometry><cylinder><radius>{n(s.size[0])}</radius><length>{n(s.size[1])}</length></cylinder></geometry>"


def pose(s):
    pitch = math.pi / 2 if s.shape == "cyl" and not s.upright else 0.0
    return f"<pose>{n(*s.pos)} 0 {n(pitch, s.yaw)}</pose>"


def body(s, at):
    """Collision and visual of a solid; `at` is its pose tag."""
    out = ""
    if s.solid and s.kind in COLLIDE:
        # The handle sits on its stem. If the two touch, they rub, and Gazebo's contact solver lets the jaws slip through the handle (run R1).
        form = shape(replace(s, size=(s.size[0], s.size[1] - 2 * STEM_GAP))) if s.name.startswith("stem_") else shape(s)
        out += f"<collision name='c_{s.name}'>{at}{form}<surface><friction><ode><mu>0.4</mu><mu2>0.4</mu2></ode></friction></surface></collision>"
    return out + (f"<visual name='v_{s.name}'>{at}{shape(s)}{material(s.kind)}<laser_retro>{n(100 * ECHO[s.kind])}</laser_retro>"
                  "<cast_shadows>false</cast_shadows></visual>")


def inertial(kg, size):
    x, y, z = (max(v, 0.03) for v in size)
    i = [max(kg / 12 * v, 2e-4) for v in (y * y + z * z, x * x + z * z, x * x + y * y)]
    return (f"<inertial><mass>{n(kg)}</mass><inertia><ixx>{n(i[0])}</ixx><iyy>{n(i[1])}</iyy><izz>{n(i[2])}</izz>"
            "<ixy>0</ixy><ixz>0</ixz><iyz>0</iyz></inertia></inertial>")


def box(name, size, at=(0, 0, 0), color="0.2 0.25 0.6"):
    p = f"<pose>{n(*at)} 0 0 0</pose>"
    g = f"<geometry><box><size>{n(*size)}</size></box></geometry>"
    return (f"<collision name='{name}'>{p}{g}<surface><friction><ode><mu>0.6</mu><mu2>0.6</mu2></ode></friction></surface></collision>"
            f"<visual name='v_{name}'>{p}{g}<material><ambient>{color} 1</ambient><diffuse>{color} 1</diffuse></material>"
            "<laser_retro>5</laser_retro><cast_shadows>false</cast_shadows></visual>")


def contact(link, names):
    return (f"<sensor name='touch' type='contact'><always_on>1</always_on><update_rate>0</update_rate><topic>/touch/{link}</topic><contact>"
            + "".join(f"<collision>{c}</collision>" for c in names) + f"<topic>/touch/{link}</topic></contact></sensor>")


def camera(name):
    cam = cameras.CAMERAS[name]
    return (f"<sensor name='eye_{name}' type='rgbd_camera'><always_on>1</always_on><update_rate>{IMAGE_HZ}</update_rate><topic>/{name}</topic>"
            f"<camera><horizontal_fov>{n(cam['hfov'])}</horizontal_fov><image><width>{cam['width']}</width><height>{cam['height']}</height></image>"
            "<clip><near>0.03</near><far>30</far></clip></camera>")


def rov(case, sensors):
    r = case["rov"]
    a1, a2, a3 = (math.radians(a) for a in ARM_FOLDED)
    base_kg = MASS - sum(ARM_KG.values())
    added = "".join(f"<{k}>{n(v)}</{k}>" for k, v in zip(("xx", "yy", "zz", "pp", "qq", "rr"), (*ADDED_MASS, *ADDED_INERTIA)))
    eyes = hand_eye = ""
    if sensors:
        f = cameras.FRONT
        eyes = camera("front") + f"<pose>{n(*f['at'])} 0 {n(f['pitch'])} 0</pose></sensor>"
        h = cameras.HAND
        hand_eye = camera("hand") + f"<pose>{n(*h['on_hand'])} 0 {n(h['pitch'])} 0</pose></sensor>"
        eyes += (f"<sensor name='sonar' type='gpu_lidar'><pose>{n(*sonar.MOUNT)} 0 {n(-sonar.TILT)} 0</pose><topic>/sonar</topic><always_on>1</always_on>"
                 f"<update_rate>{IMAGE_HZ}</update_rate><lidar><scan><horizontal><samples>{sonar.BEAMS}</samples><min_angle>{n(-sonar.H_FOV / 2)}</min_angle>"
                 f"<max_angle>{n(sonar.H_FOV / 2)}</max_angle></horizontal><vertical><samples>{sonar.ROWS}</samples><min_angle>{n(-sonar.V_FOV / 2)}</min_angle>"
                 f"<max_angle>{n(sonar.V_FOV / 2)}</max_angle></vertical></scan><range><min>{n(sonar.R_MIN)}</min><max>{n(sonar.R_MAX)}</max></range></lidar></sensor>")

    def link(name, parent, at, inside, kg, size):
        return (f"<link name='{name}'><pose relative_to='{parent}'>{n(*at)}</pose><gravity>false</gravity>{inertial(kg, size)}{inside}"
                f"{contact(name, [name])}</link>")

    def joint(name, kind, parent, child, axis, lo, hi, effort, speed, damping=0.0, inside=""):
        return (f"<joint name='{name}' type='{kind}'><parent>{parent}</parent><child>{child}</child><axis><xyz>{axis}</xyz><limit><lower>{n(lo)}</lower>"
                f"<upper>{n(hi)}</upper><effort>{n(effort)}</effort><velocity>{n(speed)}</velocity></limit><dynamics><damping>{n(damping)}</damping>"
                f"</dynamics></axis>{inside}</joint>")
    arm = "0.75 0.75 0.78"
    out = (f"<model name='rov'><pose>{n(*r['position'], -r['depth_m'])} 0 0 {n(math.radians(r['yaw_deg']))}</pose>"
           f"<link name='base'><gravity>false</gravity><inertial><mass>{n(base_kg)}</mass><inertia><ixx>{n(INERTIA[0])}</ixx><iyy>{n(INERTIA[1])}</iyy>"
           f"<izz>{n(INERTIA[2])}</izz><ixy>0</ixy><ixz>0</ixz><iyz>0</iyz></inertia><fluid_added_mass>{added}</fluid_added_mass></inertial>"
           f"{box('base', HULL, color='0.1 0.35 0.75')}{eyes}{contact('base', ['base'])}</link>")
    out += link("upper", "base", (SHOULDER[0], 0, SHOULDER[1], 0, -a1, 0), box("upper", (L1, 0.05, 0.05), (L1 / 2, 0, 0), arm), ARM_KG["upper"], (L1, 0.05, 0.05))
    out += link("fore", "upper", (L1, 0, 0, 0, -a2, 0), box("fore", (L2, 0.045, 0.045), (L2 / 2, 0, 0), arm), ARM_KG["fore"], (L2, 0.045, 0.045))
    out += link("hand", "fore", (L2, 0, 0, 0, -a3, 0), box("hand", (0.045, 0.05, 0.05), (0.0225, 0, 0), arm) + hand_eye, ARM_KG["hand"], (0.05, 0.05, 0.05))
    out += link("tool", "hand", (TOOL_X, 0, 0, 0, 0, 0), box("tool", (0.026, 0.05, 0.05), (0.013, 0, 0), arm), ARM_KG["tool"], (0.03, 0.06, 0.06))
    for side, y in (("jaw_l", 1), ("jaw_r", -1)):
        out += link(side, "tool", (JAW_X, y * JAW_OPEN, 0, 0, 0, 0), box(side, JAW, (JAW[0] / 2, y * JAW[1] / 2, 0), "0.08 0.08 0.1"), ARM_KG[side], JAW)
    out += joint("shoulder", "revolute", "base", "upper", "0 -1 0", -3, 3, 30, 2)
    out += joint("elbow", "revolute", "upper", "fore", "0 -1 0", -0.1, 3.2, 30, 2)
    out += joint("bend", "revolute", "fore", "hand", "0 -1 0", -5, 0.2, 20, 2)
    out += joint("wrist", "revolute", "hand", "tool", "1 0 0", -3.3, 3.3, 5, 3, 0.02,
                 "<sensor name='wrist_torque' type='force_torque'><topic>/wrist_torque</topic><always_on>1</always_on><update_rate>250</update_rate>"
                 "<force_torque><frame>child</frame><measure_direction>parent_to_child</measure_direction></force_torque></sensor>")
    out += joint("grip_l", "prismatic", "tool", "jaw_l", "0 -1 0", 0, JAW_OPEN, 25, 0.2)
    out += joint("grip_r", "prismatic", "tool", "jaw_r", "0 1 0", 0, JAW_OPEN, 25, 0.2)
    return out + "</model>"


def world(case, sensors=True):
    """Gravity is off for the whole world: robot, arm and handles are neutral in water. `<gravity>false` on the links alone was not enough in
    Gazebo 8.15 with DART (run R1: the robot sank to the seabed)."""
    fixed, moving = "", ""
    parts = {q["name"]: q for p in case["pipelines"] for q in p["parts"] if q["type"] == "valve"}
    for s in solids(case):
        if s.moves is None:
            fixed += body(s, pose(s))
        elif s.moves in parts:
            q, closed = parts[s.moves], parts[s.moves]["state"] == "closed"
            lo, hi = (-math.pi / 2, 0) if closed else (0, math.pi / 2)
            moving += (f"<model name='valve_{s.moves}'>{pose(s)}<link name='handle'><gravity>false</gravity>{inertial(0.3, s.size)}{body(s, '')}</link>"
                       f"<joint name='turn' type='revolute'><parent>world</parent><child>handle</child><axis><xyz>0 0 -1</xyz><limit><lower>{n(lo)}</lower>"
                       f"<upper>{n(hi)}</upper></limit><dynamics><friction>{n(FRICTION_NM[q['stiffness']])}</friction><damping>0.01</damping></dynamics>"
                       "</axis></joint></model>")
        else:
            moving += f"<model name='{s.moves}'><static>true</static>{pose(s)}<link name='body'>{body(s, '')}</link></model>"
    plugins = [("physics", "Physics"), ("contact", "Contact"), ("user-commands", "UserCommands"), ("forcetorque", "ForceTorque")]
    systems = "".join(f"<plugin filename='gz-sim-{f}-system' name='gz::sim::systems::{c}'/>" for f, c in plugins)
    if sensors:
        systems += "<plugin filename='gz-sim-sensors-system' name='gz::sim::systems::Sensors'><render_engine>ogre2</render_engine></plugin>"
    return (f"<?xml version='1.0'?><sdf version='1.10'><world name='sea'><gravity>0 0 0</gravity><physics name='p' type='dart'><max_step_size>{STEP}</max_step_size>"
            f"<real_time_factor>0</real_time_factor></physics>{systems}<scene><ambient>0.7 0.7 0.7 1</ambient><background>0 0 0 1</background>"
            "<shadows>false</shadows><grid>false</grid></scene><light type='directional' name='sun'><cast_shadows>false</cast_shadows><pose>0 0 10 0 0 0</pose>"
            "<diffuse>0.6 0.6 0.6 1</diffuse><specular>0 0 0 1</specular><direction>-0.2 0.1 -1</direction></light>"
            f"<model name='site'><static>true</static><link name='site'>{fixed}</link></model>{moving}{rov(case, sensors)}</world></sdf>")
