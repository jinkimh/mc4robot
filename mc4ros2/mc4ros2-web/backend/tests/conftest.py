"""Test configuration and fixtures."""

from pathlib import Path
import pytest


@pytest.fixture
def tmp_session_dir(tmp_path: Path):
    """Create a temporary session directory with A/B/C/D/export subdirs."""
    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    return tmp_path


@pytest.fixture
def sample_graph_json():
    """Graph with a camera→detector→cmd_vel chain (sensor to actuator)."""
    return {
        "nodes": [
            {
                "id": "/camera_node",
                "package": "camera_pkg",
                "executable": "camera_node",
                "namespace": "/",
                "publishers": ["/camera/image"],
                "subscribers": [],
                "services": [],
                "callback_groups": ["MutuallyExclusive"],
                "executor": "SingleThreadedExecutor",
            },
            {
                "id": "/detector_node",
                "package": "detect_pkg",
                "executable": "detector_node",
                "namespace": "/",
                "publishers": ["/cmd_vel"],
                "subscribers": ["/camera/image"],
                "services": [],
                "callback_groups": ["MutuallyExclusive"],
                "executor": "SingleThreadedExecutor",
            },
        ],
        "topics": [
            {
                "name": "/camera/image",
                "type": "sensor_msgs/msg/Image",
                "publishers": ["/camera_node"],
                "subscribers": ["/detector_node"],
                "qos": {
                    "reliability": "reliable",
                    "durability": "volatile",
                    "depth": 1,
                    "deadline_ms": 33,
                },
            },
            {
                "name": "/cmd_vel",
                "type": "geometry_msgs/msg/Twist",
                "publishers": ["/detector_node"],
                "subscribers": [],
                "qos": {
                    "reliability": "reliable",
                    "durability": "volatile",
                    "depth": 1,
                },
            },
        ],
        "services": [],
        "meta": {"workspace_path": "/tmp/test_ws"},
    }
