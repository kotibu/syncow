import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
import qrcode
from PIL import ImageTk, Image, ImageDraw
import pystray

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import syncow_link as link
from syncow_link import DOWNLOADS, HOME, MAX_TEXT, PORT, enqueue, events, local_addresses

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


class GuiThreadInfo(C.Structure):
    _fields_ = [
        ("cbSize", W.DWORD), ("flags", W.DWORD), ("hwndActive", W.HWND),
        ("hwndFocus", W.HWND), ("hwndCapture", W.HWND), ("hwndMenuOwner", W.HWND),
        ("hwndMoveSize", W.HWND), ("hwndCaret", W.HWND), ("rcCaret", W.RECT),
    ]


def run():
    root = tk.Tk()
    root.title("Syncow")
    root.geometry("430x545")
    root.resizable(False, False)
    root.configure(bg="#111521")
    try:
        server, fingerprint, token = link.start()
    except Exception as error:
        messagebox.showerror("Syncow", str(error))
        root.destroy()
        return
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
            try:
                link.queue_file(path, spool.name)
                update_status("В очереди · " + Path(path).name[:40])
            except (OSError, ValueError) as error:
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
        connectivity.configure(text="Телефон на связи" if time.monotonic() - link.last_seen < 19 else "Ожидает подключения")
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
