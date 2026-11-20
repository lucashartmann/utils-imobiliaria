"""Light/dark theme for the whole app (ttk styles + classic tk widgets)."""

from __future__ import annotations

import json
import os
import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Callable

PALETAS = {
    "claro": {
        "fundo": "#f3f4f7",
        "superficie": "#fefefe",
        "superficie2": "#e8ebf0",
        "realce": "#dfe3ea",
        "borda": "#d3d8e0",
        "texto": "#1b2027",
        "texto_suave": "#647084",
        "destaque": "#2563eb",
        "destaque_hover": "#1d4fd7",
        "destaque_texto": "#fdfdfe",
        "selecao": "#d9e6ff",
        "sucesso": "#177a3e",
        "aviso": "#a8590a",
        "erro": "#b42323",
        "tela": "#e4e7ec",
    },
    "escuro": {
        "fundo": "#14161b",
        "superficie": "#1d2027",
        "superficie2": "#272b34",
        "realce": "#323743",
        "borda": "#343946",
        "texto": "#e7e9ee",
        "texto_suave": "#98a2b3",
        "destaque": "#3d7ff2",
        "destaque_hover": "#5a94f7",
        "destaque_texto": "#fdfdfe",
        "selecao": "#27437a",
        "sucesso": "#4bd58a",
        "aviso": "#f5b944",
        "erro": "#f47c7c",
        "tela": "#0f1115",
    },
}

# every colour the theme may have painted; anything else on a widget was set
# on purpose by its screen (e.g. the mask editor) and is left alone
_CORES_DO_TEMA = {v for paleta in PALETAS.values() for v in paleta.values()}


class Tema:
    def __init__(self, root: tk.Misc, arquivo_config: str):
        self.root = root
        self.arquivo_config = arquivo_config
        self.modo = self._ler_modo()
        self._ouvintes: list[Callable[[], None]] = []
        self.estilo = ttk.Style(root)
        try:
            self.estilo.theme_use("clam")
        except tk.TclError:
            pass
        self._configurar_fontes()

    # ------------------------------------------------------------------ state
    @property
    def cores(self) -> dict[str, str]:
        return PALETAS[self.modo]

    @property
    def escuro(self) -> bool:
        return self.modo == "escuro"

    def ao_mudar(self, ouvinte: Callable[[], None]) -> None:
        """Registers a callback for screens that paint things themselves."""
        self._ouvintes.append(ouvinte)

    def alternar(self) -> None:
        self.modo = "claro" if self.escuro else "escuro"
        self._salvar_modo()
        self.aplicar()

    def _ler_modo(self) -> str:
        try:
            with open(self.arquivo_config, encoding="utf-8") as f:
                modo = json.load(f).get("tema")
            if modo in PALETAS:
                return modo
        except Exception:
            pass
        return "claro"

    def _salvar_modo(self) -> None:
        dados = {}
        try:
            with open(self.arquivo_config, encoding="utf-8") as f:
                dados = json.load(f)
        except Exception:
            pass
        dados["tema"] = self.modo
        try:
            with open(self.arquivo_config, "w", encoding="utf-8") as f:
                json.dump(dados, f, indent=2)
        except Exception:
            pass

    # ------------------------------------------------------------------ fonts
    def _configurar_fontes(self) -> None:
        familias = set(tkfont.families(self.root))
        familia = next(
            (f for f in ("Segoe UI Variable Text", "Segoe UI") if f in familias), None
        )
        if not familia:
            return
        for nome in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            try:
                tkfont.nametofont(nome).configure(family=familia, size=10)
            except tk.TclError:
                pass

    # ------------------------------------------------------------------ apply
    def aplicar(self) -> None:
        self._aplicar_ttk()
        self.aplicar_em(self.root)
        self._barra_de_titulo()
        for ouvinte in list(self._ouvintes):
            try:
                ouvinte()
            except Exception:
                pass

    def _aplicar_ttk(self) -> None:
        c = self.cores
        e = self.estilo

        e.configure(
            ".",
            background=c["fundo"],
            foreground=c["texto"],
            fieldbackground=c["superficie"],
            bordercolor=c["borda"],
            lightcolor=c["borda"],
            darkcolor=c["borda"],
            troughcolor=c["superficie2"],
            focuscolor=c["destaque"],
            selectbackground=c["destaque"],
            selectforeground=c["destaque_texto"],
            insertcolor=c["texto"],
        )
        e.map(".", foreground=[("disabled", c["texto_suave"])])

        e.configure("TFrame", background=c["fundo"])
        e.configure("Card.TFrame", background=c["superficie"])
        e.configure("TLabel", background=c["fundo"], foreground=c["texto"])
        e.configure("Card.TLabel", background=c["superficie"], foreground=c["texto"])
        e.configure("Suave.TLabel", background=c["fundo"], foreground=c["texto_suave"])
        e.configure(
            "CardSuave.TLabel", background=c["superficie"], foreground=c["texto_suave"]
        )
        e.configure(
            "Titulo.TLabel",
            background=c["fundo"],
            foreground=c["texto"],
            font=("Segoe UI Semibold", 14),
        )
        e.configure(
            "Secao.TLabel",
            background=c["superficie"],
            foreground=c["texto"],
            font=("Segoe UI Semibold", 10),
        )

        e.configure(
            "TButton",
            background=c["superficie2"],
            foreground=c["texto"],
            bordercolor=c["borda"],
            lightcolor=c["superficie2"],
            darkcolor=c["superficie2"],
            relief="flat",
            padding=(12, 6),
            focusthickness=1,
        )
        e.map(
            "TButton",
            background=[
                ("disabled", c["superficie2"]),
                ("pressed", c["borda"]),
                ("active", c["realce"]),
            ],
            lightcolor=[("pressed", c["borda"]), ("active", c["realce"])],
            darkcolor=[("pressed", c["borda"]), ("active", c["realce"])],
            foreground=[("disabled", c["texto_suave"])],
        )
        e.configure(
            "Accent.TButton",
            background=c["destaque"],
            foreground=c["destaque_texto"],
            bordercolor=c["destaque"],
            lightcolor=c["destaque"],
            darkcolor=c["destaque"],
            font=("Segoe UI Semibold", 10),
        )
        e.map(
            "Accent.TButton",
            background=[
                ("disabled", c["realce"]),
                ("pressed", c["destaque_hover"]),
                ("active", c["destaque_hover"]),
            ],
            lightcolor=[("disabled", c["realce"]), ("active", c["destaque_hover"])],
            darkcolor=[("disabled", c["realce"]), ("active", c["destaque_hover"])],
            bordercolor=[("disabled", c["realce"]), ("active", c["destaque_hover"])],
            foreground=[("disabled", c["texto_suave"])],
        )
        e.configure(
            "Mini.TButton", padding=(6, 3), font=("Segoe UI", 9)
        )
        e.configure(
            "Tema.TButton",
            background=c["fundo"],
            lightcolor=c["fundo"],
            darkcolor=c["fundo"],
            bordercolor=c["borda"],
            padding=(12, 5),
        )

        e.configure(
            "TEntry",
            fieldbackground=c["superficie"],
            foreground=c["texto"],
            bordercolor=c["borda"],
            lightcolor=c["superficie"],
            darkcolor=c["superficie"],
            insertcolor=c["texto"],
            padding=6,
        )
        e.map(
            "TEntry",
            bordercolor=[("focus", c["destaque"])],
            lightcolor=[("focus", c["destaque"])],
            darkcolor=[("focus", c["destaque"])],
        )

        e.configure(
            "TCheckbutton",
            background=c["fundo"],
            foreground=c["texto"],
            indicatorbackground=c["superficie"],
            indicatorforeground=c["destaque"],
        )
        e.configure("Card.TCheckbutton", background=c["superficie"])
        e.map(
            "TCheckbutton",
            background=[("active", c["fundo"])],
            indicatorbackground=[("selected", c["superficie"])],
        )
        e.map("Card.TCheckbutton", background=[("active", c["superficie"])])

        e.configure("TNotebook", background=c["fundo"], borderwidth=0, tabmargins=(8, 4, 8, 0))
        e.configure(
            "TNotebook.Tab",
            background=c["fundo"],
            foreground=c["texto_suave"],
            bordercolor=c["fundo"],
            lightcolor=c["fundo"],
            darkcolor=c["fundo"],
            padding=(18, 8),
            font=("Segoe UI Semibold", 10),
        )
        e.map(
            "TNotebook.Tab",
            background=[("selected", c["superficie"]), ("active", c["superficie2"])],
            foreground=[("selected", c["destaque"]), ("active", c["texto"])],
            lightcolor=[("selected", c["superficie"])],
            darkcolor=[("selected", c["superficie"])],
            bordercolor=[("selected", c["borda"])],
            padding=[("selected", (18, 8))],
        )

        e.configure(
            "Treeview",
            background=c["superficie"],
            fieldbackground=c["superficie"],
            foreground=c["texto"],
            bordercolor=c["borda"],
            lightcolor=c["borda"],
            darkcolor=c["borda"],
            borderwidth=1,
        )
        e.map(
            "Treeview",
            background=[("selected", c["selecao"])],
            foreground=[("selected", c["texto"])],
        )
        e.configure(
            "Treeview.Heading",
            background=c["superficie2"],
            foreground=c["texto_suave"],
            bordercolor=c["borda"],
            lightcolor=c["superficie2"],
            darkcolor=c["superficie2"],
            relief="flat",
            padding=(8, 5),
            font=("Segoe UI Semibold", 9),
        )
        e.map("Treeview.Heading", background=[("active", c["realce"])])

        e.configure(
            "TProgressbar",
            background=c["destaque"],
            troughcolor=c["superficie2"],
            bordercolor=c["superficie2"],
            lightcolor=c["destaque"],
            darkcolor=c["destaque"],
            thickness=8,
        )

        for orientacao in ("Vertical", "Horizontal"):
            e.configure(
                f"{orientacao}.TScrollbar",
                background=c["realce"],
                troughcolor=c["superficie"],
                bordercolor=c["superficie"],
                lightcolor=c["realce"],
                darkcolor=c["realce"],
                arrowcolor=c["texto_suave"],
                gripcount=0,
                arrowsize=13,
            )
            e.map(
                f"{orientacao}.TScrollbar",
                background=[("active", c["borda"]), ("disabled", c["superficie"])],
                arrowcolor=[("disabled", c["superficie"])],
            )

        e.configure("TPanedwindow", background=c["fundo"])
        e.configure("Sash", sashthickness=8, gripcount=0)
        e.configure(
            "TLabelframe",
            background=c["fundo"],
            bordercolor=c["borda"],
            lightcolor=c["borda"],
            darkcolor=c["borda"],
            relief="solid",
            borderwidth=1,
        )
        e.configure(
            "TLabelframe.Label",
            background=c["fundo"],
            foreground=c["texto_suave"],
            font=("Segoe UI Semibold", 9),
        )
        e.configure("TSeparator", background=c["borda"])

    def aplicar_em(self, widget: tk.Misc) -> None:
        """Recolours classic tk widgets, recursively, wherever they still use
        default (or previously themed) colours."""
        c = self.cores
        classe = widget.winfo_class()

        if classe in ("Tk", "Toplevel", "Frame", "Labelframe", "PanedWindow"):
            self._definir(widget, bg=c["fundo"])
            if classe == "Labelframe":
                self._definir(widget, fg=c["texto_suave"])
        elif classe in ("Label", "Message"):
            self._definir(widget, bg=c["fundo"], fg=c["texto"])
        elif classe == "Button":
            self._definir(
                widget,
                bg=c["superficie2"],
                fg=c["texto"],
                activebackground=c["realce"],
                activeforeground=c["texto"],
                highlightbackground=c["fundo"],
            )
        elif classe in ("Checkbutton", "Radiobutton"):
            self._definir(
                widget,
                bg=c["fundo"],
                fg=c["texto"],
                activebackground=c["fundo"],
                activeforeground=c["texto"],
                selectcolor=c["superficie"],
            )
        elif classe in ("Entry", "Text", "Listbox", "Spinbox"):
            self._definir(
                widget,
                bg=c["superficie"],
                fg=c["texto"],
                insertbackground=c["texto"],
                highlightbackground=c["borda"],
                highlightcolor=c["destaque"],
                selectbackground=c["destaque"],
                selectforeground=c["destaque_texto"],
            )
        elif classe == "Canvas":
            self._definir(widget, bg=c["tela"], highlightbackground=c["borda"])
        elif classe == "Scale":
            self._definir(
                widget,
                bg=c["fundo"],
                fg=c["texto"],
                troughcolor=c["superficie2"],
                highlightbackground=c["fundo"],
            )
        elif classe == "Menu":
            self._definir(
                widget,
                bg=c["superficie"],
                fg=c["texto"],
                activebackground=c["destaque"],
                activeforeground=c["destaque_texto"],
            )

        for filho in widget.winfo_children():
            self.aplicar_em(filho)

    @staticmethod
    def _definir(widget: tk.Misc, **opcoes: str) -> None:
        for opcao, valor in opcoes.items():
            try:
                atual = str(widget.cget(opcao))
            except tk.TclError:
                continue
            if atual.startswith("System") or atual.lower() in _CORES_DO_TEMA:
                try:
                    widget.configure(**{opcao: valor})
                except tk.TclError:
                    pass

    def _barra_de_titulo(self) -> None:
        """Dark/light native title bar on Windows 10/11."""
        if sys.platform != "win32":
            return
        try:
            import ctypes

            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            valor = ctypes.c_int(1 if self.escuro else 0)
            for atributo in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, old)
                if (
                    ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, atributo, ctypes.byref(valor), ctypes.sizeof(valor)
                    )
                    == 0
                ):
                    break
        except Exception:
            pass


def caminho_config(home: str) -> str:
    return os.path.join(home, "config_ui.json")
