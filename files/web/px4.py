"""PX4 status collected from MAVROS topics."""
import collections
import threading
import time

from mavros_msgs.msg import GPSRAW, ExtendedState, RCIn, State, StatusText, SysStatus
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import BatteryState

STALE = 5.0     # s without a message: the value is not shown any more

FIX = ['no GPS', 'no fix', '2D fix', '3D fix', 'DGPS', 'RTK float', 'RTK fixed',
       'static', 'PPP']
MAV_STATE = ['unknown', 'boot', 'calibrating', 'standby', 'active', 'critical',
             'emergency', 'power off', 'flight termination']
LANDED = ['unknown', 'on ground', 'in air', 'taking off', 'landing']
SEVERITY = ['emergency', 'alert', 'critical', 'error', 'warning', 'notice', 'info', 'debug']
# Bits of MAV_SYS_STATUS_SENSOR.
SENSORS = [
    'gyro', 'accelerometer', 'magnetometer', 'barometer', 'airspeed', 'GPS', 'optical flow',
    'vision position', 'laser position', 'external ground truth', 'angular rate control',
    'attitude stabilization', 'yaw position', 'altitude control', 'position control',
    'motor outputs', 'RC receiver', 'gyro 2', 'accelerometer 2', 'magnetometer 2',
    'geofence', 'AHRS', 'terrain', 'reverse motor', 'logging', 'battery', 'proximity',
    'satcom', 'pre-arm check', 'obstacle avoidance', 'propulsion',
]


def name(table, index):
    return table[index] if 0 <= index < len(table) else str(index)


class Px4:
    def __init__(self, node):
        self.lock = threading.Lock()
        self.last = {}                                  # topic -> (time, message)
        self.messages = collections.deque(maxlen=50)    # status texts since the start
        for key, kind, topic in (
                ('state', State, '/mavros/state'),
                ('extended', ExtendedState, '/mavros/extended_state'),
                ('gps', GPSRAW, '/mavros/gpsstatus/gps1/raw'),
                ('system', SysStatus, '/mavros/sys_status'),
                ('battery', BatteryState, '/mavros/battery'),
                ('rc', RCIn, '/mavros/rc/in')):
            node.create_subscription(
                kind, topic, lambda msg, k=key: self._store(k, msg), qos_profile_sensor_data)
        node.create_subscription(
            StatusText, '/mavros/statustext/recv', self._on_text, qos_profile_sensor_data)

    def _store(self, key, msg):
        with self.lock:
            self.last[key] = (time.monotonic(), msg)

    def _on_text(self, msg):
        with self.lock:
            self.messages.appendleft(
                {'time': time.time(), 'severity': msg.severity,
                 'level': name(SEVERITY, msg.severity), 'text': msg.text})

    def armed(self):
        state = self._current().get('state')
        return bool(state and state.connected and state.armed)

    def _current(self):
        limit = time.monotonic() - STALE
        with self.lock:
            return {k: m for k, (t, m) in self.last.items() if t > limit}

    def rc_channels(self):
        rc = self._current().get('rc')
        return list(rc.channels) if rc else []

    def status(self):
        now = self._current()
        result = {'connected': False}
        state = now.get('state')
        if state:
            result.update(connected=state.connected, armed=state.armed, mode=state.mode,
                          system=name(MAV_STATE, state.system_status))
        if not result['connected']:
            now = {}
        if 'extended' in now:
            result['landed'] = name(LANDED, now['extended'].landed_state)
        gps = now.get('gps')
        if gps:
            result['gps'] = {
                'fix': name(FIX, gps.fix_type),
                'ok': gps.fix_type >= 3,
                'satellites': None if gps.satellites_visible == 255 else gps.satellites_visible,
                'hdop': None if gps.eph >= 9999 else gps.eph / 100,
                'latitude': gps.lat / 1e7 if gps.fix_type >= 2 else None,
                'longitude': gps.lon / 1e7 if gps.fix_type >= 2 else None,
                'altitude': gps.alt / 1000 if gps.fix_type >= 3 else None,
            }
        battery = now.get('battery')
        if battery:
            result['battery'] = {
                'voltage': round(battery.voltage, 2),
                'percent': round(battery.percentage * 100) if battery.percentage >= 0 else None,
            }
        system = now.get('system')
        if system:
            bad = system.sensors_enabled & ~system.sensors_health
            result['load'] = system.load / 10
            result['unhealthy'] = [n for bit, n in enumerate(SENSORS) if bad & (1 << bit)]
        with self.lock:
            result['messages'] = list(self.messages)
        return result
