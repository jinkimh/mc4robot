from setuptools import setup

package_name = "bench_bringup"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (f"share/{package_name}/launch", ["launch/critical_chain.launch.py"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="MC4ROS2 Demo",
    maintainer_email="demo@example.com",
    description="Launch fixture for the MC4ROS2 demo benchmark workspace.",
    license="Apache-2.0",
)
