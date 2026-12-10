"""pass.boondit.com: stdlib http server around render.py.

POST /api/render?name=<name>            body = image bytes (upload)
POST /api/render?name=<name>&url=<url>  empty body, server fetches url
Returns image/gif.
"""
import http.client
import ipaddress
import json
import os
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from PIL import Image

import render

Image.MAX_IMAGE_PIXELS = 40_000_000
MAX_BYTES = 8 * 1024 * 1024
FETCH_DEADLINE = 10.0
MAX_NAME = 40
PUBLIC = Path(__file__).parent / 'public'
SLOTS = threading.BoundedSemaphore(2)  # ponytail: 2 renders at once, a queue if traffic ever shows up
TYPES = {'.html': 'text/html; charset=utf-8', '.svg': 'image/svg+xml', '.gif': 'image/gif',
         '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png'}


class Bad(Exception):
    pass


def public_ip(host, port):
    """Resolve once, refuse anything not globally routable, return the pinned IP."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise Bad('could not resolve that host')
    ips = {i[4][0] for i in infos}
    for ip in ips:
        a = ipaddress.ip_address(ip)
        if getattr(a, 'ipv4_mapped', None):
            a = a.ipv4_mapped
        if not a.is_global or a.is_multicast:
            raise Bad('that address is private, refusing to fetch it')
    return sorted(ips)[0]


class Pinned(http.client.HTTPSConnection):
    def __init__(self, host, ip, port, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self.ip = ip

    def connect(self):
        sock = socket.create_connection((self.ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class PinnedPlain(http.client.HTTPConnection):
    def __init__(self, host, ip, port, timeout):
        super().__init__(host, port, timeout=timeout)
        self.ip = ip

    def connect(self):
        self.sock = socket.create_connection((self.ip, self.port), self.timeout)


def fetch(url):
    deadline = time.monotonic() + FETCH_DEADLINE
    for _ in range(4):
        u = urlsplit(url)
        if u.scheme not in ('http', 'https') or not u.hostname or u.username or u.password:
            raise Bad('use an http or https image url')
        port = u.port or (443 if u.scheme == 'https' else 80)
        ip = public_ip(u.hostname, port)
        left = deadline - time.monotonic()
        if left <= 0:
            raise Bad('fetch timed out')
        conn = (Pinned if u.scheme == 'https' else PinnedPlain)(u.hostname, ip, port, left)
        path = (u.path or '/') + ('?' + u.query if u.query else '')
        try:
            conn.request('GET', path, headers={'User-Agent': 'pass.boondit.com/1', 'Accept': 'image/*'})
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308) and r.getheader('Location'):
                url = urljoin(url, r.getheader('Location'))
                continue
            if r.status != 200:
                raise Bad(f'image url answered {r.status}')
            if int(r.getheader('Content-Length') or 0) > MAX_BYTES:
                raise Bad('image is over 8 MB')
            buf = bytearray()
            while True:
                if time.monotonic() > deadline:
                    raise Bad('fetch timed out')
                conn.sock.settimeout(max(0.1, deadline - time.monotonic()))
                chunk = r.read(65536)
                if not chunk:
                    return bytes(buf)
                buf += chunk
                if len(buf) > MAX_BYTES:
                    raise Bad('image is over 8 MB')
        except (OSError, http.client.HTTPException, ssl.SSLError):
            raise Bad('could not fetch that url')
        finally:
            conn.close()
    raise Bad('too many redirects')


class H(BaseHTTPRequestHandler):
    server_version = 'pass'
    sys_version = ''

    def send(self, code, body, ctype, extra=()):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def err(self, code, msg):
        self.send(code, json.dumps({'error': msg}).encode(), 'application/json')

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/healthz':
            return self.send(200, b'ok', 'text/plain')
        name = 'index.html' if path == '/' else path.lstrip('/')
        f = (PUBLIC / name).resolve()
        if PUBLIC.resolve() not in f.parents or not f.is_file():
            return self.err(404, 'not found')
        self.send(200, f.read_bytes(), TYPES.get(f.suffix, 'application/octet-stream'),
                  [('Cache-Control', 'public, max-age=300')])

    do_HEAD = do_GET

    def do_POST(self):
        u = urlsplit(self.path)
        if u.path != '/api/render':
            return self.err(404, 'not found')
        q = parse_qs(u.query)
        name = ' '.join((q.get('name', [''])[0]).split())[:MAX_NAME]
        if not name:
            return self.err(400, 'give it a name')
        try:
            n = int(self.headers.get('Content-Length') or 0)
            if n > MAX_BYTES:
                return self.err(413, 'image is over 8 MB')
            body = self.rfile.read(n) if n else b''
            if q.get('url', [''])[0]:
                body = fetch(q['url'][0].strip())
            if not body:
                return self.err(400, 'give it an image url or upload')
            if not SLOTS.acquire(timeout=30):
                return self.err(503, 'busy, try again in a moment')
            try:
                gif = render.render(name, body)
            finally:
                SLOTS.release()
        except Bad as e:
            return self.err(400, str(e))
        except (Image.UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
            return self.err(400, 'could not read that image (png, jpg, gif or webp)')
        self.send(200, gif, 'image/gif', [('Cache-Control', 'no-store')])

    def log_message(self, fmt, *args):
        print('%s %s' % (self.command, self.path.split('?')[0]), args[1] if len(args) > 1 else '', flush=True)


if __name__ == '__main__':
    ThreadingHTTPServer((os.environ.get('HOST', '0.0.0.0'), 8793), H).serve_forever()
