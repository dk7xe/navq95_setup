#!/usr/bin/env python3
"""Service log-upload-bootup: uploads PX4 logs to a Flight Review server.

It listens to the vehicle state on the configured topic and publishes its own
state on /log_upload/status.
"""
import json
import os
import signal
import threading
import time

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.signals import SignalHandlerOptions
from rosidl_runtime_py.utilities import get_message
from std_msgs.msg import String

import logupload_config
from uploader import Uploader

HERE = os.path.dirname(os.path.abspath(__file__))


def armed_of(msg):
    """True/False from a state message, None if it says nothing about PX4."""
    if hasattr(msg, 'armed'):           # mavros_msgs/State
        return msg.armed if msg.connected else None
    return msg.arming_state == 2        # px4_msgs/VehicleStatus


class LogUpload(Node):
    def __init__(self):
        super().__init__('log_upload')
        with open('/proc/sys/kernel/random/boot_id') as f:
            boot_id = f.read().strip()
        self.uploader = Uploader(os.path.join(HERE, 'state.json'), boot_id,
                                 log=lambda text: self.get_logger().info(text))
        self.signature = None
        self.settings = None
        self.error = ''
        self.subscription = None
        self.topic = ''
        latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                             durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.publisher = self.create_publisher(String, '/log_upload/status', latched)
        self.load()
        self.create_timer(1.0, self.tick)

    def load(self):
        """Read the settings again if the file changed."""
        try:
            info = os.stat(os.path.expanduser(logupload_config.CONFIG))
            signature = (info.st_mtime_ns, info.st_size, info.st_ino)
        except OSError:
            signature = ()
        if signature == self.signature:
            return
        self.signature = signature
        self.settings, self.error = logupload_config.load()
        if self.error:
            self.get_logger().error('configuration: ' + self.error)
        self.uploader.configure(self.settings)

    def subscribe(self):
        """Subscribe to the state topic once its type is known."""
        topic = self.settings['state_topic']
        if topic == self.topic:
            return
        if self.subscription:
            self.destroy_subscription(self.subscription)
            self.subscription, self.topic = None, ''
            self.uploader.vehicle(None)
        for name, types in self.get_topic_names_and_types():
            if name == topic:
                for kind in types:
                    if kind in ('mavros_msgs/msg/State', 'px4_msgs/msg/VehicleStatus'):
                        try:
                            message = get_message(kind)
                        except (ImportError, AttributeError, ValueError):
                            continue
                        self.subscription = self.create_subscription(
                            message, topic, lambda msg: self.uploader.vehicle(armed_of(msg)),
                            qos_profile_sensor_data)
                        self.topic = topic
                        self.get_logger().info('vehicle state from %s (%s)' % (topic, kind))
                        return

    def tick(self):
        self.load()
        self.subscribe()
        status = self.uploader.status()
        status['config_error'] = self.error
        self.publisher.publish(String(data=json.dumps(status)))


def work(node, stop):
    while not stop.wait(1.0):
        try:
            node.uploader.step()
        except Exception as e:      # keep the service alive, show the reason
            node.get_logger().error('upload: %s' % e)
            time.sleep(30)


def main():
    # systemd and Ctrl+C only set a flag, so that rclpy is shut down in order.
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    stop = threading.Event()
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: stop.set())
    node = LogUpload()
    threading.Thread(target=work, args=(node, stop), daemon=True).start()
    try:
        while not stop.is_set() and rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.2)
    except ExternalShutdownException:
        pass
    finally:
        stop.set()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
