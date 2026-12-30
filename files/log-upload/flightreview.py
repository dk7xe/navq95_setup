"""Upload of one ULog file to a Flight Review server (standard library only)."""
import hashlib
import http.client
import json
import os
import re
import ssl
import time
import uuid
from urllib.parse import parse_qs, urlsplit

TIMEOUT = 180       # s without an answer; the server parses the log before it answers
CHUNK = 65536


class UploadError(Exception):
    pass


class Aborted(Exception):
    """The upload was stopped on request, for example because PX4 was armed."""


def variables(path):
    """{date}, {time} and {filename} of a log; PX4 names them <date>/<time>.ulg."""
    name = os.path.basename(path)
    changed = time.localtime(os.path.getmtime(path))
    folder = os.path.basename(os.path.dirname(path))
    clock = re.match(r'(\d\d)_(\d\d)_(\d\d)', name)
    return {
        '{date}': folder if re.fullmatch(r'\d{4}-\d\d-\d\d', folder) else time.strftime('%Y-%m-%d', changed),
        '{time}': ':'.join(clock.groups()) if clock else time.strftime('%H:%M:%S', changed),
        '{filename}': name,
    }


def fill(text, values):
    for key, value in values.items():
        text = text.replace(key, value)
    return text


def connect(settings):
    """Return (open connection, path prefix) to the server in the settings."""
    url = urlsplit(settings['server'])
    if url.scheme == 'http':
        connection = http.client.HTTPConnection(url.hostname, url.port, timeout=TIMEOUT)
        connection.connect()
    else:
        context = ssl.create_default_context()
        pinned = settings['fingerprint']
        if pinned:
            # A self-signed certificate: compare its fingerprint instead.
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        connection = http.client.HTTPSConnection(url.hostname, url.port, timeout=TIMEOUT, context=context)
        connection.connect()
        if pinned:
            certificate = connection.sock.getpeercert(binary_form=True)
            if hashlib.sha256(certificate).hexdigest() != pinned:
                connection.close()
                raise UploadError('the certificate of the server does not have the configured fingerprint')
    return connection, url.path.rstrip('/')


def upload(settings, path, abort=lambda: False, progress=lambda percent: None):
    """Send the file and return the log id of the server."""
    values = variables(path)
    public = settings['access'] == 'public'
    fields = {
        'type': 'flightreport' if public else 'personal',
        'public': 'true' if public else 'false',
        'description': fill(settings['description'], values),
        'feedback': fill(settings['feedback'], values),
        'email': settings['email'],
        'source': 'webui',
        'redirect': 'false',
        'windSpeed': '-1',
        'rating': 'notset',
        'videoUrl': '',
        'vehicleName': '',
    }
    boundary = uuid.uuid4().hex
    head = ''.join('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (boundary, k, v)
                   for k, v in fields.items())
    head += ('--%s\r\nContent-Disposition: form-data; name="filearg"; filename="%s"\r\n'
             'Content-Type: application/octet-stream\r\n\r\n'
             % (boundary, values['{filename}'].replace('"', '_')))
    head = head.encode('utf-8')
    tail = ('\r\n--%s--\r\n' % boundary).encode()
    size = os.path.getsize(path)
    length = len(head) + size + len(tail)

    with open(path, 'rb') as f:
        connection, prefix = connect(settings)
        try:
            # expected_size raises the server's limit for large logs.
            connection.putrequest('POST', '%s/upload?expected_size=%d' % (prefix, length))
            connection.putheader('Content-Type', 'multipart/form-data; boundary=' + boundary)
            connection.putheader('Content-Length', str(length))
            connection.endheaders(head)
            sent = 0
            while sent < size:
                if abort():
                    raise Aborted()
                chunk = f.read(min(CHUNK, size - sent))
                if not chunk:
                    raise UploadError('the file became shorter while it was sent')
                connection.send(chunk)
                sent += len(chunk)
                progress(100 * sent // size)
            connection.send(tail)
            response = connection.getresponse()
            body = response.read(65536)
        finally:
            connection.close()

    if 300 <= response.status < 400:
        raise UploadError('the server redirects to %s; use that address' % response.getheader('Location'))
    if response.status != 200:
        raise UploadError('the server answered %d %s' % (response.status, response.reason))
    try:
        log_id = parse_qs(urlsplit(json.loads(body)['url']).query)['log'][0]
    except (ValueError, KeyError, TypeError, IndexError):
        raise UploadError('the answer of the server has no log id')
    if not re.fullmatch(r'[A-Za-z0-9-]{8,64}', log_id):
        raise UploadError('the answer of the server has no valid log id')
    return log_id


def verify(settings, log_id, size):
    """Raise UploadError unless the server has the log with this size."""
    connection, prefix = connect(settings)
    try:
        connection.request('GET', '%s/download?log=%s' % (prefix, log_id))
        response = connection.getresponse()
        if response.status != 200:
            raise UploadError('check failed: download answered %d' % response.status)
        stored = response.getheader('Content-Length')
        if stored is None:
            stored = 0
            while chunk := response.read(CHUNK):
                stored += len(chunk)
        if int(stored) != size:
            raise UploadError('check failed: the server has %s of %d bytes' % (stored, size))
    finally:
        connection.close()
