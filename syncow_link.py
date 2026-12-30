from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import os
from pathlib import Path
import queue
import secrets
import shutil
import socket
import ssl
import threading
import time
import sys
from urllib.parse import quote, unquote_plus, urlsplit, parse_qs

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

PORT = 47832
MAX_FILE = 100 * 1024 * 1024
MAX_TEXT = 256 * 1024
if sys.platform == "win32":
    HOME = Path(os.environ["LOCALAPPDATA"]) / "Syncow"
else:
    HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "syncow"
DOWNLOADS = Path.home() / "Downloads" / "Syncow"
HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
if sys.platform != "win32":
    HOME.chmod(0o700)
events = queue.Queue()
pending = deque()
condition = threading.Condition()
last_seen = 0
def identity():
    token_file = HOME / "pairing.txt"
    cert_file, key_file = HOME / "certificate.pem", HOME / "key.pem"
    if not (cert_file.exists() and key_file.exists()):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Syncow")])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(days=1))
                .not_valid_after(now + timedelta(days=3650)).sign(key, hashes.SHA256()))
        cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                             serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert = x509.load_pem_x509_certificate(cert_file.read_bytes())
    if not token_file.exists():
        token_file.write_text(secrets.token_urlsafe(24), encoding="ascii")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert_file, key_file)
    return context, cert.fingerprint(hashes.SHA256()).hex(), token_file.read_text(encoding="ascii")


def safe_name(name):
    name = "".join(c if c not in '<>:"/\\|?*' and ord(c) >= 32 else "_" for c in name)
    name = name[:140].strip(" .")
    reserved = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}
    return "_" + name if name.split(".")[0].upper() in reserved else name or "file"


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def get_request(self):
        conn, addr = super().get_request()
        conn.settimeout(8)
        return conn, addr

    def handle_error(self, request, address):
        import sys
        if not isinstance(sys.exc_info()[1], (OSError, EOFError)):
            super().handle_error(request, address)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        self.request = self.server.tls.wrap_socket(self.request, server_side=True)
        super().setup()

    def finish(self):
        try:
            super().finish()
        finally:
            self.request.close()

    def log_message(self, *_):
        pass

    def authenticated(self):
        if hmac.compare_digest(self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()):
            return True
        self.send_error(403)
        return False

    def reply(self, status, size=0, headers=None):
        self.send_response(status)
        self.send_header("Content-Length", str(size))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()

    def do_GET(self):
        global last_seen
        if not self.authenticated():
            return
        target = urlsplit(self.path)
        if target.path != "/next":
            self.reply(404)
            return
        ack = parse_qs(target.query).get("ack", [""])[0]
        with condition:
            last_seen = time.monotonic()
            if pending and pending[0][0] == ack:
                sent = pending.popleft()
                if sent[1] == "file":
                    sent[3].unlink(missing_ok=True)
                events.put(("sent", "Телефон получил " + ("текст" if sent[1] == "text" else sent[2])))
            if "hello" not in parse_qs(target.query):
                condition.wait_for(lambda: bool(pending), timeout=12)
            if not pending:
                self.reply(204)
                return
            item_id, kind, name, data = pending[0]
        headers = {"X-Id": item_id, "X-Kind": kind, "X-Name": quote(name)}
        try:
            if kind == "text":
                self.reply(200, len(data), headers)
                self.wfile.write(data)
            else:
                with data.open("rb") as stream:
                    self.reply(200, os.fstat(stream.fileno()).st_size, headers)
                    shutil.copyfileobj(stream, self.wfile, 128 * 1024)
        except OSError:
            pass

    def do_POST(self):
        if not self.authenticated():
            return
        kinds = {"/text": MAX_TEXT, "/file": MAX_FILE}
        if self.path not in kinds:
            self.reply(404)
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.reply(411)
            return
        if not 0 <= size <= kinds[self.path]:
            self.reply(413)
            return
        if self.path == "/text":
            body = self.rfile.read(size)
            if len(body) != size:
                self.reply(400)
                return
            try:
                value = body.decode("utf-8")
            except UnicodeDecodeError:
                self.reply(400)
                return
            events.put(("text", value))
        else:
            name = safe_name(unquote_plus(self.headers.get("X-Name", "file")))
            DOWNLOADS.mkdir(parents=True, exist_ok=True)
            base = Path(name)
            destination = DOWNLOADS / name
            index = 1
            while True:
                try:
                    stream = destination.open("xb")
                    break
                except FileExistsError:
                    destination = DOWNLOADS / f"{base.stem} ({index}){base.suffix}"
                    index += 1
            try:
                with stream:
                    left = size
                    while left:
                        chunk = self.rfile.read(min(left, 128 * 1024))
                        if not chunk:
                            raise EOFError()
                        stream.write(chunk)
                        left -= len(chunk)
            except (OSError, EOFError):
                destination.unlink(missing_ok=True)
                self.reply(400)
                return
            events.put(("file", destination.name))
        self.reply(204)


def enqueue(kind, name, data):
    with condition:
        if len(pending) >= 32:
            raise ValueError("Очередь заполнена. Подключите телефон.")
        pending.append((secrets.token_hex(12), kind, name, data))
        condition.notify_all()


def local_addresses():
    try:
        values = set(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        values = set()
    if sys.platform.startswith("linux"):
        import psutil
        for addresses in psutil.net_if_addrs().values():
            values.update(a.address for a in addresses if a.family == socket.AF_INET)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("1.1.1.1", 443))
            preferred = probe.getsockname()[0]
            values.add(preferred)
        except OSError:
            preferred = ""
    values = {ip for ip in values if not ip.startswith(("169.254.", "127."))}
    return sorted(values, key=lambda ip: (not ip.startswith("192.168."), ip != preferred, ip)) or ["127.0.0.1"]



def start():
    global token
    tls, fingerprint, token = identity()
    server = Server(("", PORT), Handler)
    server.tls = tls
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, fingerprint, token


def queue_file(path, spool):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_FILE:
        raise ValueError("Нужен файл до 100 МБ")
    snapshot = Path(spool) / secrets.token_hex(16)
    try:
        with path.open("rb") as source, snapshot.open("xb") as target:
            remaining = MAX_FILE
            while chunk := source.read(128 * 1024):
                remaining -= len(chunk)
                if remaining < 0:
                    raise ValueError("Нужен файл до 100 МБ")
                target.write(chunk)
        enqueue("file", path.name, snapshot)
    except (OSError, ValueError):
        snapshot.unlink(missing_ok=True)
        raise
