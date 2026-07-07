from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    camera = Node(
        package="bench_camera_pkg",
        executable="camera_node",
        name="bench_camera",
        namespace="/bench",
        parameters=[{"pub_topic": "/camera/image_raw", "frame_id": "demo_camera"}],
        remappings=[("image_raw", "/camera/image_raw")],
    )

    perception = Node(
        package="bench_perception_pkg",
        executable="perception_node",
        name="bench_perception",
        namespace="/bench",
        parameters=[
            {
                "sub_topic": "/camera/image_raw",
                "pub_topic": "/detections",
                "max_latency_ms": 35.0,
            }
        ],
        remappings=[
            ("image_raw", "/camera/image_raw"),
            ("detections", "/detections"),
        ],
    )

    controller = Node(
        package="bench_control_pkg",
        executable="controller_node",
        name="bench_controller",
        namespace="/bench",
        parameters=[
            {
                "sub_topic": "/detections",
                "cmd_topic": "/cmd_vel",
                "control_period_ms": 20.0,
            }
        ],
        remappings=[
            ("detections", "/detections"),
            ("cmd_vel", "/cmd_vel"),
        ],
    )

    return LaunchDescription([camera, perception, controller])
