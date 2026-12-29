#!/usr/bin/env python3
"""mavlink-router configuration: parse, check and apply.

The web interface imports parse() and check(). A root-owned copy of this file is
run by navq95-mavlink-apply.service to install a new configuration:

  mavlink_config.py apply REQUEST TARGET RESULT SERVICE

REQUEST is written by the web interface (an unprivileged user), so it is checked
again here. An empty SERVICE skips the restart (for tests).
"""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time

MAX_SIZE = 32 * 1024
# Section types and the keys each of them needs (lower case).
SECTIONS = {
    'general': (),
    'uartendpoint': ('device',),
    'udpendpoint': ('mode', 'address'),
    'tcpendpoint': ('address', 'port'),
}
# mavlink-router runs as root: flight logs may only be written below this folder.
LOG_DIR = '/var/log/'


def parse(text):
    """Return ([{'type', 'name', 'keys': [[key, value]], 'line'}], [error])."""
    sections, errors, current = [], [], None
    for number, line in enumerate(text.split('\n'), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        header = re.fullmatch(r'\[\s*(\S+)(?:\s+(\S+))?\s*\]', line)
        if header:
            current = {'type': header[1], 'name': header[2] or '', 'keys': [], 'line': number}
            sections.append(current)
        elif '=' in line and current is not None:
            key, value = line.split('=', 1)
            current['keys'].append([key.strip(), value.strip()])
        else:
            errors.append('line %d: neither a section, a key=value pair nor a comment' % number)
    return sections, errors


def check(text):
    """Return a list of errors; empty if the configuration looks usable."""
    if len(text.encode()) > MAX_SIZE:
        return ['the file is too large']
    if any(ord(c) < 32 and c not in '\n\t' for c in text):
        return ['the file contains control characters']
    sections, errors = parse(text)
    seen = set()
    for s in sections:
        where = 'line %d, [%s%s]' % (s['line'], s['type'], ' ' + s['name'] if s['name'] else '')
        kind = s['type'].lower()
        if kind not in SECTIONS:
            errors.append(where + ': unknown section type')
            continue
        if (kind == 'general') == bool(s['name']):
            errors.append(where + (': takes no name' if s['name'] else ': needs a name'))
        if (kind, s['name'].lower()) in seen:
            errors.append(where + ': defined twice')
        seen.add((kind, s['name'].lower()))
        keys = {k.lower(): v for k, v in s['keys']}
        needed = SECTIONS[kind]
        if kind == 'udpendpoint' and keys.get('mode', '').lower() == 'server':
            needed += ('port',)
        errors += ['%s: %s is missing' % (where, k) for k in needed if not keys.get(k)]
        if 'port' in keys and not (keys['port'].isdigit() and 0 < int(keys['port']) < 65536):
            errors.append(where + ': invalid port')
        log = keys.get('log')
        if log and not (os.path.normpath(log) + '/').startswith(LOG_DIR):
            errors.append(where + ': Log must be a folder below ' + LOG_DIR)
    return errors


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


# ---- apply (as root) --------------------------------------------------------

def write(path, text, mode=0o644):
    temp = path + '.new'
    with open(temp, 'w', newline='\n') as f:
        f.write(text)
    os.chmod(temp, mode)
    os.replace(temp, path)


def read_request(path):
    """Read and remove the request; a link or a huge file is refused."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError('not a regular file')
            data = f.read(MAX_SIZE + 1)
    finally:
        if os.path.lexists(path):
            os.unlink(path)
    if len(data) > MAX_SIZE:
        raise ValueError('the file is too large')
    return data.decode()


def restart(service):
    """Restart and return True if the service still runs a moment later."""
    subprocess.run(['systemctl', 'restart', service], check=False)
    time.sleep(3)
    return subprocess.run(['systemctl', 'is-active', '--quiet', service]).returncode == 0


def apply(request, target, service):
    text = read_request(request)
    errors = check(text)
    if errors:
        return False, '; '.join(errors)
    with open(target) as f:
        old = f.read()
    if not os.path.exists(target + '.navq95.orig'):
        write(target + '.navq95.orig', old)
    write(target + '.bak', old)
    write(target, text)
    if not service or restart(service):
        return True, 'Configuration saved and mavlink-router restarted.'
    write(target, old)
    if restart(service):
        return False, 'mavlink-router did not start; the previous configuration is active again.'
    return False, 'mavlink-router did not start, also not with the previous configuration.'


def main(request, target, result, service):
    try:
        ok, message = apply(request, target, service)
    except (OSError, ValueError) as e:
        ok, message = False, 'not applied: %s' % e
    write(result, json.dumps({'ok': ok, 'message': message, 'time': time.time()}))
    print(message)


if __name__ == '__main__':
    if len(sys.argv) != 6 or sys.argv[1] != 'apply':
        sys.exit(__doc__)
    main(*sys.argv[2:])
