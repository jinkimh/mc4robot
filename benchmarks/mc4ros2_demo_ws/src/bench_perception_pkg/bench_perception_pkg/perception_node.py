import rclpy
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.node import Node
from sensor_msgs.msg import Image
from std_msgs.msg import String


class PerceptionNode(Node):
    def __init__(self):
        super().__init__("bench_perception")
        self.perception_group = ReentrantCallbackGroup()
        self.sub = self.create_subscription(
            Image,
            "/camera/image_raw",
            self.on_image,
            10,
            callback_group=self.perception_group,
        )
        self.pub = self.create_publisher(
            String,
            "/detections",
            10,
            callback_group=self.perception_group,
        )

    def on_image(self, _msg):
        out = String()
        out.data = "demo_detection"
        self.pub.publish(out)


def main():
    rclpy.init()
    node = PerceptionNode()
    rclpy.spin(node)
    node.destroy_node()
    rclpy.shutdown()

