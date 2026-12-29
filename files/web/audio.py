"""Default volume settings in ~/audio/audio.conf (module 25-audio-config.sh).

The file is read by the shell scripts of ~/audio; only whole numbers are written
into it and every other line stays as it is.
"""
import os
import re
import subprocess

CONFIG = '~/audio/audio.conf'
APPLY = '~/audio/apply-levels.sh'
# key: highest value
LIMITS = {'DEFAULT_VOLUME': 100, 'OUTPUT_LEVEL': 127, 'DIGITAL_LEVEL': 127}


def load(path=CONFIG):
    """Return the values; None for a value that is missing or not a number."""
    with open(os.path.expanduser(path)) as f:
        text = f.read()
    values = {}
    for key in LIMITS:
        found = re.findall(r'^%s=(\d{1,3})[ \t]*$' % key, text, re.MULTILINE)
        values[key] = int(found[-1]) if found else None
    return values


def check(data):
    """Return the values as a dict or raise ValueError with the reason."""
    if not isinstance(data, dict):
        raise ValueError('no settings')
    for key, high in LIMITS.items():
        if type(data.get(key)) is not int or not 0 <= data[key] <= high:
            raise ValueError('%s must be a whole number from 0 to %d' % (key, high))
    return {key: data[key] for key in LIMITS}


def save(values, path=CONFIG):
    path = os.path.realpath(os.path.expanduser(path))
    with open(path) as f:
        text = f.read()
    for key, value in values.items():
        line = '%s=%d' % (key, value)
        text, count = re.subn(r'^%s=.*$' % key, line, text, flags=re.MULTILINE)
        if not count:
            text = text.rstrip('\n') + '\n' + line + '\n'
    temp = path + '.tmp'
    with open(temp, 'w') as f:
        f.write(text)
    os.chmod(temp, os.stat(path).st_mode & 0o777)
    os.replace(temp, path)


def apply(script=APPLY):
    """Set the mixer to the saved levels; return an error text, empty if it worked."""
    try:
        done = subprocess.run(['bash', os.path.expanduser(script)], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    if done.returncode:
        lines = done.stdout.decode(errors='replace').strip().splitlines()
        return lines[-1][:200] if lines else 'exit code %d' % done.returncode
    return ''
