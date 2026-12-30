"""Syncow client for X11 and XWayland."""
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from urllib.parse import urlsplit, unquote

import qrcode

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import syncow_link as link


def shortcuts():
    from Xlib import X, XK, display, error
    try:
        display_conn = display.Display()
        window = display_conn.screen().root
        keys = {}
        for letter, action in (("c", "selection"), ("v", "clipboard")):
            key = display_conn.keysym_to_keycode(XK.string_to_keysym(letter))
            keys[key] = action
            for lock in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                failure = error.CatchError(error.BadAccess)
                window.grab_key(key, X.ControlMask | X.Mod1Mask | lock, False,
                                X.GrabModeAsync, X.GrabModeAsync, onerror=failure)
                display_conn.sync()
                if failure.get_error():
                    link.events.put(("status", "Занято сочетание Ctrl+Alt+" + letter.upper()))
                    break
        last = 0
        while True:
            event = display_conn.next_event()
            if event.type == X.KeyPress and event.detail in keys and time.monotonic() - last > .4:
                link.events.put((keys[event.detail], None))
                last = time.monotonic()
    except (OSError, error.DisplayConnectionError, error.ConnectionClosedError):
        link.events.put(("status", "Глобальные клавиши недоступны. Используйте кнопки."))


def file_list(data):
    paths = []
    for line in data.splitlines():
        if line.startswith("#") or not line:
            continue
        uri = urlsplit(line)
        if uri.scheme != "file" or uri.netloc not in ("", "localhost"):
            raise ValueError("Можно отправить только локальные файлы")
        paths.append(Path(unquote(uri.path)))
    return paths


def run():
    root = tk.Tk()
    root.title("Syncow · Linux")
    bg, fg, mint = "#111521", "#eff3ff", "#7fe0bf"
    root.configure(bg=bg, padx=22, pady=14)
    try:
        server, fingerprint, token = link.start()
    except OSError as exc:
        messagebox.showerror("Syncow", str(exc))
        root.destroy()
        return
    spool = tempfile.TemporaryDirectory(prefix="send-", dir=link.HOME)
    tasks = queue.Queue(maxsize=32)

    def upload():
        while True:
            path = tasks.get()
            try:
                link.queue_file(path, spool.name)
                link.events.put(("status", "В очереди · " + path.name[:42]))
            except (OSError, ValueError) as exc:
                link.events.put(("status", str(exc)))
            finally:
                tasks.task_done()

    threading.Thread(target=upload, daemon=True).start()

    def label(text, color=fg, size=11):
        widget = tk.Label(root, text=text, bg=bg, fg=color, font=("DejaVu Sans", size))
        widget.pack(pady=3)
        return widget

    label("Syncow", size=24)
    online = label("Ожидает подключения", mint)
    addresses = link.local_addresses()
    address = tk.StringVar(value=addresses[0])
    qr = label("")
    pairing = tk.StringVar()

    def refresh(*_):
        pairing.set(f"syncow1|{address.get()}|{link.PORT}|{fingerprint}|{token}")
        code = qrcode.QRCode(box_size=4, border=4)
        code.add_data(pairing.get())
        matrix = code.get_matrix()
        image = tk.PhotoImage(width=len(matrix), height=len(matrix))
        image.put(" ".join("{" + " ".join("black" if cell else "white" for cell in row) + "}"
                           for row in matrix))
        qr.image = image.zoom(4, 4)
        qr.configure(image=qr.image)

    address.trace_add("write", refresh)
    refresh()
    tk.OptionMenu(root, address, *addresses).pack()
    label("Отсканируйте код в Syncow на Android")
    actions = tk.Frame(root, bg=bg)
    actions.pack(pady=7)

    def status(text):
        info.configure(text=text[:70])

    def files(paths):
        for path in paths:
            try:
                tasks.put_nowait(Path(path))
                status("Подготовка файла…")
            except queue.Full:
                status("Очередь заполнена")
                break

    def send(selection):
        try:
            if selection == "CLIPBOARD":
                try:
                    uris = root.selection_get(selection=selection, type="text/uri-list")
                except tk.TclError:
                    uris = ""
                if uris:
                    files(file_list(uris))
                    return
            text = root.selection_get(selection=selection, type="UTF8_STRING")
            value = text.encode("utf-8")
            if not 0 < len(value) <= link.MAX_TEXT:
                raise ValueError("Нужен текст до 256 КБ")
            link.enqueue("text", "", value)
            status("Текст в очереди")
        except tk.TclError:
            status("Нет текста. Скопируйте его или выберите файл.")
        except ValueError as exc:
            status(str(exc))

    def copy(value):
        root.clipboard_clear()
        root.clipboard_append(value)

    def folder():
        try:
            link.DOWNLOADS.mkdir(parents=True, exist_ok=True)
            subprocess.Popen(["xdg-open", str(link.DOWNLOADS)])
        except OSError as exc:
            status(str(exc))

    def button(row, col, text, callback):
        tk.Button(actions, text=text, command=callback, bg="#273146", fg=fg,
                  activebackground=mint, relief="flat", padx=12, pady=7).grid(
                      row=row, column=col, padx=3, pady=3, sticky="ew")

    button(0, 0, "Отправить файл", lambda: files(filedialog.askopenfilenames()))
    button(0, 1, "Отправить буфер", lambda: send("CLIPBOARD"))
    button(1, 0, "Полученные файлы", folder)
    button(1, 1, "Скопировать подключение", lambda: copy(pairing.get()))
    wayland = os.getenv("WAYLAND_DISPLAY") or os.getenv("XDG_SESSION_TYPE") == "wayland"
    if not wayland:
        label("Ctrl+Alt+C · выделение     Ctrl+Alt+V · буфер", size=10)
        threading.Thread(target=shortcuts, daemon=True).start()
    info = label("Для фоновой работы сверните окно", mint, 10)
    info.configure(wraplength=390)

    def poll():
        online.configure(text="Телефон на связи" if time.monotonic() - link.last_seen < 19
                         else "Ожидает подключения")
        while True:
            try:
                kind, value = link.events.get_nowait()
            except queue.Empty:
                break
            if kind == "text":
                copy(value)
                status("Текст с телефона в буфере Linux")
            elif kind == "file":
                status("Получен файл · " + value)
            elif kind in ("selection", "clipboard"):
                send("PRIMARY" if kind == "selection" else "CLIPBOARD")
            else:
                status(value)
        root.after(80, poll)

    poll()
    root.mainloop()
    server.shutdown()
    server.server_close()
    spool.cleanup()


if __name__ == "__main__":
    run()
