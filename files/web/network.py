"""Network interfaces, addresses and default routes of the board (read only)."""
import json
import os
import subprocess


def ip(*args):
    done = subprocess.run(['ip', '-j', *args], stdout=subprocess.PIPE, timeout=10, check=True)
    return json.loads(done.stdout or b'[]')


def state(link):
    flags = link.get('flags', [])
    if 'UP' not in flags:
        return 'off'
    # Loopback, tunnels and modems report UNKNOWN; LOWER_UP says that they work.
    return 'up' if 'LOWER_UP' in flags else 'no link'


def kind(link, root):
    name = link['ifname']
    info = link.get('linkinfo', {}).get('info_kind')
    if os.path.isdir('%s/%s/wireless' % (root, name)):
        return 'Wi-Fi'
    if info:
        return {'dsa': 'switch port', 'wwan': 'mobile network', 'tun': 'tunnel'}.get(info, info)
    return {'ether': 'Ethernet'}.get(link.get('link_type'), link.get('link_type', ''))


def speed(name, root):
    """Link speed in Mbit/s of a hardware interface, or None."""
    if not os.path.exists('%s/%s/device' % (root, name)):
        return None
    try:
        with open('%s/%s/speed' % (root, name)) as f:
            value = int(f.read())
    except (OSError, ValueError):
        return None
    return value if value > 0 else None


def interfaces(links, root='/sys/class/net'):
    result = []
    for link in links:
        name, now = link['ifname'], state(link)
        mac = link.get('address') if link.get('link_type') == 'ether' else None
        result.append({
            'name': name, 'state': now, 'kind': kind(link, root), 'mac': mac,
            'mtu': link.get('mtu'), 'master': link.get('master'), 'parent': link.get('link'),
            'speed': speed(name, root) if now == 'up' else None,
            'addresses': ['%s/%s' % (a['local'], a['prefixlen'])
                          for a in link.get('addr_info', []) if 'local' in a],
        })
    return result


def routes(family):
    return [{'family': 'IPv6' if family == '-6' else 'IPv4', 'gateway': r.get('gateway'),
             'interface': r.get('dev'), 'source': r.get('prefsrc'), 'metric': r.get('metric', 0),
             'origin': r.get('protocol')}
            for r in ip(family, 'route', 'show', 'default')]


def status():
    # The kernel uses the default route with the lowest metric.
    default = sorted(routes('-4'), key=lambda r: r['metric']) + \
        sorted(routes('-6'), key=lambda r: r['metric'])
    return {'interfaces': interfaces(ip('-d', 'addr', 'show')), 'routes': default}
