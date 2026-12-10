"""Monochrome toolbar icons in the same 16 px grid as the Cloud icons."""

from tkinter import BitmapImage


ICON_ROWS = {
    "clips": "0000 0000 fe7f fe7f 0660 6660 e661 2667 2667 e661 6660 0660 fe7f fe7f 0000 0000",
    "studio": "000c 001f e033 f83f ff07 f301 fe1f fe1f 0618 0618 0618 0618 0618 fe1f fe1f 0000",
    "preparation": "0000 c003 c003 6c36 7c3e c663 ce73 6c36 6c36 ce73 c663 7c3e 6c36 c003 c003 0000",
    "folder": "0000 0000 0000 7e00 7e00 c67f c67f 0660 0660 0660 0660 0660 fe7f fe7f 0000 0000",
    "external": "0000 007e fc7f fc79 0c7c 0c6e 0c67 8c33 cc31 cc30 0c30 0c30 fc3f fc3f 0000 0000",
    "link": "0000 0000 0018 007c 006e 0046 f067 9833 cc19 e60f 6200 7600 3e00 1800 0000 0000",
    "plus": "0000 0000 8001 8001 8001 8001 8001 fc3f fc3f 8001 8001 8001 8001 8001 0000 0000",
    "disk": "0000 0000 fe7f fe7f 0660 0660 0660 0660 fe7f fe7f 766e 766e fe7f fe7f 0000 0000",
}


def load_icon(master, name, color):
    rows = bytes.fromhex(ICON_ROWS[name])
    pixels = ", ".join(f"0x{byte:02x}" for byte in rows)
    bitmap = f"#define icon_width 16\n#define icon_height 16\nstatic unsigned char icon_bits[] = {{ {pixels} }};"
    return BitmapImage(master=master, foreground=color, data=bitmap)
