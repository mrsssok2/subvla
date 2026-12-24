from glob import glob

from setuptools import setup

setup(name="subvla_ros", version="0.1.0", packages=["subvla_ros"],
      data_files=[("share/ament_index/resource_index/packages", ["resource/subvla_ros"]), ("share/subvla_ros", ["package.xml"]),
                  ("share/subvla_ros/launch", glob("launch/*.py"))],
      entry_points={"console_scripts": [f"{n}_node = subvla_ros.{n}_node:main" for n in ("sim", "pilot", "safety")]})
