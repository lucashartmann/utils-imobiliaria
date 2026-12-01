import os
import sys

if getattr(sys, "frozen", False):
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")
    for nome in ("stdout", "stderr"):
        if getattr(sys, nome) is None:
            setattr(sys, nome, open(os.devnull, "w", encoding="utf-8"))

import tkinter as tk

from view.app import App


def preparar_windows():
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Imob")
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def caminho_icone():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", "imob.ico")


if __name__ == "__main__":
    preparar_windows()
    root = tk.Tk()
    escala = root.winfo_fpixels("1i") / 96
    root.geometry(f"{int(1200 * escala)}x{int(780 * escala)}")
    root.minsize(int(940 * escala), int(620 * escala))
    try:
        root.iconbitmap(default=caminho_icone())
    except Exception:
        pass
    App(root).run()
