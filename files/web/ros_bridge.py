"""ROS 2 side of the web interface: node list, PX4 status and the tracking class of
navq95_vision (topics under /neutron)."""
import threading

import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.signals import SignalHandlerOptions
from std_msgs.msg import String

NODE_NAME = 'navq95_web'


class RosBridge:
    def __init__(self):
        rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
        self.node = rclpy.create_node(NODE_NAME)
        self.lock = threading.Lock()        # rclpy calls from request threads
        self.classes = []
        self.tracking = ''
        self.model = ''
        self.rc_switch = ''
        self.follow = ''
        self.log_upload = ''
        latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                             durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.node.create_subscription(String, '/neutron/out/classes', self._on_classes, latched)
        self.node.create_subscription(
            String, '/neutron/out/trackingclass', self._on_tracking, latched)
        self.node.create_subscription(String, '/neutron/out/model', self._on_model, latched)
        self.node.create_subscription(String, '/rc_switch/status', self._on_rc_switch, latched)
        self.node.create_subscription(String, '/follow_me/status', self._on_follow, latched)
        self.node.create_subscription(String, '/log_upload/status', self._on_log_upload, latched)
        self.publisher = self.node.create_publisher(String, '/neutron/in/trackingclass', 10)
        try:
            from px4 import Px4
            self.px4 = Px4(self.node)
        except ImportError as e:        # MAVROS messages not installed
            print('PX4 status not available: %r' % e, flush=True)
            self.px4 = None
        executor = SingleThreadedExecutor()
        executor.add_node(self.node)
        threading.Thread(target=executor.spin, daemon=True).start()

    def _on_classes(self, msg):
        self.classes = [c for c in msg.data.split('\n') if c]

    def _on_model(self, msg):
        self.model = msg.data

    def _on_log_upload(self, msg):
        self.log_upload = msg.data

    def log_upload_status(self):
        """State of the log upload service as JSON text, empty if it is not running."""
        with self.lock:
            running = self.node.count_publishers('/log_upload/status') > 0
        return self.log_upload if running else ''

    def _on_follow(self, msg):
        self.follow = msg.data

    def follow_status(self):
        """State of the follow-me node as JSON text, empty if it is not running."""
        with self.lock:
            running = self.node.count_publishers('/follow_me/status') > 0
        return self.follow if running else ''

    def _on_rc_switch(self, msg):
        self.rc_switch = msg.data

    def _on_tracking(self, msg):
        self.tracking = msg.data

    def nodes(self):
        with self.lock:
            found = self.node.get_node_names_and_namespaces()
        names = sorted({
            namespace.rstrip('/') + '/' + name for name, namespace in found
            if name != NODE_NAME and not name.startswith('_')})
        return {'available': True, 'nodes': names}

    def rc_switch_status(self):
        """State of the RC switch node as JSON text, empty if it is not running."""
        with self.lock:
            running = self.node.count_publishers('/rc_switch/status') > 0
        return self.rc_switch if running else ''

    def vision(self):
        with self.lock:
            # Latched values stay after the vision node has stopped.
            running = self.node.count_publishers('/neutron/out/trackingclass') > 0
        return {
            'available': running and bool(self.classes),
            'classes': self.classes if running else [],
            'tracking': self.tracking if running else '',
            'model': self.model if running else '',
        }

    def set_tracking_class(self, name):
        if not self.vision()['available'] or name not in self.classes:
            return False
        with self.lock:
            self.publisher.publish(String(data=name))
        return True
