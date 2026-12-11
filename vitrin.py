"""Native Tk presentation for CueToCut Windows. No web view or remote assets."""
from functools import cache
import os
from pathlib import Path
import struct
import sys
import tkinter as tk
import zlib

ART = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "style-previews"
NIGHT = "#090e14"
MINT = "#abf7e1"


@cache
def display_face():
    if os.name == "nt":
        import ctypes
        font = str(ART / "BarlowCondensed-Bold.ttf")
        if ctypes.windll.gdi32.AddFontResourceExW(font, 0x10, None):  # FR_PRIVATE
            return "Barlow Condensed"
    return "Segoe UI"


def _skin(window, width, height, rows):
    # Tk 8.6 accepts fractional opacity through PNG, but not through PhotoImage.put.
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    data = zlib.compress(b"".join(b"\0" + row for row in rows), 1)
    return tk.PhotoImage(master=window, data=b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                         + chunk(b"IDAT", data) + chunk(b"IEND", b""))


def button_chrome(window, style, role, normal, hovered, disabled, focus):
    """Nine-slice button backgrounds keep native ttk focus, text and key handling."""
    def shape(fill, stroke):
        edge, base = bytes.fromhex(stroke[1:]), bytes.fromhex(fill[1:])

        def pixel(x, y):
            # Ttk tiles the center. A single-pixel tile is expensive on Windows.
            dx = max(0, 15 - x, x - 78)
            dy = max(0, 15 - y, y - 30)
            distance = (dx**2 + dy**2)**0.5
            return (base if distance < 14 else edge) + bytes([round(255 * min(1, max(0, 15.5 - distance)))])

        return _skin(window, 94, 46, (b"".join(pixel(x, y) for x in range(94)) for y in range(46)))

    key = role + ".Action.TButton"
    images = [shape(*colors) for colors in (normal, hovered, disabled, focus)]
    window.vitrin_buttons.extend(images)
    style.element_create(role + ".face", "image", images[0], ("disabled", images[2]),
                         ("focus", images[3]), ("active", images[1]), border=15, padding=0, width=32, height=32, sticky="nsew")
    style.layout(key, [(role + ".face", {"sticky": "nsew", "children": [
        ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})
    ]})])


class Stage(tk.Canvas):
    """Only the chosen cover is loaded at full size. Titles stay native at any DPI."""

    def __init__(self, parent, motion):
        super().__init__(parent, width=1, height=280, bg=NIGHT, highlightthickness=0, bd=0)
        self.motion = motion
        self.key = None
        self.mode = None
        self.tick = None
        self.title = ""
        self.art = None
        self.shade = None
        self.bind("<Configure>", self.draw)
        self.bind("<Unmap>", self.stop)

    def stop(self, _event=None):
        if self.tick:
            self.after_cancel(self.tick)
            self.tick = None

    def select(self, mode, key, title):
        if (mode, key, title) == (self.mode, self.key, self.title):
            return
        animate = self.motion and self.winfo_ismapped() and mode == self.mode == "library"
        self.stop()
        self.mode, self.title = mode, title
        if (mode, key) != self.key:
            self.key = (mode, key)
            try:
                self.art = tk.PhotoImage(master=self, file=ART / "stage" / (key + ".png"))
                if mode == "studio":
                    self.art = self.art.subsample(2)
            except tk.TclError:
                self.art = None
        self.draw()
        if animate:
            def slide(step):
                self.tick = None
                self.coords("picture", self.x + round(32 * (1 - step / 10)**3), self.y)
                if step < 10:
                    self.tick = self.after(16, slide, step + 1)
            if self.art:
                slide(0)

    def draw(self, _event=None):
        if not self.mode:
            return
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2 or h < 2:
            return
        self.delete("all")
        small = w < 780
        studio = self.mode == "studio"
        setup = self.mode == "setup"
        if self.art:
            self.x = (w - self.art.width()) // 2 if studio or setup else max(w - self.art.width(), -100)
            self.y = (h - self.art.height()) // 2 if setup else -12
            self.create_image(self.x, self.y, anchor="nw", image=self.art, tags="picture")
            if studio:
                return
            # An opaque text margin fading to clear over the right half of the stage.
            margin = 0 if setup else max(self.x, min(358, int(w * .35)))
            if margin:
                self.create_rectangle(0, 0, margin, h, fill=NIGHT, outline="")
            span = min(440, w - margin)
            if not self.shade or self.shade.width() != span:
                row = b"".join(b"\x09\x0e\x14" + bytes([round(255*(1 - i / span)**1.65)]) for i in range(span))
                self.shade = _skin(self, span, 560, [row] * 560)
            self.create_image(margin, 0, anchor="nw", image=self.shade)
        if studio:
            return
        x = 24 if small else 36
        def headline(lines, center, size):
            for i, line in enumerate(lines):
                self.create_text(x, center + (i - (len(lines)-1)/2) * size, text=line, fill="#f8fafb",
                                 anchor="w", font=(display_face(), -size, "bold"))
        if setup:
            headline(["Bilgisayarını", "bağla."], h//2 - 64, 54)
            self.create_text(x, h//2+12, text="Videoların bu bilgisayarda kalır.\nİncelemeyi tarayıcıdan yapabilirsin.",
                             fill="#f0f5f8", font=("Segoe UI", 11), anchor="nw")
            return
        headline(self.title.split(" ", 1), h//2 - 34, 46 if small else 64)
