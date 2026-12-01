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
        "fundo": "#f6f6f4",
        "superficie": "#ffffff",
        "superficie2": "#efefec",
        "realce": "#e7e7e3",
        "borda": "#e3e3df",
        "borda_forte": "#cdcdc8",
        "texto": "#1c1c1a",
        "texto_suave": "#74746d",
        "destaque": "#1f1f1d",
        "destaque_hover": "#3b3b38",
        "destaque_texto": "#fafaf8",
        "foco": "#3d6b5a",
        "selecao": "#e5ece8",
        "sucesso": "#2f7a4f",
        "aviso": "#94650f",
        "erro": "#b3402e",
        "tela": "#ededea",
    },
    "escuro": {
        "fundo": "#161615",
        "superficie": "#1e1e1d",
        "superficie2": "#262625",
        "realce": "#2f2f2d",
        "borda": "#2b2b29",
        "borda_forte": "#3c3c39",
        "texto": "#ebebe7",
        "texto_suave": "#9b9b94",
        "destaque": "#ebebe7",
        "destaque_hover": "#ffffff",
        "destaque_texto": "#161615",
        "foco": "#7fb39f",
        "selecao": "#283430",
        "sucesso": "#74c495",
        "aviso": "#ddb05a",
        "erro": "#ec8b78",
        "tela": "#111110",
    },
}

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

    @property
    def cores(self) -> dict[str, str]:
        return PALETAS[self.modo]

    @property
    def escuro(self) -> bool:
        return self.modo == "escuro"

    def ao_mudar(self, ouvinte: Callable[[], None]) -> None:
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

    def _configurar_fontes(self) -> None:
        familias = set(tkfont.families(self.root))
        self.familia = next(
            (f for f in ("Segoe UI Variable Text", "Segoe UI") if f in familias),
            "TkDefaultFont",
        )
        if self.familia == "TkDefaultFont":
            return
        for nome in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            try:
                tkfont.nametofont(nome).configure(family=self.familia, size=10)
            except tk.TclError:
                pass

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
        familia = self.familia

        e.configure(
            ".",
            background=c["fundo"],
            foreground=c["texto"],
            fieldbackground=c["superficie"],
            bordercolor=c["borda"],
            lightcolor=c["borda"],
            darkcolor=c["borda"],
            troughcolor=c["superficie2"],
            focuscolor=c["fundo"],
            selectbackground=c["selecao"],
            selectforeground=c["texto"],
            insertcolor=c["texto"],
        )
        e.map(".", foreground=[("disabled", c["texto_suave"])])

        e.configure("TFrame", background=c["fundo"])
        e.configure("Linha.TFrame", background=c["borda"])
        e.configure(
            "Card.TFrame",
            background=c["superficie"],
            bordercolor=c["borda"],
            lightcolor=c["borda"],
            darkcolor=c["borda"],
            relief="solid",
            borderwidth=1,
        )
        e.configure("Plano.TFrame", background=c["superficie"])

        e.configure("TLabel", background=c["fundo"], foreground=c["texto"])
        e.configure("Card.TLabel", background=c["superficie"], foreground=c["texto"])
        e.configure("Suave.TLabel", background=c["fundo"], foreground=c["texto_suave"])
        e.configure("CardSuave.TLabel", background=c["superficie"], foreground=c["texto_suave"])
        e.configure(
            "Marca.TLabel",
            background=c["fundo"],
            foreground=c["texto"],
            font=(familia, 12, "bold"),
        )
        e.configure(
            "Titulo.TLabel",
            background=c["fundo"],
            foreground=c["texto"],
            font=(familia, 15, "bold"),
        )
        e.configure(
            "Secao.TLabel",
            background=c["superficie"],
            foreground=c["texto"],
            font=(familia, 11, "bold"),
        )
        e.configure(
            "Painel.TLabel",
            background=c["fundo"],
            foreground=c["texto"],
            font=(familia, 10, "bold"),
        )
        e.configure(
            "Rotulo.TLabel",
            background=c["fundo"],
            foreground=c["texto_suave"],
            font=(familia, 9),
        )
        e.configure(
            "CardRotulo.TLabel",
            background=c["superficie"],
            foreground=c["texto_suave"],
            font=(familia, 9),
        )

        botao = dict(
            background=c["superficie"],
            foreground=c["texto"],
            bordercolor=c["borda_forte"],
            lightcolor=c["superficie"],
            darkcolor=c["superficie"],
            relief="solid",
            borderwidth=1,
            padding=(14, 6),
            focusthickness=0,
            focuscolor=c["superficie"],
        )
        e.configure("TButton", **botao)
        e.map(
            "TButton",
            background=[("disabled", c["fundo"]), ("pressed", c["realce"]), ("active", c["superficie2"])],
            lightcolor=[("pressed", c["realce"]), ("active", c["superficie2"])],
            darkcolor=[("pressed", c["realce"]), ("active", c["superficie2"])],
            bordercolor=[("disabled", c["borda"])],
            foreground=[("disabled", c["texto_suave"])],
        )

        e.configure(
            "Accent.TButton",
            background=c["destaque"],
            foreground=c["destaque_texto"],
            bordercolor=c["destaque"],
            lightcolor=c["destaque"],
            darkcolor=c["destaque"],
            focuscolor=c["destaque"],
        )
        e.map(
            "Accent.TButton",
            background=[("disabled", c["realce"]), ("pressed", c["destaque_hover"]), ("active", c["destaque_hover"])],
            lightcolor=[("disabled", c["realce"]), ("active", c["destaque_hover"])],
            darkcolor=[("disabled", c["realce"]), ("active", c["destaque_hover"])],
            bordercolor=[("disabled", c["realce"]), ("active", c["destaque_hover"])],
            foreground=[("disabled", c["texto_suave"])],
        )

        e.configure("Mini.TButton", padding=(8, 3), font=(familia, 9))

        for nome, fundo in (("Plano.TButton", c["fundo"]), ("CardPlano.TButton", c["superficie"])):
            e.configure(
                nome,
                background=fundo,
                foreground=c["texto_suave"],
                bordercolor=fundo,
                lightcolor=fundo,
                darkcolor=fundo,
                focuscolor=fundo,
                padding=(8, 5),
            )
            e.map(
                nome,
                background=[("pressed", c["realce"]), ("active", c["superficie2"])],
                lightcolor=[("pressed", c["realce"]), ("active", c["superficie2"])],
                darkcolor=[("pressed", c["realce"]), ("active", c["superficie2"])],
                bordercolor=[("pressed", c["realce"]), ("active", c["superficie2"])],
                foreground=[("active", c["texto"]), ("disabled", c["borda_forte"])],
            )
        e.configure("Plano.TButton", font=(familia, 9))
        e.configure("CardPlano.TButton", font=(familia, 9))
        e.configure("Tema.TButton", padding=6)
        e.layout("Tema.TButton", e.layout("Plano.TButton"))
        e.configure(
            "Tema.TButton",
            background=c["fundo"],
            bordercolor=c["fundo"],
            lightcolor=c["fundo"],
            darkcolor=c["fundo"],
            focuscolor=c["fundo"],
        )
        e.map(
            "Tema.TButton",
            background=[("active", c["superficie2"])],
            lightcolor=[("active", c["superficie2"])],
            darkcolor=[("active", c["superficie2"])],
            bordercolor=[("active", c["superficie2"])],
        )

        for nome, cor, peso in (
            ("Nav.TButton", c["texto_suave"], "normal"),
            ("NavAtivo.TButton", c["texto"], "bold"),
        ):
            e.configure(
                nome,
                background=c["fundo"],
                foreground=cor,
                bordercolor=c["fundo"],
                lightcolor=c["fundo"],
                darkcolor=c["fundo"],
                focuscolor=c["fundo"],
                padding=(2, 10, 2, 8),
                font=(familia, 10, peso),
            )
            e.map(
                nome,
                background=[("active", c["fundo"])],
                lightcolor=[("active", c["fundo"])],
                darkcolor=[("active", c["fundo"])],
                bordercolor=[("active", c["fundo"])],
                foreground=[("active", c["texto"])],
            )
        e.configure("NavLinha.TFrame", background=c["fundo"])
        e.configure("NavLinhaAtiva.TFrame", background=c["texto"])

        e.configure(
            "TEntry",
            fieldbackground=c["superficie"],
            foreground=c["texto"],
            bordercolor=c["borda_forte"],
            lightcolor=c["superficie"],
            darkcolor=c["superficie"],
            insertcolor=c["texto"],
            selectbackground=c["selecao"],
            selectforeground=c["texto"],
            padding=(8, 6),
        )
        e.map(
            "TEntry",
            bordercolor=[("focus", c["foco"])],
            lightcolor=[("focus", c["superficie"])],
            darkcolor=[("focus", c["superficie"])],
        )

        for nome, fundo in (("TCheckbutton", c["fundo"]), ("Card.TCheckbutton", c["superficie"])):
            e.configure(
                nome,
                background=fundo,
                foreground=c["texto"],
                indicatorbackground=c["superficie"],
                indicatorforeground=c["texto"],
                upperbordercolor=c["borda_forte"],
                lowerbordercolor=c["borda_forte"],
                focuscolor=fundo,
            )
            e.map(
                nome,
                background=[("active", fundo)],
                indicatorbackground=[("selected", c["superficie"])],
            )

        e.configure("TNotebook", background=c["fundo"], borderwidth=0, tabmargins=0)
        e.configure(
            "Plano.TNotebook",
            background=c["fundo"],
            bordercolor=c["fundo"],
            lightcolor=c["fundo"],
            darkcolor=c["fundo"],
            borderwidth=0,
            tabmargins=0,
            padding=0,
        )
        e.layout("Plano.TNotebook.Tab", [])
        e.layout("Plano.TNotebook", [("Notebook.client", {"sticky": "nswe"})])
        e.configure(
            "TNotebook.Tab",
            background=c["fundo"],
            foreground=c["texto_suave"],
            bordercolor=c["fundo"],
            lightcolor=c["fundo"],
            darkcolor=c["fundo"],
            padding=(16, 8),
        )
        e.map(
            "TNotebook.Tab",
            background=[("selected", c["superficie"]), ("active", c["superficie2"])],
            foreground=[("selected", c["texto"]), ("active", c["texto"])],
        )

        e.configure(
            "Treeview",
            background=c["superficie"],
            fieldbackground=c["superficie"],
            foreground=c["texto"],
            bordercolor=c["superficie"],
            lightcolor=c["superficie"],
            darkcolor=c["superficie"],
            borderwidth=0,
            relief="flat",
        )
        e.map(
            "Treeview",
            background=[("selected", c["selecao"])],
            foreground=[("selected", c["texto"])],
        )
        e.configure(
            "Treeview.Heading",
            background=c["superficie"],
            foreground=c["texto_suave"],
            bordercolor=c["borda"],
            lightcolor=c["superficie"],
            darkcolor=c["superficie"],
            relief="flat",
            padding=(10, 7),
            font=(familia, 9),
        )
        e.map("Treeview.Heading", background=[("active", c["superficie2"])])

        e.configure(
            "Horizontal.TProgressbar",
            background=c["texto"],
            troughcolor=c["realce"],
            bordercolor=c["realce"],
            lightcolor=c["texto"],
            darkcolor=c["texto"],
            thickness=3,
        )

        for orientacao, lado in (("Vertical", "ns"), ("Horizontal", "ew")):
            e.layout(
                f"{orientacao}.TScrollbar",
                [
                    (
                        f"{orientacao}.Scrollbar.trough",
                        {
                            "sticky": lado,
                            "children": [
                                (f"{orientacao}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})
                            ],
                        },
                    )
                ],
            )
            e.configure(
                f"{orientacao}.TScrollbar",
                background=c["realce"],
                troughcolor=c["superficie"],
                bordercolor=c["superficie"],
                lightcolor=c["realce"],
                darkcolor=c["realce"],
                arrowcolor=c["texto_suave"],
                gripcount=0,
                arrowsize=8,
                borderwidth=0,
                relief="flat",
            )
            e.map(
                f"{orientacao}.TScrollbar",
                background=[("active", c["borda_forte"]), ("disabled", c["superficie"])],
                lightcolor=[("active", c["borda_forte"])],
                darkcolor=[("active", c["borda_forte"])],
                arrowcolor=[("disabled", c["superficie"])],
            )

        e.configure("TPanedwindow", background=c["fundo"])
        e.configure("Sash", sashthickness=10, gripcount=0, background=c["fundo"], bordercolor=c["fundo"], lightcolor=c["fundo"], darkcolor=c["fundo"])
        e.configure(
            "TLabelframe",
            background=c["fundo"],
            bordercolor=c["borda"],
            lightcolor=c["borda"],
            darkcolor=c["borda"],
            relief="solid",
            borderwidth=1,
        )
        e.configure("TLabelframe.Label", background=c["fundo"], foreground=c["texto_suave"])
        e.configure("TSeparator", background=c["borda"])

    def aplicar_em(self, widget: tk.Misc) -> None:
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
        if sys.platform != "win32":
            return
        try:
            import ctypes

            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            valor = ctypes.c_int(1 if self.escuro else 0)
            for atributo in (20, 19):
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
