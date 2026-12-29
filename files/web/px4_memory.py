"""RAM of the flight controller.

PX4 does not send it over MAVLink, so the command "free" is run on the PX4
console (/dev/ttynsh). It only reads; it is not run while PX4 is armed or while
another process of this user has the console open.
"""
import glob
import os
import re
import select
import threading
import time
import tty

DEVICE = '/dev/ttynsh'
INTERVAL = 10.0     # s between two queries
UMEM = re.compile(rb'^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+\d+\s+\d+\s+Umem', re.MULTILINE)


def parse(output):
    """Bytes of the answer of "free" to a dict in bytes, or None."""
    m = UMEM.search(output.replace(b'\r', b''))
    if not m:
        return None
    total, used, free, max_used, _ = (int(v) for v in m.groups())
    return {'total': total, 'used': used, 'free': free, 'max_used': max_used}


def in_use(device):
    own = '/proc/%d/' % os.getpid()
    target = os.path.realpath(device)
    for link in glob.glob('/proc/[0-9]*/fd/*'):
        try:
            if not link.startswith(own) and os.readlink(link) == target:
                return True
        except OSError:
            pass                    # processes of other users
    return False


def query(device=DEVICE):
    fd = os.open(device, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        tty.setraw(fd)

        def read(seconds, done=None):
            data, end = b'', time.monotonic() + seconds
            while time.monotonic() < end and not (done and done.search(data.replace(b'\r', b''))):
                if select.select([fd], [], [], 0.1)[0]:
                    data += os.read(fd, 4096)
            return data

        read(0.2)                   # old output
        os.write(fd, b'\nfree\n')
        return parse(read(1.5, UMEM))
    finally:
        os.close(fd)


class Memory:
    def __init__(self, device=DEVICE):
        self.device = device
        self.lock = threading.Lock()
        self.tried = 0.0
        self.value = None           # (time of the value, dict)

    def read(self, armed):
        """Return the last values with their age in s, or None."""
        with self.lock:
            now = time.monotonic()
            if not armed and now - self.tried >= INTERVAL:
                self.tried = now
                try:
                    if not in_use(self.device):
                        values = query(self.device)
                        if values:
                            self.value = (time.monotonic(), values)
                except (OSError, ValueError):
                    pass
            if not self.value:
                return None
            return dict(self.value[1], age=round(time.monotonic() - self.value[0]))
