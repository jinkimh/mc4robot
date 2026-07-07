from setuptools import setup

package_name = "bench_perception_pkg"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="MC4ROS2 Demo",
    maintainer_email="demo@example.com",
    description="Perception fixture for MC4ROS2 benchmark discovery.",
    license="Apache-2.0",
    entry_points={
        "console_scripts": [
            "perception_node = bench_perception_pkg.perception_node:main",
        ],
    },
)
