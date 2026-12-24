import json

import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image
from std_msgs.msg import String

LATCHED = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)


class Base(Node):
    """Topics are /subvla/<name>. Texts are JSON (subvla_core/nodes.py)."""
    def out(self, name, kind=String, qos=10):
        return self.create_publisher(kind, f"/subvla/{name}", qos)

    def listen(self, name, act, kind=String, qos=10):
        self.create_subscription(kind, f"/subvla/{name}", act, qos)


def text(x):
    return String(data=x if isinstance(x, str) else json.dumps(x))


def to_image(a, t):
    """float picture [h, w] or [h, w, 3] in 0..1 -> Image. The simulator's time goes into the stamp."""
    m = Image(height=a.shape[0], width=a.shape[1], encoding="mono8" if a.ndim == 2 else "rgb8", step=a.shape[1] * (1 if a.ndim == 2 else 3))
    m.header.stamp.sec, m.header.stamp.nanosec = int(t), int((t % 1) * 1e9)
    m.data = (np.clip(a, 0, 1) * 255).round().astype(np.uint8).tobytes()
    return m


def from_image(m):
    a = np.frombuffer(bytes(m.data), np.uint8).astype(np.float32) / 255
    return a.reshape(m.height, m.width) if m.encoding == "mono8" else a.reshape(m.height, m.width, 3)


def stamp(m):
    return m.header.stamp.sec + m.header.stamp.nanosec * 1e-9


def spin(make):
    rclpy.init()
    node = make()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
