"""Windows client. Only the versioned cloud API is required."""

import ctypes
import hashlib
import http.client
import json
import os
import re
import socket
import sys
import tempfile
from ctypes import wintypes
from pathlib import Path
from urllib.parse import urlencode, urlsplit


MAX_CLIP = 24 * 1024**2
CHUNK_SIZE = 64 * 1024


class CloudError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def chunks(source, remaining):
    while remaining:
        block = source.read(min(CHUNK_SIZE, remaining))
        if not block:
            raise CloudError("Dosya aktarım sırasında değişti. Yeniden seçip gönder.")
        remaining -= len(block)
        yield block


def cloud_origin(value):
    try:
        part = urlsplit(value.strip().rstrip("/"))
        port = part.port
    except ValueError:
        raise CloudError("Cloud adresini kontrol et.") from None
    loopback = part.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        not part.hostname or part.username or part.password or part.path or part.query or part.fragment
        or (part.scheme != "https" and not (part.scheme == "http" and loopback))
        or any(char.isspace() for char in part.netloc) or port == 0
    ):
        raise CloudError("Cloud panelinin HTTPS adresini gir.")
    return f"{part.scheme}://{part.netloc.lower()}"


class Client:
    def __init__(self, origin, token=None):
        self.origin = cloud_origin(origin)
        self.token = token

    def request(self, method, path, body=None, headers=None):
        parsed = urlsplit(self.origin)
        connector = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        connection = connector(parsed.hostname, parsed.port, timeout=35)
        request_headers = dict(headers or {})
        if self.token:
            request_headers["Authorization"] = "Bearer " + self.token
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            raw = response.read(16385)
            payload = json.loads(raw) if len(raw) <= 16384 else {}
            if response.status < 200 or response.status >= 300:
                detail = payload.get("detail") if isinstance(payload, dict) else None
                message = detail if isinstance(detail, str) else "Cloud bu isteği tamamlayamadı."
                raise CloudError(message, response.status)
            if not isinstance(payload, dict):
                raise ValueError("Invalid cloud response")
            return payload
        except (OSError, http.client.HTTPException) as error:
            raise CloudError("Cloud’a ulaşılamadı. Adresi ve internet bağlantını kontrol et.") from error
        except ValueError as error:
            raise CloudError("Cloud yanıtı okunamadı. Panel adresini kontrol et.") from error
        finally:
            connection.close()

    def pair(self, code, name):
        code = re.sub(r"[\s-]", "", code).upper()
        if not re.fullmatch(r"[A-HJ-NP-Z2-9]{12}", code):
            raise CloudError("Cloud panelindeki 12 karakterlik eşleme kodunu gir.")
        body = json.dumps({"code": code, "name": name}).encode()
        return self.request("POST", "/api/v1/pair", body, {"Content-Type": "application/json"})

    def upload(self, file, title):
        file = Path(file)
        if not self.token:
            raise CloudError("Önce cihazını Cloud hesabına bağla.")
        if file.suffix.lower() != ".mp4":
            raise CloudError("Bilgisayarından geçerli bir MP4 seç.")
        if not 1 <= len(title) <= 120 or not title.isprintable():
            raise CloudError("Klip adı 1–120 karakter arasında olmalı.")
        try:
            with file.open("rb") as clip:
                size = os.fstat(clip.fileno()).st_size
                if size > MAX_CLIP:
                    raise CloudError("Klip en fazla 24 MiB olabilir.")
                if size < 16 or clip.read(8)[4:8] != b"ftyp":
                    raise CloudError("Bilgisayarından geçerli bir MP4 seç.")
                clip.seek(0)
                checksum = hashlib.sha256()
                for block in chunks(clip, size):
                    checksum.update(block)
                fingerprint = checksum.hexdigest()
                clip.seek(0)
                path = "/api/v1/clips/" + fingerprint + "?" + urlencode({"title": title})
                saved = self.request("PUT", path, chunks(clip, size), {
                    "Content-Type": "video/mp4", "Content-Length": str(size),
                })
        except OSError as error:
            raise CloudError("Dosya okunamadı. Bilgisayarından yeniden seç.") from error
        if saved.get("id") != fingerprint:
            raise CloudError("Cloud dosya kaydını doğrulamadı.")
        return self.origin + "/#clip-" + fingerprint


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def protect(data, encrypt):
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    method = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    method.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p,
                       ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    method.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source, output = Blob(len(data), buffer), Blob()
    if not method(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        kernel.LocalFree(output.data)


def connection_path():
    data = Path(os.environ.get("CUETOCUT_CLIENT_DATA") or Path(os.environ["LOCALAPPDATA"]) / "CueToCut")
    return data / "connection.dpapi"


def save_connection(origin, token, name):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise CloudError("Cloud cihaz bağlantısını doğrulamadı.")
    path = connection_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    protected = protect(json.dumps({"origin": origin, "token": token, "name": name}).encode(), True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(protected)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def load_connection():
    try:
        encrypted = connection_path().read_bytes()
        return json.loads(protect(encrypted, False))
    except FileNotFoundError:
        return None


def run():
    import threading
    import tkinter as tk
    import webbrowser
    from queue import Empty, Queue
    from tkinter import filedialog, ttk

    window = tk.Tk()
    window.title("CueToCut")
    window.geometry("700x560")
    window.minsize(560, 540)

    background = "#111118"
    surface = "#1b1b25"
    field = "#14141f"
    border = "#353547"
    text = "#f6f4fe"
    muted = "#b8b5ca"
    accent = "#b9a8ff"
    success = "#9ce1c2"
    error_color = "#ffb4ba"
    window.configure(background=background)
    window.option_add("*Font", ("Segoe UI", 10))

    style = ttk.Style(window)
    style.theme_use("clam")
    style.configure("Action.TButton", padding=(17, 9), font=("Segoe UI", 10, "bold"), anchor="center")
    for role, fill, foreground, outline, hover in (
        ("Primary", accent, "#20163f", accent, "#cebeff"),
        ("Secondary", "#222230", text, border, "#303044"),
    ):
        key = role + ".Action.TButton"
        style.configure(key, background=fill, foreground=foreground, bordercolor=outline,
                        darkcolor=fill, lightcolor=fill, focuscolor=foreground, focusthickness=1)
        style.map(key, background=[("disabled", "#232331"), ("active", hover)],
                  foreground=[("disabled", "#b0adbf")], bordercolor=[("focus", accent)])
    style.configure("Studio.TEntry", padding=(11, 9), foreground=text, fieldbackground=field,
                    bordercolor=border, darkcolor=field, lightcolor=field, insertcolor=text)
    style.map("Studio.TEntry", bordercolor=[("focus", accent)], foreground=[("disabled", muted)])

    def label(parent, caption="", *, color=text, bg=surface, size=10, weight="normal", **options):
        return tk.Label(parent, text=caption, fg=color, bg=bg, font=("Segoe UI", size, weight),
                        anchor="w", justify="left", **options)

    def button(parent, caption, action, *, primary=False):
        scheme = "Primary" if primary else "Secondary"
        return ttk.Button(parent, text=caption, command=action, style=scheme + ".Action.TButton")

    def enabled(widget, active):
        widget.state(["!disabled" if active else "disabled"])

    header = tk.Frame(window, bg=background, padx=28, pady=17)
    header.pack(fill="x")
    mark = tk.Canvas(header, width=30, height=30, bg=background, highlightthickness=0)
    mark.create_polygon(2, 2, 28, 2, 28, 28, 2, 28, fill=accent)
    mark.create_polygon(12, 8, 23, 15, 12, 22, fill="#20163f")
    mark.pack(side="left", padx=(0, 10))
    label(header, "CueToCut", bg=background, size=15, weight="bold").pack(side="left")
    badge = label(header, bg=background, color=muted, size=10, weight="bold")
    badge.pack(side="right")
    tk.Frame(window, bg=border, height=1).pack(fill="x")

    main = tk.Frame(window, bg=background, padx=28, pady=19)
    main.pack(fill="both", expand=True)
    heading = label(main, bg=background, size=23, weight="bold")
    heading.pack(fill="x")
    hint = label(main, bg=background, color=muted, size=11, wraplength=495)
    hint.pack(fill="x", pady=(1, 16))
    card = tk.Frame(main, bg=surface, highlightthickness=1, highlightbackground=border, padx=19, pady=16)
    card.pack(fill="x")
    footer = tk.Frame(main, bg=background)
    footer.pack(fill="x", pady=(10, 0))

    status = tk.StringVar()
    notice = label(footer, bg=background, color=muted, textvariable=status, wraplength=490)
    notice.pack(fill="x")
    origin = tk.StringVar(value=os.environ.get("CUETOCUT_CLOUD_URL", ""))
    code = tk.StringVar()
    title = tk.StringVar()
    connection = None
    source = None
    playback = None
    busy = False

    def message(value="", color=muted):
        notice.configure(fg=color)
        status.set(value)

    def entry(parent, caption, value):
        label(parent, caption, weight="bold").pack(fill="x", pady=(7, 4))
        widget = ttk.Entry(parent, textvariable=value, style="Studio.TEntry")
        widget.pack(fill="x")
        return widget

    setup = tk.Frame(card, bg=surface)
    origin_entry = entry(setup, "Cloud adresi", origin)
    label(setup, "Hesabını tarayıcıda açıp Cihaz bağla ile kod al.", color=muted).pack(fill="x", pady=(10, 2))
    code_entry = entry(setup, "Eşleme kodu", code)
    setup_actions = tk.Frame(setup, bg=surface)
    setup_actions.pack(fill="x", pady=(15, 0))

    library = tk.Frame(card, bg=surface)
    file_row = tk.Frame(library, bg=field, padx=13, pady=11, highlightthickness=1, highlightbackground=border)
    file_row.pack(fill="x", pady=(1, 9))
    file_text = tk.Frame(file_row, bg=field)
    label(file_text, "MP4 · En fazla 24 MiB", bg=field, color=accent, size=9, weight="bold").pack(fill="x")
    file_name = label(file_text, "Henüz klip seçilmedi", bg=field, weight="bold", wraplength=330)
    file_name.pack(fill="x", pady=(2, 0))
    file_text.pack(side="left", fill="x", expand=True, padx=(0, 10))
    title_field = entry(library, "Klip adı", title)
    clip_actions = tk.Frame(library, bg=surface)
    clip_actions.pack(fill="x", pady=(14, 0))
    library_links = tk.Frame(library, bg=surface)
    library_links.pack(fill="x", pady=(10, 0))

    def update_controls(*_):
        ready = bool(origin.get().strip()) and not busy
        enabled(pair_button, ready and bool(code.get().strip()))
        enabled(panel_button, ready)
        enabled(origin_entry, not busy)
        enabled(code_entry, not busy)
        enabled(browse_button, not busy)
        enabled(title_field, not busy and source is not None and playback is None)
        enabled(send_button, not busy and (playback is not None or (source is not None and bool(title.get().strip()))))
        enabled(change_button, not busy)
        enabled(back_button, not busy)

    def show(target):
        setup.pack_forget()
        library.pack_forget()
        if target == "setup":
            heading.configure(text="Bilgisayarını bağla")
            hint.configure(text="Kliplerini Cloud hesabından izlemek için cihazı bir kez eşle.")
            badge.configure(text="Bağlantı gerekiyor", fg=muted)
            setup.pack(fill="x")
            (code_entry if origin.get() else origin_entry).focus_set()
        else:
            heading.configure(text="Hazır klip gönder")
            hint.configure(text="Bilgisayarından bir MP4 seç. Gönderdiğin klip Cloud panelinde açılır.")
            badge.configure(text="Bu cihaz eşlendi", fg=success)
            library.pack(fill="x")
            browse_button.focus_set()
        if connection and not back_button.winfo_manager():
            back_button.pack(side="right", padx=(0, 8))
        elif not connection:
            back_button.pack_forget()
        update_controls()

    def start(work, complete, pending):
        nonlocal busy
        busy = True
        message(pending, accent)
        update_controls()
        responses = Queue()

        def task():
            try:
                responses.put((work(), None))
            except (CloudError, OSError, ValueError, KeyError) as error:
                responses.put((None, error))

        def check():
            nonlocal busy
            try:
                result, error = responses.get_nowait()
            except Empty:
                window.after(80, check)
                return
            busy = False
            if error:
                message(str(error) if isinstance(error, CloudError) else "İşlem tamamlanamadı. Tekrar dene.", error_color)
            else:
                complete(result)
            update_controls()

        threading.Thread(target=task, daemon=True).start()
        window.after(80, check)

    def panel(value):
        try:
            address = cloud_origin(value)
        except CloudError as error:
            message(str(error), error_color)
            return
        webbrowser.open(address + "/")

    def pair():
        address, entered = origin.get(), code.get()
        name = socket.gethostname()[:64]

        def work():
            client = Client(address)
            result = client.pair(entered, name)
            save_connection(client.origin, result["token"], name)
            return {"origin": client.origin, "token": result["token"], "name": name}

        def complete(result):
            nonlocal connection, playback
            connection, playback = result, None
            send_button.configure(text="Cloud’a gönder")
            origin.set(result["origin"])
            code.set("")
            show("library")
            message("Bilgisayarın Cloud hesabına bağlandı.", success)

        start(work, complete, "Cihaz bağlanıyor…")

    def browse():
        nonlocal source, playback
        path = filedialog.askopenfilename(parent=window, title="Hazır bir MP4 seç", filetypes=[("MP4 video", "*.mp4")])
        if path:
            source, playback = Path(path), None
            filename = source.name
            if len(filename) > 70:
                filename = filename[:48] + "…" + filename[-18:]
            file_name.configure(text=filename, wraplength=max(180, file_row.winfo_width() - 175))
            title.set(source.stem[:120])
            send_button.configure(text="Cloud’a gönder")
            message()
            update_controls()
            send_button.focus_set()

    def upload():
        if playback:
            webbrowser.open(playback)
            return
        if not connection or source is None:
            return
        path, clip_title = source, title.get().strip()
        client = Client(connection["origin"], connection["token"])

        def complete(url):
            nonlocal playback
            playback = url
            send_button.configure(text="Cloud’da izle")
            message("Klip Cloud’a gönderildi.", success)

        start(lambda: client.upload(path, clip_title), complete, "Klip Cloud’a gönderiliyor…")

    def change():
        origin.set(connection["origin"])
        message()
        show("setup")

    panel_button = button(setup_actions, "Cloud panelini aç", lambda: panel(origin.get()))
    panel_button.pack(side="left")
    pair_button = button(setup_actions, "Cihazı bağla", pair, primary=True)
    pair_button.pack(side="right")
    back_button = button(setup_actions, "Vazgeç", lambda: show("library"))
    browse_button = button(file_row, "MP4 seç", browse)
    browse_button.pack(side="right")
    send_button = button(clip_actions, "Cloud’a gönder", upload, primary=True)
    send_button.pack(side="right")
    button(library_links, "Cloud panelini aç", lambda: panel(connection["origin"])).pack(side="left")
    change_button = button(library_links, "Bağlantıyı değiştir", change)
    change_button.pack(side="right")
    for value in (origin, code, title):
        value.trace_add("write", update_controls)
    code_entry.bind("<Return>", lambda _: pair_button.invoke())
    title_field.bind("<Return>", lambda _: send_button.invoke())

    try:
        connection = load_connection()
        if connection:
            origin.set(cloud_origin(connection["origin"]))
            if not isinstance(connection.get("token"), str):
                raise ValueError("Invalid stored connection")
    except (CloudError, OSError, ValueError, TypeError, KeyError):
        connection = None
        message("Önceki bağlantı okunamadı. Cloud panelinden yeni eşleme kodu al.", error_color)
    show("library" if connection else "setup")
    window.mainloop()


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        import tkinter as tk

        window = tk.Tk()
        window.withdraw()
        window.update_idletasks()
        window.destroy()
        sample = b"cuetocut-windows-smoke-test"
        if protect(protect(sample, True), False) != sample:
            raise SystemExit(1)
    else:
        run()
