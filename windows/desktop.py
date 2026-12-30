import ctypes as C
from ctypes import wintypes as W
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
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox
from urllib.parse import quote, unquote, urlsplit, parse_qs

import qrcode
from PIL import ImageTk, Image, ImageDraw
import pystray
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

PORT = 47832
MAX_FILE = 100 * 1024 * 1024
MAX_TEXT = 256 * 1024
HOME = Path(os.environ["LOCALAPPDATA"]) / "Syncow"
DOWNLOADS = Path.home() / "Downloads" / "Syncow"
HOME.mkdir(exist_ok=True)
events = queue.Queue()
pending = deque()
condition = threading.Condition()
last_seen = 0
u32 = C.windll.user32
shell = C.windll.shell32
kernel = C.windll.kernel32
u32.GetForegroundWindow.restype = W.HWND
u32.GetClipboardData.argtypes = [W.UINT]
u32.GetClipboardData.restype = W.HANDLE
kernel.GlobalLock.argtypes = [W.HGLOBAL]
kernel.GlobalLock.restype = C.c_void_p
kernel.GlobalUnlock.argtypes = [W.HGLOBAL]
shell.DragQueryFileW.argtypes = [W.HANDLE, W.UINT, W.LPWSTR, W.UINT]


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


class GuiThreadInfo(C.Structure):
    _fields_ = [
        ("cbSize", W.DWORD), ("flags", W.DWORD), ("hwndActive", W.HWND),
        ("hwndFocus", W.HWND), ("hwndCapture", W.HWND), ("hwndMenuOwner", W.HWND),
        ("hwndMoveSize", W.HWND), ("hwndCaret", W.HWND), ("rcCaret", W.RECT),
    ]


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        self.request = self.server.tls.wrap_socket(self.request, server_side=True)
        super().setup()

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
            name = safe_name(unquote(self.headers.get("X-Name", "file")))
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
    values = set(socket.gethostbyname_ex(socket.gethostname())[2])
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("1.1.1.1", 443))
            preferred = probe.getsockname()[0]
            values.add(preferred)
        except OSError:
            preferred = ""
    values = {ip for ip in values if not ip.startswith(("169.254.", "127."))}
    return sorted(values, key=lambda ip: (not ip.startswith("192.168."), ip != preferred, ip)) or ["127.0.0.1"]


def run():
    global token
    root = tk.Tk()
    root.title("Syncow")
    root.geometry("430x545")
    root.resizable(False, False)
    root.configure(bg="#111521")
    try:
        tls, fingerprint, token = identity()
        server = Server(("", PORT), Handler)
        server.tls = tls
    except Exception as error:
        messagebox.showerror("Syncow", str(error))
        root.destroy()
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()
    spool = tempfile.TemporaryDirectory(prefix="send-", dir=HOME)

    def label(value, size=11, color="#aebad1"):
        return tk.Label(root, text=value, bg="#111521", fg=color, font=("Segoe UI", size))

    label("Syncow", 30, "#f5f7ff").pack(pady=(13, 0))
    connectivity = label("")
    connectivity.pack()
    address = tk.StringVar(value=local_addresses()[0])
    pairing = tk.Label(root, bd=0, bg="#111521")
    pairing.pack(pady=(14, 8))
    def code():
        return f"syncow1|{address.get()}|{PORT}|{fingerprint}|{token}"
    def draw_code(*_):
        qr = qrcode.QRCode(box_size=4, border=4)
        qr.add_data(code())
        img = qr.make_image().convert("RGB")
        pairing.image = ImageTk.PhotoImage(img)
        pairing.configure(image=pairing.image)
    address.trace_add("write", draw_code)
    draw_code()
    tk.OptionMenu(root, address, *local_addresses()).pack()
    label("Откройте Syncow на Android и наведите камеру").pack(pady=(8, 8))

    actions = tk.Frame(root, bg="#111521")
    actions.pack()
    status = label("Ctrl + Alt + C   ·   отправить выделенное")
    def update_status(value):
        status.configure(text=value)
    def copy_pairing():
        root.clipboard_clear()
        root.clipboard_append(code())
        update_status("Строка подключения скопирована")
    def send_files(paths):
        for path in paths:
            snapshot = None
            try:
                path = Path(path)
                if not path.is_file() or path.stat().st_size > MAX_FILE:
                    raise ValueError("Нужен файл до 100 МБ")
                snapshot = Path(spool.name) / secrets.token_hex(16)
                with path.open("rb") as source, snapshot.open("xb") as target:
                    remaining = MAX_FILE
                    while chunk := source.read(128 * 1024):
                        remaining -= len(chunk)
                        if remaining < 0:
                            raise ValueError("Нужен файл до 100 МБ")
                        target.write(chunk)
                enqueue("file", path.name, snapshot)
                update_status("В очереди · " + path.name[:40])
            except (OSError, ValueError) as error:
                if snapshot is not None:
                    snapshot.unlink(missing_ok=True)
                update_status(str(error))
    def send_clipboard(retries=12):
        try:
            files = []
            value = None
            if u32.OpenClipboard(None):
                try:
                    handle = u32.GetClipboardData(15)
                    if handle:
                        for index in range(shell.DragQueryFileW(handle, 0xffffffff, None, 0)):
                            name = C.create_unicode_buffer(shell.DragQueryFileW(handle, index, None, 0) + 1)
                            shell.DragQueryFileW(handle, index, name, len(name))
                            files.append(name.value)
                    if not files:
                        handle = u32.GetClipboardData(13)
                        if handle:
                            pointer = kernel.GlobalLock(handle)
                            if pointer:
                                try:
                                    value = C.wstring_at(pointer).encode("utf-8")
                                finally:
                                    kernel.GlobalUnlock(handle)
                finally:
                    u32.CloseClipboard()
            if files:
                send_files(files)
                return
            if value is None:
                if retries:
                    root.after(35, send_clipboard, retries - 1)
                else:
                    update_status("В буфере нет текста или файлов")
                return
            if not value or len(value) > MAX_TEXT:
                raise ValueError("Выделите текст до 256 КБ")
            enqueue("text", "", value)
            update_status("Текст в очереди")
        except tk.TclError:
            update_status("В буфере нет текста или файлов")
        except ValueError as error:
            update_status(str(error))
    tk.Button(actions, text="Отправить файл", command=lambda: send_files(filedialog.askopenfilenames())).pack(side="left", padx=4)
    tk.Button(actions, text="Скопировать подключение", command=copy_pairing).pack(side="left", padx=4)
    label("Ctrl + Alt + V   ·   отправить текущий буфер").pack(pady=(12, 0))
    status.pack(pady=5)
    def capture(deadline, window):
        if any(u32.GetAsyncKeyState(key) & 0x8000 for key in (0x11, 0x12, 0x43)):
            if time.monotonic() < deadline:
                root.after(15, capture, deadline, window)
            return
        if u32.GetForegroundWindow() != window:
            update_status("Окно изменилось. Нажмите хоткей ещё раз.")
            return
        sequence = u32.GetClipboardSequenceNumber()
        for key, flag in ((0x11, 0), (0x43, 0), (0x43, 2), (0x11, 2)):
            u32.keybd_event(key, 0, flag, 0)
        def wait_for_copy(count=0):
            if u32.GetClipboardSequenceNumber() != sequence:
                send_clipboard()
            elif count < 35:
                if count == 16 and u32.GetForegroundWindow() == window:
                    focus = GuiThreadInfo(C.sizeof(GuiThreadInfo))
                    if u32.GetGUIThreadInfo(0, C.byref(focus)) and focus.hwndFocus:
                        u32.PostMessageW(W.HWND(focus.hwndFocus), 0x0301, 0, 0)
                root.after(20, wait_for_copy, count + 1)
            else:
                update_status("Не удалось скопировать выделенное")
        root.after(25, wait_for_copy)

    def poll():
        connectivity.configure(text="Телефон на связи" if time.monotonic() - last_seen < 19 else "Ожидает подключения")
        try:
            while True:
                kind, value = events.get_nowait()
                if kind == "capture":
                    capture(time.monotonic() + 2, value)
                elif kind == "clipboard":
                    send_clipboard()
                elif kind == "text":
                    root.clipboard_clear()
                    root.clipboard_append(value)
                    update_status("Текст с телефона в буфере Windows")
                elif kind == "file":
                    update_status("Получен файл · " + value[:40])
                elif kind == "open":
                    root.deiconify()
                    root.lift()
                elif kind == "exit":
                    tray.stop()
                    root.destroy()
                    return
                else:
                    update_status(value[:58])
        except queue.Empty:
            pass
        root.after(55, poll)

    def hotkeys():
        for key_id, letter in ((1, "C"), (2, "V")):
            if not u32.RegisterHotKey(None, key_id, 0x4003, ord(letter)):
                events.put(("status", "Занят хоткей Ctrl + Alt + " + letter))
        msg = W.MSG()
        while u32.GetMessageW(C.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x312:
                events.put(("capture", u32.GetForegroundWindow()) if msg.wParam == 1 else ("clipboard", None))

    icon = Image.new("RGB", (64, 64), "#111521")
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((8, 8, 55, 55), radius=13, fill="#7fe0bf")
    draw.line((21, 33, 30, 42, 44, 23), fill="#111521", width=5)
    tray = pystray.Icon("Syncow", icon, "Syncow", pystray.Menu(
        pystray.MenuItem("Открыть", lambda: events.put(("open", None)), default=True),
        pystray.MenuItem("Полученные файлы", lambda: (DOWNLOADS.mkdir(parents=True, exist_ok=True), os.startfile(DOWNLOADS))),
        pystray.MenuItem("Выход", lambda: events.put(("exit", None)))))
    tray.run_detached()
    root.protocol("WM_DELETE_WINDOW", root.withdraw)
    threading.Thread(target=hotkeys, daemon=True).start()
    poll()
    root.mainloop()


if __name__ == "__main__":
    run()
