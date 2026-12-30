#!/usr/bin/env python3
"""Recording settings of MediaMTX: read, check and apply.

The web interface imports current() and check(). A root-owned copy of this file
is run by navq95-mediamtx-apply.service:

  mediamtx_record.py apply REQUEST CONFIG RESULT SERVICE USER

REQUEST is written by the web interface (an unprivileged user), so it is checked
again here. Only lines between the markers are changed; MediaMTX reloads the
file by itself. An empty SERVICE skips the health check (for tests).
"""
import json
import os
import pwd
import re
import stat
import subprocess
import sys
import time

import yaml

MAX_SIZE = 32 * 1024
BEGIN = '# >>> navq95_setup: recording >>>'
END = '# <<< navq95_setup: recording <<<'
# The defaults of MediaMTX 1.23, except that directory and file name are split.
DEFAULT = {
    'record': False,
    'streams': [],
    'directory': '',                # ~/recordings, see current()
    'fileName': '%Y-%m-%d_%H-%M-%S-%f_%z',
    'format': 'fmp4',
    'segmentDuration': '1h',
    'deleteAfter': '1d',
    'partDuration': '1s',
    'maxPartSize': '50M',
}
KEYS = {'format': 'recordFormat', 'segmentDuration': 'recordSegmentDuration',
        'deleteAfter': 'recordDeleteAfter', 'partDuration': 'recordPartDuration',
        'maxPartSize': 'recordMaxPartSize'}
SECONDS = {'ms': 0.001, 's': 1, 'm': 60, 'h': 3600, 'd': 86400}


def seconds(text):
    """Seconds of a duration like 500ms, 10s, 1h0m0s or 7d, or None."""
    parts = re.findall(r'(\d+)(ms|s|m|h|d)', text)
    if not parts or ''.join(n + u for n, u in parts) != text:
        return None
    return sum(int(n) * SECONDS[u] for n, u in parts)


def streams_of(config):
    """The single streams in a parsed configuration."""
    return [str(n) for n in (config.get('paths') or {})
            if n not in ('all', 'all_others') and str(n)[:1] != '~']


def check(data, streams, home):
    """Return the cleaned settings or raise ValueError with the reason."""
    if not isinstance(data, dict) or type(data.get('record')) is not bool:
        raise ValueError('no settings')
    result = {'record': data['record']}

    chosen = data.get('streams')
    if not isinstance(chosen, list) or any(s not in streams for s in chosen):
        raise ValueError('unknown stream')
    result['streams'] = [s for s in streams if s in chosen]
    if result['record'] and not result['streams']:
        raise ValueError('choose at least one stream to record')

    for key in ('directory', 'fileName', 'format', 'segmentDuration', 'deleteAfter',
                'partDuration', 'maxPartSize'):
        if not isinstance(data.get(key), str):
            raise ValueError(key + ' is missing')
        result[key] = data[key].strip()

    directory = result['directory']
    if not re.fullmatch(r'/[A-Za-z0-9_.+ /-]{1,200}', directory) or '..' in directory.split('/'):
        raise ValueError('the directory must be an absolute path without special characters')
    directory = os.path.normpath(directory)
    real = os.path.realpath(directory)
    if not any(real.startswith(root + '/') for root in (home, '/media', '/mnt')):
        raise ValueError('the directory must be below %s, /media or /mnt' % home)
    result['directory'] = directory

    name = result['fileName']
    codes = re.findall(r'%(.?)', name)
    if (not re.fullmatch(r'[A-Za-z0-9_.%-]{1,100}', name) or name.startswith('.')
            or any(c not in tuple('YmdHMSfsz') for c in codes) or 'f' not in codes
            or not ('s' in codes or set('YmdHMS') <= set(codes))):
        raise ValueError('the file name needs %Y %m %d %H %M %S (or %s) and %f')

    if result['format'] not in ('fmp4', 'mpegts'):
        raise ValueError('the format is fmp4 or mpegts')
    segment = seconds(result['segmentDuration'])
    if segment is None or not 1 <= segment <= 86400:
        raise ValueError('the segment duration must be 1s to 24h, like 10m')
    part = seconds(result['partDuration'])
    if part is None or not 0.1 <= part <= min(60, segment):
        raise ValueError('the part duration must be 100ms to 60s and not longer than a segment')
    keep = seconds(result['deleteAfter'])
    if keep is None or (keep and keep < segment):
        raise ValueError('delete after must be 0s (never) or at least one segment, like 7d')
    size = re.fullmatch(r'(\d{1,4})M', result['maxPartSize'])
    if not size or not 1 <= int(size[1]) <= 1000:
        raise ValueError('the maximum part size must be 1M to 1000M')
    return result


def current(text, home):
    """The settings in effect in a configuration file."""
    config = yaml.safe_load(text) or {}
    defaults = config.get('pathDefaults') or {}
    result = dict(DEFAULT, directory=os.path.join(home, 'recordings'))
    for key, name in KEYS.items():
        if name in defaults:
            result[key] = str(defaults[name])
    path = str(defaults.get('recordPath', ''))
    if '/%path/' in path:
        result['directory'], result['fileName'] = path.split('/%path/', 1)
    paths = config.get('paths') or {}
    result['streams'] = [s for s in streams_of(config)
                         if (paths[s] or {}).get('record', defaults.get('record'))]
    result['record'] = bool(result['streams'])
    return result


def without_blocks(text):
    lines, skip = [], False
    for line in text.split('\n'):
        if line.strip() == BEGIN:
            skip = True
        elif line.strip() == END and skip:
            skip = False
        elif not skip:
            lines.append(line)
    if skip:
        raise ValueError('a marker line is missing in the configuration')
    return '\n'.join(lines).rstrip('\n') + '\n'


def build(text, settings):
    """Return the configuration with these settings."""
    base = without_blocks(text)
    config = yaml.safe_load(base) or {}
    entries = [config.get('pathDefaults') or {}] + list((config.get('paths') or {}).values())
    if 'pathDefaults' in config or any(k.startswith('record') for e in entries if e for k in e):
        raise ValueError('the configuration has its own pathDefaults or record settings; not changed')

    pending = list(settings['streams']) if settings['record'] else []
    lines, inside = [], False
    for line in base.rstrip('\n').split('\n'):
        lines.append(line)
        if re.match(r'\S', line):
            inside = line.split('#')[0].rstrip() == 'paths:'
            continue
        entry = re.fullmatch(r'(\s+)([^\s#][^#]*?):\s*(#.*)?', line)
        if inside and entry and entry[2] in pending:
            inner = entry[1] + '  '
            # Keep the indentation of settings the stream already has.
            own = config['paths'][entry[2]]
            if own:
                raise ValueError('stream %s has its own settings; add record there by hand' % entry[2])
            lines += [inner + BEGIN, inner + 'record: yes', inner + END]
            pending.remove(entry[2])
    if pending:
        raise ValueError('no plain entry under "paths:" for: ' + ', '.join(pending))

    lines += ['', BEGIN, 'pathDefaults:',
              '  recordPath: ' + json.dumps(settings['directory'] + '/%path/' + settings['fileName'])]
    lines += ['  %s: %s' % (name, settings[key]) for key, name in KEYS.items()]
    lines += [END]
    new = '\n'.join(lines) + '\n'
    after = yaml.safe_load(new)
    wanted = set(settings['streams']) if settings['record'] else set()
    if {n for n, v in (after.get('paths') or {}).items() if v and v.get('record')} != wanted:
        raise ValueError('the streams could not be changed; edit the file by hand')
    return new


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
    return json.loads(data.decode())


def make_folders(settings, user):
    """Create the folders with the rights of the user, never with those of root.

    The user then owns the folders and can delete the recordings in them."""
    root = os.geteuid() == 0
    if root:
        os.initgroups(user.pw_name, user.pw_gid)
        os.setegid(user.pw_gid)
        os.seteuid(user.pw_uid)
    try:
        for stream in settings['streams']:
            folder = os.path.join(settings['directory'], stream)
            os.makedirs(folder, exist_ok=True)
            if not os.access(folder, os.W_OK):
                raise ValueError(folder + ' is not writable')
    finally:
        if root:
            os.seteuid(0)
            os.setegid(0)


def pid(service):
    done = subprocess.run(['systemctl', 'show', '-p', 'MainPID', '--value', service],
                          stdout=subprocess.PIPE, check=False)
    return done.stdout.decode().strip()


def apply(request, target, service, user):
    data = read_request(request)
    with open(target) as f:
        old = f.read()
    user = pwd.getpwnam(user)
    settings = check(data, streams_of(yaml.safe_load(old) or {}), user.pw_dir)
    new = build(old, settings)
    if settings['record']:
        make_folders(settings, user)
    if not os.path.exists(target + '.navq95-record.orig'):
        write(target + '.navq95-record.orig', old)
    write(target + '.bak', old)
    before = pid(service) if service else ''
    write(target, new)
    if service:
        time.sleep(5)       # MediaMTX reloads; it ends if it cannot use the file
        if pid(service) != before or before in ('', '0'):
            write(target, old)
            subprocess.run(['systemctl', 'restart', service], check=False)
            return False, 'MediaMTX did not accept the settings; the previous file is active again.'
    return True, 'Recording settings saved.'


def main(request, target, result, service, user):
    try:
        ok, message = apply(request, target, service, user)
    except (OSError, ValueError, KeyError, yaml.YAMLError) as e:
        ok, message = False, 'not applied: %s' % e
    write(result, json.dumps({'ok': ok, 'message': message, 'time': time.time()}))
    print(message)


if __name__ == '__main__':
    if len(sys.argv) != 7 or sys.argv[1] != 'apply':
        sys.exit(__doc__)
    main(*sys.argv[2:])
