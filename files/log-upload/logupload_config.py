"""Settings of the PX4 log upload, shared by the upload service and the web page.

The web page writes ~/.config/navq95/log_upload.json; the service reads it again
when it changes.
"""
import json
import os
import re
from urllib.parse import urlsplit

CONFIG = '~/.config/navq95/log_upload.json'
ACCESS = ('link', 'public')
DEFAULT = {
    'enabled': False,
    'server': '',
    'fingerprint': '',
    'description': '{date} {filename}',
    'feedback': '',
    'email': '',
    'access': 'link',
    'log_dir': '/px4/log',
    'backup_dir': os.path.expanduser('~/PX4_log_backup'),
    'state_topic': '/mavros/state',
    'after_boot': True,
    'at_disarm': True,
}


def inside(path, parent):
    return os.path.commonpath([path, parent]) == parent


def check(data):
    """Return the cleaned settings or raise ValueError with the reason."""
    if not isinstance(data, dict):
        raise ValueError('no settings')
    result = {}
    for key, default in DEFAULT.items():
        value = data.get(key, default)
        if type(value) is not type(default):
            raise ValueError('%s has the wrong type' % key)
        if isinstance(value, str):
            value = value.replace('\r\n', '\n').strip()
            lines = key in ('description', 'feedback')
            if len(value) > 2000 or any(ord(c) < 32 and not (lines and c == '\n') for c in value):
                raise ValueError('%s is too long or has control characters' % key)
        result[key] = value

    if result['server']:
        url = urlsplit(result['server'])
        try:
            url.port
        except ValueError:
            raise ValueError('the server address has a wrong port')
        if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.query or url.fragment:
            raise ValueError('the server address must look like https://host or http://host:port')
        result['server'] = result['server'].rstrip('/')
    elif result['enabled']:
        raise ValueError('a log server is needed to enable the upload')

    fingerprint = result['fingerprint'].replace(':', '').lower()
    if fingerprint and not re.fullmatch('[0-9a-f]{64}', fingerprint):
        raise ValueError('the certificate fingerprint must be a SHA-256 value (64 hex digits)')
    result['fingerprint'] = fingerprint

    if result['email'] and not re.fullmatch(r'[^@\s]+@[^@\s]+', result['email']):
        raise ValueError('the email address is not valid')
    if result['access'] not in ACCESS:
        raise ValueError('unknown access setting')
    if not re.fullmatch(r'(/[A-Za-z_][A-Za-z0-9_]*)+', result['state_topic']):
        raise ValueError('the state topic must be a full ROS topic name, like /mavros/state')

    for key in ('log_dir', 'backup_dir'):
        path = os.path.expanduser(result[key])
        if not os.path.isabs(path) or os.path.normpath(path) == os.path.sep:
            raise ValueError('%s must be an absolute directory' % key)
        result[key] = os.path.normpath(path)
    log_dir, backup_dir = os.path.realpath(result['log_dir']), os.path.realpath(result['backup_dir'])
    if inside(backup_dir, log_dir) or inside(log_dir, backup_dir):
        raise ValueError('log and backup directory must not contain each other')
    return result


def load(path=CONFIG):
    """Return (settings, error text); the defaults if there is no file."""
    try:
        with open(os.path.expanduser(path), encoding='utf-8') as f:
            return check(json.load(f)), ''
    except FileNotFoundError:
        return dict(DEFAULT), ''
    except (OSError, ValueError) as e:
        return dict(DEFAULT), str(e)


def save(settings, path=CONFIG):
    path = os.path.expanduser(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + '.tmp'
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
        json.dump(settings, f, indent=2)
        f.write('\n')
    os.replace(temp, path)
