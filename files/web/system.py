"""Clock, CPU load, temperatures and memory of the board."""
import glob
import os
import threading
import time

# The zones of the voltage regulators report a constant 105 degrees C on the
# NavQ95; that is not a measurement.
SKIP_ZONES = ('pf09', 'pf53')


def read(path):
    with open(path) as f:
        return f.read().strip()


def temperatures(root='/sys/class/thermal'):
    result = []
    for zone in sorted(glob.glob(root + '/thermal_zone*')):
        try:
            name = read(zone + '/type')
            if not name.startswith(SKIP_ZONES):
                result.append({'name': name.replace('-thermal', ''),
                               'celsius': round(int(read(zone + '/temp')) / 1000, 1)})
        except (OSError, ValueError):
            pass
    return result


def memory(path='/proc/meminfo'):
    """RAM in bytes. Available includes what the kernel frees from its caches."""
    values = {}
    for line in read(path).split('\n'):
        key, _, rest = line.partition(':')
        values[key] = int(rest.split()[0]) * 1024
    return {'total': values['MemTotal'], 'available': values['MemAvailable'],
            'swap_total': values.get('SwapTotal', 0), 'swap_free': values.get('SwapFree', 0)}


class System:
    def __init__(self):
        self.lock = threading.Lock()
        self.sample = self._times()     # (busy, total) of all processors
        self.sampled = time.monotonic()
        self.percent = None

    @staticmethod
    def _times():
        values = [int(v) for v in read('/proc/stat').split('\n', 1)[0].split()[1:9]]
        total = sum(values)
        return total - values[3] - values[4], total     # without idle and iowait

    def status(self):
        with self.lock:
            # Load over the time since the last sample, at least one second.
            if time.monotonic() - self.sampled >= 1:
                busy, total = self._times()
                if total > self.sample[1]:
                    self.percent = round(100 * (busy - self.sample[0]) / (total - self.sample[1]))
                self.sample, self.sampled = (busy, total), time.monotonic()
            percent = self.percent
        return {
            'time': time.strftime('%Y-%m-%d %H:%M:%S %Z'),
            'cpu': percent,
            'load': [round(v, 2) for v in os.getloadavg()],
            'cpus': os.cpu_count(),
            'temperatures': temperatures(),
            'memory': memory(),
        }
