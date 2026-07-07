import rclpy
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
from rclpy.node import Node
from sensor_msgs.msg import Image


class CameraNode(Node):
    def __init__(self):
        super().__init__("bench_camera")
        self.camera_group = MutuallyExclusiveCallbackGroup()
        self.pub = self.create_publisher(
            Image,
            "/camera/image_raw",
            10,
            callback_group=self.camera_group,
        )
        self.timer = self.create_timer(0.033, self.on_timer)

    def on_timer(self):
        self.pub.publish(Image())


def main():
    rclpy.init()
    node = CameraNode()
    rclpy.spin(node)
    node.destroy_node()
    rclpy.shutdown()

