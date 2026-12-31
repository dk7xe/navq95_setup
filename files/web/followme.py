"""Settings of the follow-me node (package navq95_follow in navq95_ros2).

The web page edits ~/.config/navq95/follow.yaml; the node reads the file when it
changes, uses it only while offboard mode is not active and publishes its state
on /follow_me/status. Comments and settings not shown here stay as they are.
"""
import json
import math
import os
import re

CONFIG = '~/.config/navq95/follow.yaml'

# (key, label, default, lowest, highest); the type is that of the default.
GROUPS = (
    ('Control', (
        ('enable_control', 'Send setpoints to PX4 (off: dry run)', False, None, None),
    )),
    ('Detection', (
        ('min_score', 'Lowest probability', 0.5, 0.05, 1.0),
        ('confirm_frames', 'Detections in a row before moving', 5, 1, 60),
        ('target_timeout', 'Stop flying after this long without the object (s)', 0.5, 0.1, 3.0),
    )),
    ('Kalman filter and tracking', (
        ('filter_enabled', 'Filter and stay on one object', True, None, None),
        ('filter_noise_deg', 'Scatter of a measured angle (deg), higher = smoother', 2.0, 0.1, 20.0),
        ('filter_motion_deg', 'How quickly the object moves (deg/s2), higher = faster', 20.0, 1.0, 200.0),
        ('filter_width_noise', 'Scatter of the box width (part of the image)', 0.03, 0.005, 0.3),
        ('filter_width_motion', 'How quickly the box width changes', 0.1, 0.01, 2.0),
        ('gate_deg', 'Further off than this is another object (deg)', 15.0, 2.0, 40.0),
        ('coast_time', 'Keep searching a lost object (s)', 1.0, 0.0, 5.0),
    )),
    ('Forward flight', (
        ('max_speed', 'Highest speed (m/s)', 1.0, 0.0, 3.0),
        ('max_accel', 'Acceleration (m/s2)', 0.5, 0.05, 3.0),
        ('stop_width_ratio', 'Stop at this box width (part of the image)', 0.5, 0.05, 0.9),
        ('resume_shrink', 'Resume when this much smaller again (0.1 = 10 %)', 0.1, 0.0, 0.5),
    )),
    ('Yaw', (
        ('yaw_gain', 'Gain', 1.0, 0.0, 3.0),
        ('max_yaw_rate_deg', 'Highest rate (deg/s)', 45.0, 0.0, 120.0),
        ('yaw_deadband_deg', 'Dead band (deg)', 2.0, 0.0, 15.0),
    )),
    ('Height (above ground)', (
        ('min_height', 'Minimum height (m)', 1.0, 0.5, 10.0),
        ('max_height', 'Maximum height (m)', 3.0, 0.8, 20.0),
        ('climb_gain', 'Gain', 1.0, 0.0, 3.0),
        ('max_climb', 'Highest climb and descent speed (m/s)', 0.4, 0.0, 1.5),
        ('climb_deadband_deg', 'Dead band (deg)', 1.5, 0.0, 10.0),
        ('height_gain', 'Gain near the limits', 0.8, 0.1, 3.0),
        ('min_climb', 'Lowest climb speed below the minimum (m/s)', 0.2, 0.0, 1.0),
        ('height_margin', 'No descent this close above the minimum (m)', 0.1, 0.0, 1.0),
        ('range_timeout', 'Without lidar this long: use ALTITUDE (s)', 0.6, 0.2, 3.0),
        ('altitude_timeout', 'Without any height this long: stop (s)', 1.0, 0.2, 3.0),
    )),
    ('Camera', (
        ('camera_pitch_deg', 'Camera pitch (deg), up positive, 0 level', 17.0, -90.0, 45.0),
        ('camera_hfov_deg', 'Horizontal field of view (deg)', 38.9, 10.0, 150.0),
        ('camera_delay', 'Delay from picture to detection (s)', 0.1, 0.0, 0.5),
    )),
    ('Announcement', (
        ('announce', 'Say "<class> detected" (class: see Vision page)', True, None, None),
        ('announce_after', 'Again after this long without the object (s)', 5.0, 0.0, 600.0),
    )),
)
FIELDS = {f[0]: f for _, fields in GROUPS for f in fields}
MAX_TEXT = 200
OBSOLETE = ('announce_text',)     # removed from the file when saving


def schema():
    """The groups and fields for the page."""
    def kind(default):
        return {bool: 'bool', int: 'int', float: 'float', str: 'text'}[type(default)]

    return [{'title': title, 'fields': [
        {'key': k, 'label': label, 'type': kind(default), 'default': default,
         'min': low, 'max': high}
        for k, label, default, low, high in fields]} for title, fields in GROUPS]


def line_of(key):
    """Pattern of a setting: indent and key, value, comment."""
    return re.compile(r'^([ \t]+%s:[ \t]*)("(?:[^"\\]|\\.)*"|[^#\n]*?)([ \t]*#[^\n]*)?$'
                      % re.escape(key), re.M)


def parse(text):
    """Return the known settings in the text; anything unreadable is left out."""
    values = {}
    for key, field in FIELDS.items():
        match = line_of(key).search(text)
        if not match:
            continue
        raw, default = match.group(2).strip(), field[2]
        try:
            if isinstance(default, bool):
                values[key] = {'true': True, 'false': False}[raw.lower()]
            elif isinstance(default, str):
                values[key] = json.loads(raw) if raw.startswith('"') else raw.strip("'")
            else:
                values[key] = type(default)(float(raw))
        except (KeyError, ValueError, OverflowError):
            pass
    return values


def check(data):
    """Return all settings, cleaned, or raise ValueError with the reason."""
    if not isinstance(data, dict):
        raise ValueError('no settings')
    values = {}
    for key, (_, label, default, low, high) in FIELDS.items():
        value = data.get(key)
        if isinstance(default, bool):
            if not isinstance(value, bool):
                raise ValueError('%s: on or off expected' % label)
        elif isinstance(default, str):
            value = value.strip() if isinstance(value, str) else ''
            if not value or len(value) > MAX_TEXT or not value.isprintable():
                raise ValueError('%s: 1 to %d characters' % (label, MAX_TEXT))
        else:
            if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError('%s: a number from %g to %g' % (label, low, high))
            if isinstance(default, int):
                if value != int(value):
                    raise ValueError('%s: a whole number' % label)
                value = int(value)
            else:
                value = float(value)
        values[key] = value
    if values['min_height'] >= values['max_height']:
        raise ValueError('the minimum height must be below the maximum height')
    return values


def render(text, values):
    """Put the values into the text; add the ones it does not hold yet."""
    added = []
    for key in OBSOLETE:
        text = re.sub(r'^[ \t]+%s:.*\n' % key, '', text, flags=re.M)
    for key, value in values.items():
        written = json.dumps(value)         # true, 1.0, 5, "text"
        text, found = line_of(key).subn(
            lambda m: m.group(1) + written + (m.group(3) or ''), text, count=1)
        if not found:
            added.append('    %s: %s\n' % (key, written))
    if added:
        if not re.search(r'^[ \t]+ros__parameters:', text, re.M):
            raise ValueError('the file has no ros__parameters section')
        text = text.rstrip('\n') + '\n' + ''.join(added)
    return text


def load(path=CONFIG):
    """Return (settings with defaults, installed, error text)."""
    values = {key: field[2] for key, field in FIELDS.items()}
    try:
        with open(os.path.expanduser(path), encoding='utf-8') as f:
            values.update(parse(f.read(65536)))
    except FileNotFoundError:
        return values, False, ''
    except (OSError, ValueError) as e:
        return values, True, str(e)
    return values, True, ''


def save(values, path=CONFIG):
    path = os.path.expanduser(path)
    try:
        with open(path, encoding='utf-8') as f:
            text = f.read(65536)
    except FileNotFoundError:
        raise ValueError('follow-me is not installed (no follow.yaml)') from None
    text = render(text, values)
    temp = path + '.tmp'
    with open(temp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    os.replace(temp, path)
