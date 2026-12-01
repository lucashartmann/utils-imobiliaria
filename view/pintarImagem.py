import argparse
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image as PILImage, ImageDraw, ImageTk

from view import icones

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif"}


class SaveResultDialog(tk.Toplevel):
    def __init__(self, parent, result_image: PILImage.Image, original_path: Path, tema=None):
        super().__init__(parent)
        self.result_image = result_image
        self.original_path = original_path
        self.choice = None

        self.title("Logo removida")
        self.resizable(False, False)
        self.transient(parent)

        corpo = ttk.Frame(self, padding=(22, 20, 22, 18))
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="Logo removida", style="Painel.TLabel").pack(anchor="w")
        ttk.Label(
            corpo,
            text=f"O que fazer com o resultado de {original_path.name}?",
            style="Suave.TLabel",
        ).pack(anchor="w", pady=(4, 16))

        ttk.Button(
            corpo, text="Substituir original", style="Accent.TButton", command=self._overwrite
        ).pack(fill="x")
        ttk.Button(corpo, text="Salvar como cópia", command=self._saveas).pack(
            fill="x", pady=(8, 0)
        )
        ttk.Button(corpo, text="Descartar", style="Plano.TButton", command=self._discard).pack(
            fill="x", pady=(8, 0)
        )

        if tema is not None:
            tema.aplicar_em(self)
        self.protocol("WM_DELETE_WINDOW", self._discard)
        self.grab_set()
        self.wait_window()

    def _overwrite(self):
        self.result_image.save(self.original_path)
        self.choice = ("overwrite", self.original_path)
        self.destroy()

    def _saveas(self):
        out = self.original_path.parent / f"{self.original_path.stem}_sem_logo.png"
        self.result_image.save(out)
        self.choice = ("saveas", out)
        self.destroy()

    def _discard(self):
        self.choice = ("discard", None)
        self.destroy()


class Pincel:
    def _iniciar_pincel(self):
        self.mask: Optional[PILImage.Image] = None
        self._draw: Optional[ImageDraw.ImageDraw] = None
        self._undo_stack: list[bytes] = []
        self._mouse_down = False
        self._redesenho_pendente = None
        self.brush_size = 20
        self.erase_mode = False
        self.zoom = 1.0

    def _ligar_eventos(self, canvas: tk.Canvas):
        canvas.bind("<ButtonPress-1>", lambda e: self._iniciar_traco(e, False))
        canvas.bind("<B1-Motion>", self._on_mouse_move)
        canvas.bind("<ButtonRelease-1>", self._on_mouse_up)
        canvas.bind("<ButtonPress-3>", lambda e: self._iniciar_traco(e, True))
        canvas.bind("<B3-Motion>", self._on_mouse_move)
        canvas.bind("<ButtonRelease-3>", self._on_mouse_up)
        for evento in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            canvas.bind(evento, self._on_scroll)

    def _definir_mascara(self, mascara: PILImage.Image):
        self.mask = mascara
        self._draw = ImageDraw.Draw(mascara)

    def _redesenhar(self):
        raise NotImplementedError

    def _status(self, msg: str):
        pass

    def _mostrar_info(self, msg: str):
        pass

    def info_pincel(self) -> str:
        return f"Pincel {self.brush_size}px   Zoom {self.zoom:.1f}×"

    def _agendar_redesenho(self):
        if self._redesenho_pendente is None:
            self._redesenho_pendente = self.after_idle(self._executar_redesenho)

    def _executar_redesenho(self):
        self._redesenho_pendente = None
        self._redesenhar()

    def _para_mascara(self, cx, cy):
        w, h = self.mask.size
        px = int(self.canvas.canvasx(cx) / self.zoom)
        py = int(self.canvas.canvasy(cy) / self.zoom)
        return max(0, min(w - 1, px)), max(0, min(h - 1, py))

    def _paint_at(self, cx, cy):
        if self._draw is None:
            return
        px, py = self._para_mascara(cx, cy)
        r = self.brush_size
        self._draw.ellipse([px - r, py - r, px + r, py + r], fill=0 if self.erase_mode else 255)
        self._agendar_redesenho()

    def _iniciar_traco(self, event, apagar: bool):
        if self.mask is None:
            return
        self.erase_mode = apagar
        self._mouse_down = True
        self.push_undo()
        self._paint_at(event.x, event.y)

    def _on_mouse_move(self, event):
        if self._mouse_down:
            self._paint_at(event.x, event.y)

    def _on_mouse_up(self, event):
        self._mouse_down = False

    def _on_scroll(self, event):
        if event.num == 4 or event.delta > 0:
            self.zoom_in()
        else:
            self.zoom_out()

    def _definir_zoom(self, zoom: float):
        self.zoom = zoom
        self._redesenhar()

    def zoom_in(self):
        self._definir_zoom(min(8.0, round(self.zoom * 1.25, 3)))

    def zoom_out(self):
        self._definir_zoom(max(0.1, round(self.zoom / 1.25, 3)))

    def zoom_reset(self):
        self._definir_zoom(1.0)

    def brush_smaller(self):
        self.brush_size = max(2, self.brush_size - 5)
        self._mostrar_info(self.info_pincel())

    def brush_bigger(self):
        self.brush_size = min(200, self.brush_size + 10)
        self._mostrar_info(self.info_pincel())

    def push_undo(self):
        if self.mask is None:
            return
        self._undo_stack.append(self.mask.tobytes())
        if len(self._undo_stack) > 50:
            self._undo_stack.pop(0)

    def undo(self):
        if not self._undo_stack or self.mask is None:
            self._status("Nada para desfazer")
            return
        self._definir_mascara(PILImage.frombytes("L", self.mask.size, self._undo_stack.pop()))
        self._redesenhar()
        self._status("Desfeito")

    def clear_mask(self):
        if self.mask is None:
            return
        self.push_undo()
        self._definir_mascara(PILImage.new("L", self.mask.size, 0))
        self._redesenhar()
        self._status("Máscara limpa")

    def _criar_canvas(self, parent, bg=None):
        hbar = ttk.Scrollbar(parent, orient="horizontal")
        hbar.pack(side="bottom", fill="x")
        vbar = ttk.Scrollbar(parent, orient="vertical")
        vbar.pack(side="right", fill="y")
        self.canvas = tk.Canvas(
            parent,
            bg=bg,
            bd=0,
            highlightthickness=0,
            cursor="crosshair",
            xscrollcommand=hbar.set,
            yscrollcommand=vbar.set,
        )
        self.canvas.pack(fill="both", expand=True)
        hbar.config(command=self.canvas.xview)
        vbar.config(command=self.canvas.yview)
        self._tk_img = None
        self._ligar_eventos(self.canvas)

    def _exibir(self, imagem: PILImage.Image):
        if self._tk_img is not None and (self._tk_img.width(), self._tk_img.height()) == imagem.size:
            self._tk_img.paste(imagem)
        else:
            self._tk_img = ImageTk.PhotoImage(imagem)
            self.canvas.delete("all")
            self.canvas.create_image(0, 0, anchor="nw", image=self._tk_img)
        self.canvas.configure(scrollregion=(0, 0, imagem.width, imagem.height))
        self._mostrar_info(self.info_pincel())

    def _tamanho_zoom(self):
        w, h = self.mask.size
        return max(1, int(w * self.zoom)), max(1, int(h * self.zoom))


def _secao(parent, texto, primeira=False):
    ttk.Label(parent, text=texto, style="Rotulo.TLabel").pack(
        fill="x", pady=(0 if primeira else 18, 6)
    )


def _botao(parent, texto, comando, estilo="TButton"):
    ttk.Button(parent, text=texto, command=comando, style=estilo).pack(fill="x", pady=(0, 6))


def _par(parent, esquerda, direita):
    linha = ttk.Frame(parent)
    linha.pack(fill="x", pady=(0, 6))
    linha.columnconfigure((0, 1), weight=1, uniform="par")
    for coluna, (texto, comando) in enumerate((esquerda, direita)):
        ttk.Button(linha, text=texto, command=comando).grid(
            row=0, column=coluna, sticky="ew", padx=(0, 3) if coluna == 0 else (3, 0)
        )


class CriarMascaraDialog(Pincel, tk.Toplevel):
    def __init__(self, parent, callback, width=800, height=600, tema=None):
        tk.Toplevel.__init__(self, parent)
        self._iniciar_pincel()
        self.title("Nova máscara")
        self.geometry("1200x800")
        self.resizable(True, True)
        self.callback = callback
        self._definir_mascara(PILImage.new("L", (width, height), 0))
        self._build_ui(width, height)
        if tema is not None:
            tema.aplicar_em(self)
        self._redesenhar()
        self.bind("<Control-z>", lambda e: self.undo())
        self.bind("<c>", lambda e: self.clear_mask())

    def _build_ui(self, width, height):
        top = ttk.Frame(self, padding=(16, 12))
        top.pack(fill="x")
        ttk.Label(top, text="Tamanho", style="Rotulo.TLabel").pack(side="left", padx=(0, 8))
        self._var_w = tk.StringVar(value=str(width))
        self._var_h = tk.StringVar(value=str(height))
        ttk.Entry(top, textvariable=self._var_w, width=6).pack(side="left")
        ttk.Label(top, text="×", style="Suave.TLabel").pack(side="left", padx=6)
        ttk.Entry(top, textvariable=self._var_h, width=6).pack(side="left")
        ttk.Button(top, text="Aplicar", style="Plano.TButton", command=self._apply_size).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(top, text="Confirmar", style="Accent.TButton", command=self._confirm).pack(
            side="right"
        )
        ttk.Button(top, text="Cancelar", command=self.destroy).pack(side="right", padx=(0, 8))
        ttk.Frame(self, height=1, style="Linha.TFrame").pack(fill="x")

        self._status_var = tk.StringVar(
            value="Botão esquerdo pinta, direito apaga, roda do mouse dá zoom."
        )
        rodape = ttk.Frame(self, padding=(16, 8))
        rodape.pack(side="bottom", fill="x")
        ttk.Label(rodape, textvariable=self._status_var, style="Suave.TLabel").pack(side="left")

        main = ttk.Frame(self)
        main.pack(fill="both", expand=True)
        side = ttk.Frame(main, padding=(16, 16), width=200)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self._build_side(side)
        frame_canvas = ttk.Frame(main)
        frame_canvas.pack(side="left", fill="both", expand=True)
        self._criar_canvas(frame_canvas, "black")

    def _build_side(self, parent):
        _secao(parent, "Modo", primeira=True)
        _par(parent, ("Pintar", self._set_paint), ("Apagar", self._set_erase))

        _secao(parent, "Pincel e zoom")
        self._brush_lbl = tk.StringVar(value=self.info_pincel())
        ttk.Label(parent, textvariable=self._brush_lbl, style="Suave.TLabel").pack(
            fill="x", pady=(0, 6)
        )
        _par(parent, ("Menor", self.brush_smaller), ("Maior", self.brush_bigger))
        _par(parent, ("Zoom −", self.zoom_out), ("Zoom +", self.zoom_in))
        _botao(parent, "Tamanho real", self.zoom_reset)

        _secao(parent, "Editar")
        _botao(parent, "Desfazer   Ctrl+Z", self.undo)
        _botao(parent, "Limpar   C", self.clear_mask)

    def _status(self, msg: str):
        self._status_var.set(msg)

    def _mostrar_info(self, msg: str):
        self._brush_lbl.set(msg)

    def _apply_size(self):
        try:
            w = max(1, int(self._var_w.get()))
            h = max(1, int(self._var_h.get()))
        except ValueError:
            messagebox.showerror(
                "Erro", "Largura e altura devem ser números inteiros.", parent=self)
            return
        self._undo_stack.clear()
        self._definir_mascara(PILImage.new("L", (w, h), 0))
        self.zoom_reset()

    def _redesenhar(self):
        self._exibir(self.mask.resize(self._tamanho_zoom(), PILImage.NEAREST).convert("RGB"))

    def _set_paint(self):
        self.erase_mode = False
        self._status("Modo: pintar")

    def _set_erase(self):
        self.erase_mode = True
        self._status("Modo: apagar")

    def _confirm(self):
        self.callback(self.mask.copy())
        self.destroy()


class MaskCanvas(Pincel, tk.Frame):
    def __init__(self, parent, on_status=None, on_brush_info=None, **kwargs):
        tk.Frame.__init__(self, parent, **kwargs)
        self._iniciar_pincel()
        self.on_status = on_status or (lambda msg: None)
        self.on_brush_info = on_brush_info or (lambda msg: None)
        self.orig: Optional[PILImage.Image] = None
        self._camadas = None
        self._criar_canvas(self)

    def _status(self, msg: str):
        self.on_status(msg)

    def _mostrar_info(self, msg: str):
        self.on_brush_info(msg)

    def load_image(self, path: Path):
        with PILImage.open(path) as imagem:
            self.orig = imagem.convert("RGBA")
        self._definir_mascara(PILImage.new("L", self.orig.size, 0))
        self._undo_stack.clear()
        self._camadas = None
        self.zoom = 1.0
        self._redesenhar()

    def _obter_camadas(self):
        if self._camadas is None or self._camadas[0] != self.zoom:
            base = self.orig.convert("RGB")
            destaque = PILImage.alpha_composite(
                self.orig, PILImage.new("RGBA", self.orig.size, (220, 50, 50, 160))
            ).convert("RGB")
            if self.zoom != 1.0:
                tamanho = self._tamanho_zoom()
                base = base.resize(tamanho, PILImage.NEAREST)
                destaque = destaque.resize(tamanho, PILImage.NEAREST)
            self._camadas = (self.zoom, base, destaque)
        return self._camadas[1], self._camadas[2]

    def _redesenhar(self):
        if self.orig is None:
            self.canvas.delete("all")
            self._tk_img = None
            return
        base, destaque = self._obter_camadas()
        mascara = self.mask
        if self.zoom != 1.0:
            mascara = mascara.resize(base.size, PILImage.NEAREST)
        self._exibir(PILImage.composite(destaque, base, mascara))

    def get_mask(self) -> Optional[PILImage.Image]:
        return self.mask.copy() if self.mask else None

    def get_orig(self) -> Optional[PILImage.Image]:
        return self.orig


class ImageTree(ttk.Frame):
    def __init__(self, parent, folder: Path, on_file_selected=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.on_file_selected = on_file_selected or (lambda p: None)
        self._folder = folder
        self._icone_pasta = icones.foto(icones.icone("pasta", "#8c8c86", 16))

        row = ttk.Frame(self)
        row.pack(fill="x", pady=(0, 8))
        ttk.Label(row, text="Arquivos", style="Painel.TLabel").pack(side="left")
        ttk.Button(row, text="Trocar pasta", style="Plano.TButton", command=self._change_folder).pack(
            side="right"
        )

        moldura = ttk.Frame(self, style="Card.TFrame", padding=1)
        moldura.pack(fill="both", expand=True)
        vsb = ttk.Scrollbar(moldura, orient="vertical")
        vsb.pack(side="right", fill="y")
        self._tree = ttk.Treeview(
            moldura, selectmode="browse", yscrollcommand=vsb.set, show="tree")
        self._tree.pack(fill="both", expand=True, padx=(6, 0), pady=4)
        vsb.config(command=self._tree.yview)

        self._tree.bind("<<TreeviewOpen>>", self._on_open)
        self._tree.bind("<Double-1>", self._on_double_click)
        self._tree.bind("<Return>", self._on_double_click)

        self._populate(folder)

    def _change_folder(self):
        pasta = filedialog.askdirectory(initialdir=str(self._folder), title="Escolher pasta")
        if pasta:
            self._folder = Path(pasta).resolve()
            self._populate(self._folder)

    def _populate(self, folder: Path):
        self._tree.delete(*self._tree.get_children())
        self._insert_dir("", folder)

    def _insert_dir(self, parent, folder: Path):
        for p in sorted(folder.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
            if p.is_dir():
                node = self._tree.insert(
                    parent, "end", text=f"{p.name}", image=self._icone_pasta, open=False)
                self._tree.insert(node, "end", text="...")
                self._tree.item(node, values=[str(p)])
            elif p.suffix.lower() in IMAGE_EXTS:
                node = self._tree.insert(parent, "end", text=f"{p.name}")
                self._tree.item(node, values=[str(p)])

    def _on_open(self, event):
        node = self._tree.focus()
        vals = self._tree.item(node, "values")
        if not vals:
            return
        p = Path(vals[0])
        if p.is_dir():
            children = self._tree.get_children(node)
            if len(children) == 1 and self._tree.item(children[0], "text") == "...":
                self._tree.delete(children[0])
                self._insert_dir(node, p)

    def _on_double_click(self, event):
        node = self._tree.focus()
        vals = self._tree.item(node, "values")
        if not vals:
            return
        p = Path(vals[0])
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
            self.on_file_selected(p)


class SidePanel(ttk.Frame):
    def __init__(self, parent, app, **kwargs):
        super().__init__(parent, padding=(20, 18, 16, 18), **kwargs)
        self.app = app
        self._build()

    def _build(self):
        _secao(self, "Modo", primeira=True)
        _par(self, ("Pintar", self.app.set_paint), ("Apagar", self.app.set_erase))

        _secao(self, "Pincel e zoom")
        self.brush_lbl = tk.StringVar(value="Pincel 20px   Zoom 1.0×")
        ttk.Label(self, textvariable=self.brush_lbl, style="Suave.TLabel").pack(
            fill="x", pady=(0, 6)
        )
        _par(self, ("Menor", self.app.brush_smaller), ("Maior", self.app.brush_bigger))
        _par(self, ("Zoom −", self.app.zoom_out), ("Zoom +", self.app.zoom_in))
        _botao(self, "Tamanho real", self.app.zoom_reset)

        _secao(self, "Editar")
        _par(self, ("Desfazer", self.app.undo), ("Limpar", self.app.clear_mask))

        _secao(self, "Máscara")
        _botao(self, "Nova máscara", self.app.criar_mascara)
        _botao(self, "Salvar máscara", self.app.preview_mask)

        self.status_lbl = tk.StringVar(value="Abra uma imagem na lista ao lado.")
        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x")
        _botao(rodape, "Remover logo", self.app.remover_logo, "Accent.TButton")
        ttk.Label(
            rodape,
            textvariable=self.status_lbl,
            style="Suave.TLabel",
            wraplength=190,
            justify="left",
        ).pack(fill="x", pady=(6, 0))


class LogoPainterApp:
    def __init__(
        self,
        root: tk.Tk,
        folder: str,
        container=None,
        obter_removedor=None,
        tema=None,
    ):
        self.root = root
        self.container = container or root
        self.folder = Path(folder).resolve()
        self.tema = tema
        self._obter_removedor = obter_removedor or _removedor_padrao
        self._current_path: Optional[Path] = None
        self._last_result: Optional[PILImage.Image] = None
        self._ocupado = False

        self._build_ui()
        self._hotkeys_ativos = False
        self._atalhos_zoom = (
            "<Control-equal>",
            "<Control-minus>",
            "<Control-0>",
        )
        self.ativar_atalhos()

    def _build_ui(self):
        main = ttk.Frame(self.container)
        main.pack(fill="both", expand=True)

        self._side = SidePanel(main, self, width=236)
        self._side.pack(side="left", fill="y")
        self._side.pack_propagate(False)

        self._tree = ImageTree(
            main,
            self.folder,
            on_file_selected=self._open_image,
            width=260,
            padding=(16, 18, 20, 18),
        )
        self._tree.pack(side="right", fill="y")
        self._tree.pack_propagate(False)

        centro = ttk.Frame(main, padding=(0, 18, 0, 18))
        centro.pack(side="left", fill="both", expand=True)
        self._info_var = tk.StringVar(
            value="Clique duas vezes numa imagem para começar. "
            "Botão esquerdo pinta, direito apaga."
        )
        ttk.Label(centro, textvariable=self._info_var, style="Suave.TLabel").pack(
            fill="x", pady=(0, 8)
        )
        moldura = ttk.Frame(centro, style="Card.TFrame", padding=1)
        moldura.pack(fill="both", expand=True)
        self._canvas_widget = MaskCanvas(
            moldura,
            on_status=self._set_status,
            on_brush_info=lambda msg: self._side.brush_lbl.set(msg),
        )
        self._canvas_widget.pack(fill="both", expand=True)

    def ativar_atalhos(self):
        if self._hotkeys_ativos:
            return
        self.root.bind_all("<Control-z>", lambda e: self.undo(), add="+")
        self.root.bind_all("<c>", lambda e: self._atalho(self.clear_mask), add="+")
        self.root.bind_all("<p>", lambda e: self._atalho(self.preview_mask), add="+")
        self.root.bind_all("<s>", lambda e: self._atalho(self.remover_logo), add="+")
        self.root.bind_all("<Control-equal>", lambda e: self.zoom_in(), add="+")
        self.root.bind_all("<Control-minus>", lambda e: self.zoom_out(), add="+")
        self.root.bind_all("<Control-0>", lambda e: self.zoom_reset(), add="+")
        self._hotkeys_ativos = True

    def _atalho(self, funcao):
        foco = self.root.focus_get()
        if foco is not None and foco.winfo_class() in ("TEntry", "Entry", "Text"):
            return
        funcao()

    def desativar_atalhos(self):
        if not self._hotkeys_ativos:
            return
        for seq in self._atalhos_zoom + ("<Control-z>", "<c>", "<p>", "<s>"):
            self.root.unbind_all(seq)
        self._hotkeys_ativos = False

    def _set_status(self, msg: str):
        self._side.status_lbl.set(msg)

    def _set_info(self, msg: str):
        self._info_var.set(msg)

    def _open_image(self, path: Path):
        if path.suffix.lower() not in IMAGE_EXTS:
            return
        self._current_path = path
        self._canvas_widget.load_image(path)
        self._set_info(path.name)
        self._set_status("Pinte sobre a logo e clique em Remover logo.")

    def set_paint(self):
        self._canvas_widget.erase_mode = False
        self._set_status("Modo: pintar")

    def set_erase(self):
        self._canvas_widget.erase_mode = True
        self._set_status("Modo: apagar")

    def brush_smaller(self):
        self._canvas_widget.brush_smaller()

    def brush_bigger(self):
        self._canvas_widget.brush_bigger()

    def zoom_in(self):
        self._canvas_widget.zoom_in()

    def zoom_out(self):
        self._canvas_widget.zoom_out()

    def zoom_reset(self):
        self._canvas_widget.zoom_reset()

    def undo(self):
        self._canvas_widget.undo()

    def clear_mask(self):
        self._canvas_widget.clear_mask()

    def criar_mascara(self):
        if self._canvas_widget.orig:
            w, h = self._canvas_widget.orig.size
        else:
            w, h = 800, 600

        def on_mask_ready(mask: PILImage.Image):
            path = filedialog.asksaveasfilename(
                parent=self.root,
                title="Salvar máscara",
                defaultextension=".png",
                filetypes=[("PNG", "*.png"), ("Todos", "*.*")],
                initialfile="mascara.png",
            )
            if path:
                mask.save(path)
                self._set_status(f"Máscara salva: {Path(path).name}")

        CriarMascaraDialog(
            self.root, callback=on_mask_ready, width=w, height=h, tema=self.tema)

    def preview_mask(self):
        if self._canvas_widget.mask is None or self._current_path is None:
            messagebox.showwarning(
                "Aviso", "Nenhuma imagem aberta.", parent=self.root)
            return
        mask = self._canvas_widget.get_mask()
        out = self._current_path.parent / \
            f"{self._current_path.stem}_mascara.png"
        mask.save(out)
        self._set_status(f"Máscara salva: {out.name}")

    def remover_logo(self):
        if self._ocupado:
            return
        if self._canvas_widget.orig is None or self._current_path is None:
            messagebox.showwarning(
                "Aviso", "Abra uma imagem primeiro.", parent=self.root)
            return
        orig = self._canvas_widget.get_orig()
        mask = self._canvas_widget.get_mask()
        if orig is None or mask is None:
            return
        if not mask.getbbox():
            self._set_status("Pinte a área da logo antes de remover.")
            return

        self._ocupado = True
        self._set_status("Removendo a logo…")

        def _worker():
            try:
                removedor = self._obter_removedor()
                bgr = np.ascontiguousarray(np.asarray(orig.convert("RGB"))[:, :, ::-1])
                resultado = removedor.remover(bgr, np.asarray(mask))
                result_img = PILImage.fromarray(
                    np.ascontiguousarray(resultado[:, :, ::-1]))
                self._last_result = result_img
                self.root.after(0, lambda: self._ao_remover(result_img))
            except Exception as e:
                self.root.after(0, lambda erro=str(e): self._erro_ao_remover(erro))

        threading.Thread(target=_worker, daemon=True).start()

    def _ao_remover(self, result_img: PILImage.Image):
        self._ocupado = False
        self._set_status("Pronto.")
        dlg = SaveResultDialog(self.root, result_img, self._current_path, self.tema)
        if dlg.choice:
            action, path = dlg.choice
            if action == "discard":
                self._set_status("Resultado descartado.")
            elif path:
                self._set_status(f"Salvo: {path.name}")
                if action == "overwrite" and self._current_path:
                    self._open_image(self._current_path)

    def _erro_ao_remover(self, msg: str):
        self._ocupado = False
        self._set_status("Não foi possível remover a logo.")
        messagebox.showerror("Erro", msg, parent=self.root)


_REMOVEDOR = None


def _removedor_padrao():
    global _REMOVEDOR
    if _REMOVEDOR is None:
        from utils.removedor_logo import RemovedorLogo

        _REMOVEDOR = RemovedorLogo()
    return _REMOVEDOR


def main():
    parser = argparse.ArgumentParser(description="Pinte a logo e remova")
    parser.add_argument(
        "folder",
        nargs="?",
        default=".",
        help="Pasta com as imagens (padrão: pasta atual)",
    )
    args = parser.parse_args()

    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        print(f"Erro: '{folder}' não é uma pasta.", file=sys.stderr)
        sys.exit(1)

    root = tk.Tk()
    root.geometry("1280x800")
    LogoPainterApp(root, folder=str(folder))
    root.mainloop()


if __name__ == "__main__":
    main()
