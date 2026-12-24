from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    sim = Node(package="subvla_ros", executable="sim_node", output="screen",
               parameters=[{"case": LaunchConfiguration("case"), "sim": LaunchConfiguration("sim")}])
    return LaunchDescription([DeclareLaunchArgument("case"), DeclareLaunchArgument("sim", default_value="gazebo"), sim,
                              *(Node(package="subvla_ros", executable=f"{n}_node", output="screen") for n in ("safety", "pilot"))])
