"""Tests for Stage A collector."""

import sys
from pathlib import Path

import pytest

# Ensure app is importable
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.stages.a_collector import (
    infer_chains,
    _safe_path,
)


def test_safe_path_valid(tmp_path):
    sub = tmp_path / "subdir" / "file.py"
    sub.parent.mkdir()
    sub.write_text("# test")
    result = _safe_path(sub, tmp_path)
    assert result == sub


def test_safe_path_traversal(tmp_path):
    """Path traversal should raise ValueError."""
    evil_path = tmp_path / ".." / "etc" / "passwd"
    with pytest.raises(ValueError):
        _safe_path(evil_path, tmp_path)


def test_infer_chains_simple(sample_graph_json):
    """BFS chain inference should find camera→detector chain."""
    from app.models.stage_a import GraphJson
    graph = GraphJson(**sample_graph_json)
    chains = infer_chains(graph)
    assert len(chains) >= 1
    # The chain should include both nodes
    chain_nodes = set()
    for c in chains:
        chain_nodes.update(c.nodes)
    assert "/camera_node" in chain_nodes or "/detector_node" in chain_nodes


def test_infer_chains_empty():
    """Empty graph should return no chains."""
    from app.models.stage_a import GraphJson
    graph = GraphJson(nodes=[], topics=[], services=[], meta={})
    chains = infer_chains(graph)
    assert chains == []


def test_scan_packages_returns_list(tmp_path):
    """scan_packages on a minimal workspace should return a list."""
    from app.stages.a_collector import scan_packages

    # Create minimal ROS2 package structure
    pkg_dir = tmp_path / "src" / "my_pkg"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "package.xml").write_text(
        '<?xml version="1.0"?><package format="3"><name>my_pkg</name><version>0.0.1</version>'
        "<description>test</description><maintainer email=\"a@b.com\">A</maintainer>"
        "<license>Apache-2.0</license></package>"
    )
    (pkg_dir / "setup.py").write_text('from setuptools import setup\nsetup(name="my_pkg")')

    packages = scan_packages(tmp_path)
    assert isinstance(packages, list)
    assert any(p["name"] == "my_pkg" for p in packages)


def test_scan_packages_under_hidden_home_like_path(tmp_path):
    """Workspace under hidden parent dir (e.g., ~/.mc4ros2) should still scan packages."""
    from app.stages.a_collector import scan_packages

    ws_root = tmp_path / ".mc4ros2" / "sessions" / "sid" / "workspace" / "ros2_ws"
    pkg_dir = ws_root / "src" / "my_pkg"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "package.xml").write_text(
        '<?xml version="1.0"?><package format="3"><name>my_pkg</name><version>0.0.1</version>'
        "<description>test</description><maintainer email=\"a@b.com\">A</maintainer>"
        "<license>Apache-2.0</license></package>"
    )

    packages = scan_packages(ws_root)
    assert any(p["name"] == "my_pkg" for p in packages)


def test_launch_topic_hints_create_graph_edges(tmp_path):
    """Launch parameters/remappings with topic hints should produce topic connectivity."""
    from app.stages.a_collector import scan_packages, parse_launch_files, build_graph

    pkg_dir = tmp_path / "src" / "demo_pkg"
    launch_dir = pkg_dir / "launch"
    launch_dir.mkdir(parents=True)
    (pkg_dir / "package.xml").write_text(
        '<?xml version="1.0"?><package format="3"><name>demo_pkg</name><version>0.0.1</version>'
        "<description>test</description><maintainer email=\"a@b.com\">A</maintainer>"
        "<license>Apache-2.0</license></package>"
    )
    (launch_dir / "demo.launch.py").write_text(
        "from launch import LaunchDescription\n"
        "from launch_ros.actions import Node\n"
        "def generate_launch_description():\n"
        "    return LaunchDescription([\n"
        "        Node(\n"
        "            package='demo_pkg', executable='demo_node', name='demo_node',\n"
        "            parameters=[{'odom_topic': '/odom'}, {'cmd_pub_topic': '/cmd_vel'}],\n"
        "            remappings=[('/robot_description', 'ego_robot_description')],\n"
        "        )\n"
        "    ])\n"
    )

    packages = scan_packages(tmp_path)
    launch_nodes = parse_launch_files(packages)
    graph = build_graph(launch_nodes, callbacks=[], runtime=None)

    topics = {t.name for t in graph.topics}
    assert "/odom" in topics
    assert "/cmd_vel" in topics
    assert "/ego_robot_description" in topics


def test_launch_directional_topic_params_take_precedence_over_ambiguous_remaps(tmp_path):
    """Directional topic params should prevent remap hints from creating self-loop edges."""
    from app.stages.a_collector import scan_packages, parse_launch_files, build_graph, infer_chains

    pkg_dir = tmp_path / "src" / "bench_bringup"
    launch_dir = pkg_dir / "launch"
    launch_dir.mkdir(parents=True)
    (pkg_dir / "package.xml").write_text(
        '<?xml version="1.0"?><package format="3"><name>bench_bringup</name><version>0.0.1</version>'
        "<description>test</description><maintainer email=\"a@b.com\">A</maintainer>"
        "<license>Apache-2.0</license></package>"
    )
    (launch_dir / "critical_chain.launch.py").write_text(
        "from launch import LaunchDescription\n"
        "from launch_ros.actions import Node\n"
        "def generate_launch_description():\n"
        "    return LaunchDescription([\n"
        "        Node(package='bench_camera_pkg', executable='camera_node', name='bench_camera',\n"
        "             parameters=[{'pub_topic': '/camera/image_raw'}],\n"
        "             remappings=[('image_raw', '/camera/image_raw')]),\n"
        "        Node(package='bench_perception_pkg', executable='perception_node', name='bench_perception',\n"
        "             parameters=[{'sub_topic': '/camera/image_raw', 'pub_topic': '/detections'}],\n"
        "             remappings=[('image_raw', '/camera/image_raw'), ('detections', '/detections')]),\n"
        "        Node(package='bench_control_pkg', executable='controller_node', name='bench_controller',\n"
        "             parameters=[{'sub_topic': '/detections', 'cmd_topic': '/cmd_vel'}],\n"
        "             remappings=[('detections', '/detections'), ('cmd_vel', '/cmd_vel')]),\n"
        "    ])\n"
    )

    packages = scan_packages(tmp_path)
    launch_nodes = parse_launch_files(packages)
    graph = build_graph(launch_nodes, callbacks=[], runtime=None)

    assert {node.id for node in graph.nodes} == {"bench_camera", "bench_perception", "bench_controller"}
    topics = {topic.name: topic for topic in graph.topics}
    assert topics["/camera/image_raw"].publishers == ["bench_camera"]
    assert topics["/camera/image_raw"].subscribers == ["bench_perception"]
    assert topics["/detections"].publishers == ["bench_perception"]
    assert topics["/detections"].subscribers == ["bench_controller"]
    assert topics["/cmd_vel"].publishers == ["bench_controller"]
    assert topics["/cmd_vel"].subscribers == []

    chains = infer_chains(graph)
    assert [chain.nodes for chain in chains] == [["bench_camera", "bench_perception", "bench_controller"]]
    assert chains[0].topics == ["/camera/image_raw", "/detections", "/cmd_vel"]


def test_build_graph_merges_demo_package_callbacks_into_launch_nodes():
    """Demo callback package nodes should enrich launch nodes instead of duplicating them."""
    from app.stages.a_collector import build_graph

    launch_nodes = [
        {"package": "bench_camera_pkg", "executable": "camera_node", "name": "bench_camera"},
        {"package": "bench_perception_pkg", "executable": "perception_node", "name": "bench_perception"},
        {"package": "bench_control_pkg", "executable": "controller_node", "name": "bench_controller"},
    ]
    callbacks = [
        {"type": "publisher", "package": "bench_camera_pkg", "topic": "/camera/image_raw"},
        {"type": "subscription", "package": "bench_perception_pkg", "topic": "/camera/image_raw"},
        {"type": "publisher", "package": "bench_perception_pkg", "topic": "/perception/detections"},
        {"type": "subscription", "package": "bench_control_pkg", "topic": "/perception/detections"},
        {"type": "publisher", "package": "bench_control_pkg", "topic": "/cmd_vel"},
    ]

    graph = build_graph(launch_nodes, callbacks=callbacks, runtime=None)

    assert [node.id for node in graph.nodes] == [
        "bench_camera",
        "bench_perception",
        "bench_controller",
    ]
    topics = {topic.name: topic for topic in graph.topics}
    assert topics["/camera/image_raw"].publishers == ["bench_camera"]
    assert topics["/camera/image_raw"].subscribers == ["bench_perception"]
    assert topics["/perception/detections"].publishers == ["bench_perception"]
    assert topics["/perception/detections"].subscribers == ["bench_controller"]
    assert topics["/cmd_vel"].publishers == ["bench_controller"]


def test_parse_source_callbacks_with_optional_cpp(tmp_path):
    """C++ callback parsing should be optional and additive."""
    from app.stages.a_collector import scan_packages, parse_source_callbacks

    pkg_dir = tmp_path / "src" / "cpp_pkg"
    src_dir = pkg_dir / "src"
    src_dir.mkdir(parents=True)
    (pkg_dir / "package.xml").write_text(
        '<?xml version="1.0"?><package format="3"><name>cpp_pkg</name><version>0.0.1</version>'
        "<description>test</description><maintainer email=\"a@b.com\">A</maintainer>"
        "<license>Apache-2.0</license></package>"
    )
    (src_dir / "node.cpp").write_text(
        '#include <rclcpp/rclcpp.hpp>\n'
        'void foo(){\n'
        '  auto p = this->create_publisher<std_msgs::msg::String>("/chatter", 10);\n'
        '  auto s = this->create_subscription<std_msgs::msg::String>("/chatter", 10, [](auto){ });\n'
        '}\n'
    )

    packages = scan_packages(tmp_path)
    py_only = parse_source_callbacks(packages, include_cpp=False)
    with_cpp = parse_source_callbacks(packages, include_cpp=True)

    assert py_only == []
    topics = {c["topic"] for c in with_cpp}
    assert "/chatter" in topics
