"""Configuration of the RC switch node (package navq95_rc_switch in navq95_ros2).

The web page writes ~/.config/navq95/rc_switch.json; the node reads it when it
changes and publishes its state on /rc_switch/status.
"""
import json
import os

CONFIG = '~/.config/navq95/rc_switch.json'
AUDIO_DIR = '~/audio/audiofiles'
POSITIONS = {'2way': 2, '3way': 3, '6pos': 6}
ACTIONS = ('none', 'command', 'play', 'say', 'flightmode')
MODES = ('MANUAL', 'ACRO', 'ALTCTL', 'POSCTL', 'STABILIZED', 'OFFBOARD', 'AUTO.LOITER',
         'AUTO.MISSION', 'AUTO.RTL', 'AUTO.LAND', 'AUTO.TAKEOFF', 'AUTO.FOLLOW_TARGET',
         'AUTO.PRECLAND')
MAX_VALUE = 500
DEFAULT = {
    'enabled': False, 'channel': 11, 'type': '3way', 'thresholds': [1300, 1700],
    'positions': [{'action': 'none', 'value': ''}] * 3,
}


def audio_files(directory=AUDIO_DIR):
    try:
        names = os.listdir(os.path.expanduser(directory))
    except OSError:
        return []
    # Names starting with a dot are temporary files of say.sh.
    return sorted(n for n in names if n.lower().endswith('.mp3') and not n.startswith('.'))


def check(data, files):
    """Return the cleaned configuration or raise ValueError with the reason."""
    def number(value, low, high, what):
        if type(value) is not int or not low <= value <= high:
            raise ValueError('%s must be a whole number from %d to %d' % (what, low, high))
        return value

    if not isinstance(data, dict) or data.get('type') not in POSITIONS:
        raise ValueError('unknown switch type')
    count = POSITIONS[data['type']]
    thresholds, positions = data.get('thresholds'), data.get('positions')
    if not isinstance(thresholds, list) or len(thresholds) != count - 1:
        raise ValueError('%s needs %d thresholds' % (data['type'], count - 1))
    thresholds = [number(t, 800, 2200, 'a threshold') for t in thresholds]
    if any(a >= b for a, b in zip(thresholds, thresholds[1:])):
        raise ValueError('the thresholds must rise from position to position')
    if not isinstance(positions, list) or len(positions) != count:
        raise ValueError('%s needs %d positions' % (data['type'], count))

    cleaned = []
    for index, entry in enumerate(positions, 1):
        action = entry.get('action') if isinstance(entry, dict) else None
        value = str(entry.get('value', '')).strip() if action else ''
        where = 'position %d: ' % index
        if action not in ACTIONS:
            raise ValueError(where + 'unknown action')
        if action == 'none':
            value = ''
        elif not value:
            raise ValueError(where + 'the value is empty')
        if len(value) > MAX_VALUE or any(ord(c) < 32 for c in value):
            raise ValueError(where + 'the value is too long or has control characters')
        if action == 'play' and value not in files:
            raise ValueError(where + 'no such audio file')
        if action == 'flightmode' and value not in MODES:
            raise ValueError(where + 'unknown flight mode')
        cleaned.append({'action': action, 'value': value})

    return {
        'enabled': data.get('enabled') is True,
        'channel': number(data.get('channel'), 1, 18, 'the channel'),
        'type': data['type'], 'thresholds': thresholds, 'positions': cleaned,
    }


def load(path=CONFIG):
    """Return (configuration, error text)."""
    try:
        with open(os.path.expanduser(path)) as f:
            data = json.load(f)
    except FileNotFoundError:
        return DEFAULT, ''
    except (OSError, ValueError) as e:
        return DEFAULT, str(e)
    return (data, '') if isinstance(data, dict) else (DEFAULT, 'not a configuration')


def save(config, path=CONFIG):
    path = os.path.expanduser(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + '.tmp'
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:
        json.dump(config, f, indent=2)
        f.write('\n')
    os.replace(temp, path)
