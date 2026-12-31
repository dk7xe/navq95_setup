#!/usr/bin/env python3
"""NavQ95 web interface: password-protected HTTPS status and control page.

  server.py --dir ~/web                 run the server
  server.py --dir ~/web set-password    set the login password

Pages: status, vision, follow-me, MediaMTX streams, mavlink-router configuration, PX4,
RC switch, network, audio.

Only the Python standard library is used; ros_bridge.py needs rclpy.
To add a function, add a handler to GET_ROUTES or POST_ROUTES and a section to
static/index.html.
"""
import argparse
import base64
import configparser
import getpass
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import socket
from urllib.parse import parse_qs, urlsplit
import ssl
import subprocess
import sys
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import audio
import followme
import logupload_config
import mavlink_config
import mediamtx_record
import network
import px4_memory
import rcswitch
import system
import vision_model

MIN_PASSWORD = 8
SESSION_SECONDS = 12 * 3600
MAX_FAILURES = 5            # wrong passwords from one address ...
LOCK_SECONDS = 60           # ... lock it out this long
MAX_BODY = 64 * 1024
COOKIE = '__Host-session'
SCRYPT = {'n': 2 ** 14, 'r': 8, 'p': 1}

STATIC = {
    '/app.js': ('app.js', 'text/javascript'),
    '/login.js': ('login.js', 'text/javascript'),
    '/style.css': ('style.css', 'text/css'),
}


# ---- password -------------------------------------------------------------

def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return 'scrypt$%s$%s' % (base64.b64encode(salt).decode(), base64.b64encode(key).decode())


def check_password(password, stored):
    try:
        scheme, salt, _ = stored.split('$')
        expected = hash_password(password, base64.b64decode(salt))
    except ValueError:
        return False
    return scheme == 'scrypt' and hmac.compare_digest(expected, stored)


def set_password(path):
    """Ask twice on the terminal and store only the hash."""
    if not sys.stdin.isatty():
        sys.exit('A terminal is needed to enter the password.')
    while True:
        first = getpass.getpass('New web password (at least %d characters): ' % MIN_PASSWORD)
        if len(first) < MIN_PASSWORD:
            print('Too short.')
        elif getpass.getpass('Repeat: ') != first:
            print('The two entries differ.')
        else:
            break
    temp = path + '.tmp'
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:
        f.write(hash_password(first) + '\n')
    os.replace(temp, path)
    print('Password stored (hash only): %s' % path)


class Auth:
    """Sessions are kept in memory: a restart of the service logs everyone out."""

    def __init__(self, hash_file):
        self.hash_file = hash_file
        self.lock = threading.Lock()
        self.hashing = threading.Semaphore(2)   # scrypt needs 16 MB per check
        self.sessions = {}                      # token -> expiry
        self.failures = {}                      # address -> (count, locked until)

    def login(self, address, password):
        """Return (token, None) or (None, reason)."""
        now = time.monotonic()
        with self.lock:
            count, until = self.failures.get(address, (0, 0))
            if now < until:
                return None, 'locked'
            # Count before checking, so parallel attempts cannot pass the limit.
            count += 1
            if count >= MAX_FAILURES:
                self.failures[address] = (0, now + LOCK_SECONDS)
            else:
                self.failures[address] = (count, 0)
        with open(self.hash_file) as f:
            stored = f.read().strip()
        with self.hashing:
            ok = check_password(password, stored)
        if not ok:
            time.sleep(1)
            return None, 'wrong'
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.failures.pop(address, None)
            self.sessions = {t: e for t, e in self.sessions.items() if e > now}
            self.sessions[token] = now + SESSION_SECONDS
        return token, None

    def valid(self, token):
        with self.lock:
            return bool(token) and self.sessions.get(token, 0) > time.monotonic()

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)


# ---- service status -------------------------------------------------------

class Services:
    """State of the systemd units listed in web.conf. A leading '?' hides a
    unit that is not installed (for alternatives such as the two routers)."""

    PROPERTIES = ('Id', 'Description', 'LoadState', 'ActiveState', 'SubState', 'Type', 'Result',
                  'ExecMainStartTimestamp', 'ActiveEnterTimestamp', 'NRestarts')

    def __init__(self, groups):
        self.groups = groups            # [(title, [unit, ...])]
        self.lock = threading.Lock()
        self.cache = (0.0, None)

    def read(self):
        with self.lock:
            if time.monotonic() - self.cache[0] > 2:
                self.cache = (time.monotonic(), self._query())
            return self.cache[1]

    def _query(self):
        result = []
        for title, names in self.groups:
            units = [n.lstrip('?') for n in names]
            output = subprocess.run(
                ['systemctl', 'show', '--property=' + ','.join(self.PROPERTIES), '--', *units],
                capture_output=True, text=True, timeout=10, check=True).stdout
            rows = []
            for name, block in zip(names, output.strip().split('\n\n')):
                p = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
                missing = p.get('LoadState') == 'not-found'
                if missing and name.startswith('?'):
                    continue
                state, level = unit_state(p, missing)
                rows.append({
                    'name': name.lstrip('?'),
                    'description': '' if missing else p.get('Description', ''),
                    'state': state,
                    'level': level,
                    'since': p.get('ActiveEnterTimestamp', ''),
                    'restarts': int(p.get('NRestarts') or 0),
                })
            result.append({'title': title, 'units': rows})
        return result


def unit_state(p, missing):
    """Return (text, level) with level ok, warn, bad or off."""
    active, sub = p.get('ActiveState', ''), p.get('SubState', '')
    if missing:
        return 'not installed', 'off'
    if active == 'active':
        return sub, 'ok'
    # A oneshot unit (boot sound) is inactive after it ran successfully.
    if (p.get('Type') == 'oneshot' and active == 'inactive' and p.get('Result') == 'success'
            and p.get('ExecMainStartTimestamp')):
        return 'done', 'ok'
    if active in ('activating', 'reloading', 'deactivating'):
        return sub or active, 'warn'
    return active or 'unknown', 'bad' if active == 'failed' else 'off'


# ---- HTTPS ----------------------------------------------------------------

class Server(ThreadingHTTPServer):
    daemon_threads = True
    address_family = socket.AF_INET6

    def __init__(self, port, context, app):
        self.context = context
        self.app = app
        super().__init__(('::', port), Handler)

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)   # IPv4 too
        super().server_bind()

    def finish_request(self, request, client_address):
        # TLS handshake in the request's own thread, so a slow client blocks nobody.
        request.settimeout(30)
        try:
            with self.context.wrap_socket(request, server_side=True) as connection:
                self.RequestHandlerClass(connection, client_address, self)
        except (ssl.SSLError, OSError):
            pass                        # e.g. the browser rejected the certificate


class Handler(BaseHTTPRequestHandler):
    server_version = 'navq95-web'
    sys_version = ''

    def log_message(self, *args):
        pass                            # no request log; logins are reported

    def send_file(self, path, name):
        """Send a file as download, without reading it into memory."""
        with open(path, 'rb') as f:
            # A file that is still recorded grows: send what it has now.
            left = os.fstat(f.fileno()).st_size
            self.send_response(200)
            self.send_header('Content-Type', 'video/mp4' if path.endswith('.mp4') else 'video/mp2t')
            self.send_header('Content-Length', str(left))
            self.send_header('Content-Disposition', 'attachment; filename="%s"' % name)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            if self.command == 'HEAD':
                return
            try:
                while left:
                    chunk = f.read(min(left, 1 << 18))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except OSError:
                pass                    # the browser stopped the download
            if left:
                self.close_connection = True

    def token(self):
        try:
            morsel = SimpleCookie(self.headers.get('Cookie', '')).get(COOKIE)
        except CookieError:
            return None
        return morsel.value if morsel else None

    def send(self, code, body=b'', content_type='application/json', headers=()):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; connect-src 'self' https://*:%d; "
                         "frame-ancestors 'none'; base-uri 'none'" % self.server.app.stream_port)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def page(self, name):
        """An HTML page with the host name filled in."""
        with open(os.path.join(self.server.app.directory, 'static', name), 'rb') as f:
            host = html.escape(socket.gethostname()).encode()
            self.send(200, f.read().replace(b'{{host}}', host), 'text/html')

    def static(self, name, content_type):
        with open(os.path.join(self.server.app.directory, 'static', name), 'rb') as f:
            self.send(200, f.read(), content_type)

    def do_GET(self):
        path = self.path.split('?', 1)[0]
        authenticated = self.server.app.auth.valid(self.token())
        if path == '/':
            self.page('index.html' if authenticated else 'login.html')
        elif path in STATIC:
            self.static(*STATIC[path])
        elif path in GET_ROUTES:
            if not authenticated:
                return self.send(401, {'error': 'not logged in'})
            self.run(GET_ROUTES[path])
        else:
            self.send(404, {'error': 'not found'})

    do_HEAD = do_GET

    def do_POST(self):
        path = self.path.split('?', 1)[0]
        # Reject requests started by other web sites.
        origin = self.headers.get('Origin')
        if origin and origin != 'https://' + self.headers.get('Host', ''):
            return self.send(403, {'error': 'wrong origin'})
        try:
            length = int(self.headers.get('Content-Length', 0))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            return self.send(413, {'error': 'request too large'})
        body = self.rfile.read(length)
        if path == '/api/login':
            return self.run(login, body)
        if not self.server.app.auth.valid(self.token()):
            return self.send(401, {'error': 'not logged in'})
        if path not in POST_ROUTES:
            return self.send(404, {'error': 'not found'})
        self.run(POST_ROUTES[path], body)

    def run(self, route, *args):
        try:
            route(self, *args)
        except (ValueError, KeyError, TypeError):
            self.send(400, {'error': 'bad request'})
        except Exception as e:                      # keep the server running
            print('error in %s: %r' % (self.path, e), flush=True)
            self.send(500, {'error': 'internal error'})




class Redirect(BaseHTTPRequestHandler):
    """Plain HTTP: send everything to the same address on HTTPS."""
    server_version = 'navq95-web'
    sys_version = ''
    timeout = 30

    def log_message(self, *args):
        pass

    def redirect(self):
        host = re.match(r'(\[[0-9a-fA-F:.]+\]|[A-Za-z0-9.-]+)(:\d+)?$',
                        self.headers.get('Host', ''))
        if not host:
            return self.send_error(400)
        port = self.server.https_port
        self.send_response(308)
        self.send_header('Location', 'https://%s%s%s' % (
            host.group(1), '' if port == 443 else ':%d' % port,
            self.path if self.path.startswith('/') else '/'))
        self.send_header('Content-Length', '0')
        self.end_headers()

    do_GET = do_HEAD = do_POST = redirect


class RedirectServer(ThreadingHTTPServer):
    daemon_threads = True
    address_family = socket.AF_INET6

    def __init__(self, port, https_port):
        self.https_port = https_port
        super().__init__(('::', port), Redirect)

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)   # IPv4 too
        super().server_bind()


# ---- routes ---------------------------------------------------------------

def login(handler, body):
    token, reason = handler.server.app.auth.login(
        handler.client_address[0], str(json.loads(body)['password']))
    print('login from %s: %s' % (handler.client_address[0], reason or 'ok'), flush=True)
    if reason:
        return handler.send(429 if reason == 'locked' else 401, {'error': reason})
    cookie = '%s=%s; Path=/; Max-Age=%d; Secure; HttpOnly; SameSite=Strict' % (
        COOKIE, token, SESSION_SECONDS)
    handler.send(200, {}, headers=[('Set-Cookie', cookie)])


def logout(handler, body):
    handler.server.app.auth.logout(handler.token())
    handler.send(200, {}, headers=[
        ('Set-Cookie', '%s=; Path=/; Max-Age=0; Secure; HttpOnly' % COOKIE)])


def status(handler):
    app = handler.server.app
    handler.send(200, {
        'host': socket.gethostname(),
        'system': app.system.status(),
        'services': app.services.read(),
        'ros': app.ros.nodes() if app.ros else {'available': False, 'nodes': []},
    })


def vision(handler):
    ros = handler.server.app.ros
    info = ros.vision() if ros else {'available': False, 'classes': [], 'tracking': ''}
    app = handler.server.app
    info['stream'] = {'port': app.stream_port, 'path': app.stream_path}
    try:
        info['next'] = vision_model.load()
    except (OSError, ValueError):
        info['next'] = None             # navq95_vision is not installed
    handler.send(200, info)


def set_tracking_class(handler, body):
    name = json.loads(body)['class']
    ros = handler.server.app.ros
    if not ros or not ros.set_tracking_class(name):
        return handler.send(409, {'error': 'unknown class or vision node not running'})
    print('tracking class set to %s by %s' % (name, handler.client_address[0]), flush=True)
    handler.send(200, {})


def set_model(handler, body):
    name = json.loads(body)['model']
    try:
        vision_model.save(name)
    except ValueError as e:
        return handler.send(422, {'error': str(e)})
    except OSError as e:
        return handler.send(500, {'error': str(e)})
    print('vision model set to %s by %s' % (name, handler.client_address[0]), flush=True)
    handler.send(200, {})


def network_status(handler):
    handler.send(200, network.status())


def audio_settings(handler):
    try:
        handler.send(200, {'config': audio.load(), 'limits': audio.LIMITS})
    except OSError as e:
        handler.send(200, {'config': None, 'error': str(e)})


def save_audio(handler, body):
    try:
        values = audio.check(json.loads(body))
        audio.save(values)
    except ValueError as e:
        return handler.send(422, {'error': str(e)})
    except OSError as e:
        return handler.send(500, {'error': str(e)})
    error = audio.apply()
    print('audio settings saved by %s' % handler.client_address[0], flush=True)
    handler.send(200, {'apply_error': error})


def log_upload(handler):
    ros = handler.server.app.ros
    config, error = logupload_config.load()
    try:
        node = json.loads(ros.log_upload_status()) if ros else None
    except ValueError:
        node = None
    handler.send(200, {'config': config, 'error': error, 'node': node})


def save_log_upload(handler, body):
    try:
        config = logupload_config.check(json.loads(body))
        logupload_config.save(config)
    except ValueError as e:
        return handler.send(422, {'error': str(e)})
    except OSError as e:
        return handler.send(500, {'error': str(e)})
    print('log upload settings saved by %s' % handler.client_address[0], flush=True)
    handler.send(200, {})


RECORDINGS = ('.mp4', '.ts')
MAX_LISTED = 500


def recording_path(directory, name):
    """The path of a recording, or None for anything outside the directory."""
    root = os.path.realpath(directory)
    path = os.path.realpath(os.path.join(root, name))
    if path.startswith(root + os.sep) and path.endswith(RECORDINGS) and os.path.isfile(path):
        return path
    return None


def recording_file(handler):
    """Download of one recording: ?name=<stream>/<file>."""
    app = handler.server.app
    name = parse_qs(urlsplit(handler.path).query).get('name', [''])[0]
    with open(app.mediamtx_config) as f:
        directory = mediamtx_record.current(f.read(), os.path.expanduser('~'))['directory']
    path = None if '\0' in name else recording_path(directory, name)
    if not path:
        return handler.send(404, {'error': 'no such recording'})
    handler.send_file(path, re.sub(r'[^A-Za-z0-9_.+-]', '_', name))


def recorded(directory):
    """The recordings, newest first, their number and size and the free space."""
    found = []
    for folder, _, names in os.walk(directory):
        for name in names:
            if name.endswith(RECORDINGS) and not os.path.islink(os.path.join(folder, name)):
                path = os.path.join(folder, name)
                try:
                    info = os.stat(path)
                except OSError:
                    continue
                found.append({'name': os.path.relpath(path, directory), 'size': info.st_size,
                              'time': int(info.st_mtime)})
    found.sort(key=lambda entry: entry['time'], reverse=True)
    count, size = len(found), sum(entry['size'] for entry in found)
    while not os.path.isdir(directory):
        directory = os.path.dirname(directory)
    disk = os.statvfs(directory)
    return {'files': count, 'bytes': size, 'free': disk.f_bavail * disk.f_frsize,
            'list': found[:MAX_LISTED]}


def recording(app):
    try:
        with open(app.mediamtx_config) as f:
            settings = mediamtx_record.current(f.read(), os.path.expanduser('~'))
        state = recorded(settings['directory'])
    except Exception as e:      # an unexpected file must not break the streams
        return {'error': str(e)}
    try:
        with open(app.record_result) as f:
            result = json.load(f)
    except (OSError, ValueError):
        result = None
    return dict(state, settings=settings, result=result,
                editable=os.path.isdir(os.path.dirname(app.record_request)),
                pending=os.path.exists(app.record_request))


def save_recording(handler, body):
    """Hand new recording settings to the root helper."""
    app = handler.server.app
    try:
        with open(app.mediamtx_config) as f:
            text = f.read()
        home = os.path.expanduser('~')
        settings = mediamtx_record.check(
            json.loads(body), mediamtx_record.streams_of(mediamtx_record.yaml.safe_load(text) or {}), home)
        mediamtx_record.build(text, settings)
    except ValueError as e:
        return handler.send(422, {'error': str(e)})
    except (OSError, mediamtx_record.yaml.YAMLError) as e:
        return handler.send(500, {'error': str(e)})
    if not os.path.isdir(os.path.dirname(app.record_request)):
        return handler.send(409, {'error': 'Editing is not installed.'})
    with app.mavlink_lock:
        if os.path.exists(app.record_request):
            return handler.send(409, {'error': 'The previous change is still being applied.'})
        temp = app.record_request + '.tmp'
        with open(temp, 'w') as f:
            json.dump(settings, f)
        os.replace(temp, app.record_request)
    print('recording settings sent by %s' % handler.client_address[0], flush=True)
    handler.send(202, {})


def mediamtx(handler):
    """The streams configured in MediaMTX."""
    app = handler.server.app
    try:
        import yaml
        with open(app.mediamtx_config) as f:
            paths = (yaml.safe_load(f) or {}).get('paths') or {}
    except (ImportError, OSError, ValueError) as e:
        return handler.send(200, {'available': False, 'error': str(e), 'streams': []})
    # "all_others" and regular expressions are not single streams.
    streams = [str(n) for n in paths if n not in ('all', 'all_others') and str(n)[:1] != '~']
    handler.send(200, {'available': True, 'streams': streams, 'port': app.stream_port,
                       'recording': recording(app)})


def px4(handler):
    ros = handler.server.app.ros
    if not ros or not ros.px4:
        return handler.send(200, {'connected': False, 'messages': []})
    status = ros.px4.status()
    if status['connected']:
        status['memory'] = handler.server.app.memory.read(status.get('armed', True))
    handler.send(200, status)


def mavlink(handler):
    app = handler.server.app
    try:
        with open(app.mavlink_config) as f:
            text = f.read()
    except OSError as e:
        return handler.send(200, {'available': False, 'error': str(e)})
    try:
        with open(app.mavlink_result) as f:
            result = json.load(f)
    except (OSError, ValueError):
        result = None
    sections, errors = mavlink_config.parse(text)
    handler.send(200, {
        'available': True, 'path': app.mavlink_config, 'text': text,
        'version': mavlink_config.digest(text), 'sections': sections, 'errors': errors,
        'editable': os.path.isdir(os.path.dirname(app.mavlink_request)),
        'pending': os.path.exists(app.mavlink_request), 'result': result})


def save_mavlink(handler, body):
    """Hand a new configuration to the root helper."""
    app = handler.server.app
    data = json.loads(body)
    text = str(data['text']).replace('\r\n', '\n')
    if not text.endswith('\n'):
        text += '\n'
    errors = mavlink_config.check(text)
    if errors:
        return handler.send(422, {'error': '; '.join(errors)})
    with open(app.mavlink_config) as f:
        if data['version'] != mavlink_config.digest(f.read()):
            return handler.send(409, {'error': 'The file was changed in the meantime; reload it.'})
    if app.ros and app.ros.px4 and app.ros.px4.armed():
        return handler.send(409, {'error': 'PX4 is armed: restarting mavlink-router is refused.'})
    if not os.path.isdir(os.path.dirname(app.mavlink_request)):
        return handler.send(409, {'error': 'Editing is not installed.'})
    with app.mavlink_lock:
        if os.path.exists(app.mavlink_request):
            return handler.send(409, {'error': 'The previous change is still being applied.'})
        temp = app.mavlink_request + '.tmp'
        with open(temp, 'w', newline='\n') as f:
            f.write(text)
        os.replace(temp, app.mavlink_request)
    print('mavlink-router configuration sent by %s' % handler.client_address[0], flush=True)
    handler.send(202, {})


def rc_switch(handler):
    ros = handler.server.app.ros
    config, error = rcswitch.load()
    try:
        node = json.loads(ros.rc_switch_status()) if ros else None
    except ValueError:
        node = None
    handler.send(200, {
        'config': config, 'error': error, 'node': node,
        'files': rcswitch.audio_files(), 'modes': rcswitch.MODES,
        'channels': ros.px4.rc_channels() if ros and ros.px4 else []})


def save_rc_switch(handler, body):
    try:
        config = rcswitch.check(json.loads(body), rcswitch.audio_files())
    except ValueError as e:
        return handler.send(422, {'error': str(e)})
    rcswitch.save(config)
    print('RC switch configuration saved by %s' % handler.client_address[0], flush=True)
    handler.send(200, {})


def follow_me(handler):
    ros = handler.server.app.ros
    config, installed, error = followme.load()
    try:
        node = json.loads(ros.follow_status()) if ros else None
    except ValueError:
        node = None
    handler.send(200, {
        'config': config, 'installed': installed, 'error': error, 'node': node,
        'groups': followme.schema()})


def save_follow_me(handler, body):
    try:
        followme.save(followme.check(json.loads(body)))
    except ValueError as e:
        return handler.send(422, {'error': str(e)})
    print('follow-me settings saved by %s' % handler.client_address[0], flush=True)
    handler.send(200, {})


GET_ROUTES = {
    '/api/status': status,
    '/api/vision': vision,
    '/api/mediamtx': mediamtx,
    '/api/mavlink': mavlink,
    '/api/px4': px4,
    '/api/network': network_status,
    '/api/audio': audio_settings,
    '/api/logupload': log_upload,
    '/api/mediamtx/file': recording_file,
    '/api/rcswitch': rc_switch,
    '/api/followme': follow_me,
}
POST_ROUTES = {
    '/api/logout': logout,
    '/api/vision/trackingclass': set_tracking_class,
    '/api/vision/model': set_model,
    '/api/mavlink': save_mavlink,
    '/api/mediamtx/recording': save_recording,
    '/api/rcswitch': save_rc_switch,
    '/api/followme': save_follow_me,
    '/api/audio': save_audio,
    '/api/logupload': save_log_upload,
}


# ---- main -----------------------------------------------------------------

class App:
    def __init__(self, directory, config):
        self.directory = directory
        self.auth = Auth(os.path.join(directory, 'password.hash'))
        self.services = Services(
            [(title, units.split()) for title, units in config.items('services')])
        self.stream_port = config.getint('vision', 'webrtc_port', fallback=8889)
        self.stream_path = config.get('vision', 'stream', fallback='neutron')
        self.mediamtx_config = config.get('mediamtx', 'config',
                                          fallback='/usr/local/etc/mediamtx.yml')
        self.record_request = os.path.join(directory, 'mediamtx', 'request.json')
        self.record_result = '/run/navq95-mediamtx/result.json'
        self.mavlink_config = '/etc/mavlink-router/main.conf'
        # The request folder exists if modules/60-web.sh installed the root helper.
        self.mavlink_request = os.path.join(directory, 'mavlink', 'request.conf')
        self.mavlink_result = '/run/navq95-mavlink/result.json'
        self.mavlink_lock = threading.Lock()
        self.memory = px4_memory.Memory()
        self.system = system.System()
        try:
            from ros_bridge import RosBridge
            self.ros = RosBridge()
        except Exception as e:          # the page works without ROS
            print('ROS 2 not available: %r' % e, flush=True)
            self.ros = None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', nargs='?', default='run', choices=['run', 'set-password'])
    parser.add_argument('--dir', default=os.path.dirname(os.path.abspath(__file__)),
                        help='folder with web.conf, password.hash and static/')
    parser.add_argument('--port', type=int, help='overrides web.conf')
    args = parser.parse_args()

    if args.command == 'set-password':
        return set_password(os.path.join(args.dir, 'password.hash'))

    config = configparser.ConfigParser()
    config.optionxform = str            # keep the case of group titles
    with open(os.path.join(args.dir, 'web.conf')) as f:
        config.read_file(f)
    if not os.path.isfile(os.path.join(args.dir, 'password.hash')):
        sys.exit('No password set. Run: server.py --dir %s set-password' % args.dir)

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    # The board certificate of modules/15-certificate.sh.
    tls = os.path.expanduser('~/.config/navq95/tls')
    context.load_cert_chain(
        config.get('server', 'certificate', fallback=os.path.join(tls, 'cert.pem')),
        config.get('server', 'key', fallback=os.path.join(tls, 'key.pem')))
    port = args.port or config.getint('server', 'port', fallback=443)
    server = Server(port, context, App(args.dir, config))
    # 0 switches the redirect off.
    http_port = config.getint('server', 'http_port', fallback=80)
    if http_port:
        redirect = RedirectServer(http_port, port)
        threading.Thread(target=redirect.serve_forever, daemon=True).start()
        print('redirecting port %d to HTTPS' % http_port, flush=True)
    print('listening on port %d' % port, flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
