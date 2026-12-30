"""When which log is uploaded and where it goes afterwards. No ROS in here."""
import glob
import http.client
import json
import os
import shutil
import threading
import time

import flightreview

SETTLE = 10.0               # s a log must keep its size, and the wait after a disarm
STATE_TIMEOUT = 3.0         # s without a vehicle state: unknown
RETRY_FIRST = 60.0
RETRY_MAX = 900.0
HISTORY = 20


def is_open(path):
    """True if a process of this user has the file open (PX4 writes via rpmsgfs-server)."""
    target = os.path.realpath(path)
    for link in glob.glob('/proc/[0-9]*/fd/*'):
        try:
            if os.readlink(link) == target:
                return True
        except OSError:
            pass
    return False


def find_logs(directory):
    logs = []
    for folder, _, names in os.walk(directory):
        logs += [os.path.join(folder, n) for n in names if n.lower().endswith('.ulg')]
    return sorted(logs)


def move_to_backup(path, backup_dir):
    """Move an uploaded log into <backup>/<today>/ without replacing a file."""
    folder = os.path.join(backup_dir, time.strftime('%Y-%m-%d'))
    os.makedirs(folder, exist_ok=True)
    stem, suffix = os.path.splitext(os.path.basename(path))
    target, number = os.path.join(folder, stem + suffix), 1
    while os.path.exists(target):
        target, number = os.path.join(folder, '%s-%d%s' % (stem, number, suffix)), number + 1
    shutil.move(path, target)
    return target


class Uploader:
    def __init__(self, state_file, log=print, clock=time.monotonic):
        self.state_file = state_file
        # "After boot": due at the start of the service and when the upload is enabled.
        self.scan_due = True
        self.log = log
        self.clock = clock
        self.lock = threading.Lock()
        self.settings = None
        self.armed = None           # None: unknown
        self.armed_seen = 0.0
        self.was_armed = False
        self.disarmed_at = None     # a disarm that still has to be handled
        self.queue = {}             # path: {'attempts', 'next', 'size', 'since'}
        self.current = ''
        self.percent = 0
        self.state = {'uploaded': {}, 'history': []}
        try:
            with open(state_file) as f:
                self.state.update(json.load(f))
        except (OSError, ValueError):
            pass

    def save_state(self):
        temp = self.state_file + '.tmp'
        with open(temp, 'w') as f:
            json.dump(self.state, f)
        os.replace(temp, self.state_file)

    def configure(self, settings):
        with self.lock:
            old = self.settings
            self.settings = settings
            if old and (old['log_dir'] != settings['log_dir'] or not settings['enabled']):
                self.queue.clear()
            if old and settings['enabled'] and any(
                    old[k] != settings[k] for k in ('enabled', 'log_dir', 'after_boot')):
                self.scan_due = True
            # New server or new texts: try waiting logs again at once.
            for entry in self.queue.values():
                entry['next'] = 0.0

    def vehicle(self, armed):
        """Take one vehicle state; None means that it cannot be trusted."""
        with self.lock:
            if armed is None:
                self.armed = None
                return
            if armed:
                self.disarmed_at = None
                self.was_armed = True
            elif self.was_armed:
                self.was_armed = False
                self.disarmed_at = self.clock()
            self.armed, self.armed_seen = armed, self.clock()

    def disarmed(self):
        return self.armed is False and self.clock() - self.armed_seen < STATE_TIMEOUT

    def collect(self):
        for path in find_logs(self.settings['log_dir']):
            self.queue.setdefault(path, {'attempts': 0, 'next': 0.0, 'size': -1, 'since': 0.0})

    def triggers(self):
        if not (self.settings and self.settings['enabled'] and self.disarmed()):
            return
        if self.scan_due:
            self.scan_due = False
            if self.settings['after_boot']:
                self.log('after boot or enabling: looking for logs')
                self.collect()
        if self.disarmed_at is not None and self.clock() - self.disarmed_at >= SETTLE:
            self.disarmed_at = None
            if self.settings['at_disarm']:
                self.log('PX4 disarmed: looking for logs')
                self.collect()

    def next_log(self):
        """The first log of the queue that is complete and due, or None."""
        now = self.clock()
        for path, entry in list(self.queue.items()):
            try:
                size = os.path.getsize(path)
            except OSError:
                del self.queue[path]
                continue
            if size != entry['size']:
                entry['size'], entry['since'] = size, now
            if size and now - entry['since'] >= SETTLE and now >= entry['next'] and not is_open(path):
                return path
        return None

    def step(self):
        """Handle the triggers and upload at most one log."""
        with self.lock:
            self.triggers()
            if not (self.settings and self.settings['enabled'] and self.disarmed()):
                return
            path = self.next_log()
            if not path:
                return
            settings, entry = dict(self.settings), self.queue[path]
            self.current, self.percent = path, 0
        try:
            self.send(settings, path, entry)
        finally:
            self.current = ''

    def send(self, settings, path, entry):
        name = os.path.relpath(path, settings['log_dir'])
        url = ''
        try:
            size = os.path.getsize(path)
            # An upload that only failed its check is checked again, not sent twice.
            key = '%s|%d|%s' % (path, size, settings['server'])
            log_id = self.state['uploaded'].get(key)
            if not log_id:
                self.log('uploading %s (%d bytes)' % (name, size))
                log_id = flightreview.upload(settings, path, lambda: not self.disarmed(), self.set_percent)
                self.state['uploaded'][key] = log_id
                self.save_state()
            url = '%s/plot_app?log=%s' % (settings['server'], log_id)
            try:
                flightreview.verify(settings, log_id, size)
            except flightreview.UploadError:
                del self.state['uploaded'][key]     # send it again next time
                raise
            target = move_to_backup(path, settings['backup_dir'])
        except flightreview.Aborted:
            self.record(name, False, '', 'stopped: PX4 is not disarmed')
            return
        except (flightreview.UploadError, OSError, http.client.HTTPException) as e:
            entry['attempts'] += 1
            wait = min(RETRY_FIRST * 2 ** (entry['attempts'] - 1), RETRY_MAX)
            entry['next'] = self.clock() + wait
            self.record(name, False, url, '%s (attempt %d, next in %d s)' % (e, entry['attempts'], wait))
            return
        self.state['uploaded'].pop(key, None)
        with self.lock:
            self.queue.pop(path, None)
        self.record(name, True, url, 'moved to ' + target)

    def set_percent(self, percent):
        self.percent = percent

    def record(self, name, ok, url, message):
        self.log('%s: %s %s' % (name, 'uploaded,' if ok else 'failed:', message))
        entry = {'time': int(time.time()), 'file': name, 'ok': ok, 'url': url, 'message': message[:300]}
        self.state['history'] = ([entry] + self.state['history'])[:HISTORY]
        self.save_state()

    def status(self):
        """For the web page. Must not block while a log is sent."""
        settings = self.settings or {}
        disarmed = self.disarmed()
        current = os.path.basename(self.current)
        if not settings.get('enabled'):
            text = 'disabled'
        elif self.armed is None or (not disarmed and not self.armed):
            text = 'no vehicle state from ' + settings['state_topic']
        elif self.armed:
            text = 'PX4 is armed'
        elif current:
            text = 'uploading %s (%d %%)' % (current, self.percent)
        else:
            text = 'waiting'
        try:
            found = len(find_logs(settings['log_dir'])) if settings else 0
        except OSError:
            found = 0
        return {'state': text, 'found': found, 'queued': len(self.queue),
                'history': self.state['history'][:10]}
