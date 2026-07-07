import rclpy
from geometry_msgs.msg import Twist
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
from rclpy.node import Node
from std_msgs.msg import String


class ControllerNode(Node):
    def __init__(self):
        super().__init__("bench_controller")
        self.control_group = MutuallyExclusiveCallbackGroup()
        self.sub = self.create_subscription(
            String,
            "/detections",
            self.on_detection,
            10,
            callback_group=self.control_group,
        )
        self.pub = self.create_publisher(
            Twist,
            "/cmd_vel",
            10,
            callback_group=self.control_group,
        )

    def on_detection(self, _msg):
        cmd = Twist()
        cmd.linear.x = 0.25
        self.pub.publish(cmd)


def main():
    rclpy.init()
    node = ControllerNode()
    rclpy.spin(node)
    node.destroy_node()
    rclpy.shutdown()

