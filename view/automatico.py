"""'Automático' tab: listing link in, photos without logos out.

Pipeline (worker thread): download the listing photos, detect the logos by
comparing the photos with each other, erase them with LaMa and save the
results under Destino/<pasta>.
"""

from __future__ import annotations

import os
import re
import shutil
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional
from urllib.parse import urlparse

from PIL import Image, ImageTk

EXTENSOES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def _ordem_natural(caminho: str):
    nome = os.path.basename(caminho).lower()
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", nome)]


def nome_da_pasta_para(url: str) -> str:
    """Builds a short, filesystem-safe folder name out of a listing URL."""
    partes = urlparse(url)
    site = partes.netloc.lower().removeprefix("www.").split(".")[0]
    segmentos = [s for s in partes.path.split("/") if s]
    codigo = ""
    for segmento in reversed(segmentos):
        numeros = re.findall(r"\d{3,}", segmento)
        if numeros:
            codigo = numeros[-1]
            break
    if not codigo and segmentos:
        codigo = segmentos[-1]
    nome = re.sub(r"[^a-z0-9]+", "-", f"{site}-{codigo}".lower()).strip("-")
    return nome[:60] or "anuncio"


class AbaAutomatico(ttk.Frame):
    def __init__(self, parent, app, tema):
        super().__init__(parent)
        self.app = app
        self.tema = tema
        self.root = app.root

        self._ocupado = False
        self._cancelar = threading.Event()
        self._removedor = None
        self._itens: dict[str, str] = {}  # source path -> tree item
        self._saidas: dict[str, str] = {}  # source path -> result path
        self._mascaras: dict = {}  # source path -> mask (numpy) or None
        self._miniaturas: dict[str, ImageTk.PhotoImage] = {}
        self._previas: list[ImageTk.PhotoImage] = []
        self._pasta_destino: Optional[str] = None
        self._redesenho = None

        self._montar()
        self.tema.ao_mudar(self._ao_mudar_tema)
        self._ao_mudar_tema()

    # --------------------------------------------------------------------- UI
    def _montar(self):
        estilo = ttk.Style(self)
        estilo.configure("Auto.Treeview", rowheight=58)

        cartao = ttk.Frame(self, style="Card.TFrame", padding=(16, 14))
        cartao.pack(fill="x", padx=12, pady=(12, 8))
        cartao.columnconfigure(1, weight=1)

        ttk.Label(cartao, text="Remoção automática de logo", style="Secao.TLabel").grid(
            row=0, column=0, columnspan=4, sticky="w"
        )
        ttk.Label(
            cartao,
            text="Cole o link do anúncio: as fotos são baixadas, a logo é localizada "
            "em cada uma e removida.",
            style="CardSuave.TLabel",
        ).grid(row=1, column=0, columnspan=4, sticky="w", pady=(2, 10))

        ttk.Label(cartao, text="Link do anúncio", style="Card.TLabel").grid(
            row=2, column=0, sticky="w", padx=(0, 10)
        )
        self.entrada_link = ttk.Entry(cartao)
        self.entrada_link.grid(row=2, column=1, columnspan=2, sticky="ew")
        self.entrada_link.bind("<Return>", lambda e: self._iniciar_por_link())
        self.botao_processar = ttk.Button(
            cartao, text="Processar", style="Accent.TButton", command=self._iniciar_por_link
        )
        self.botao_processar.grid(row=2, column=3, sticky="ew", padx=(10, 0))

        ttk.Label(cartao, text="Nome da pasta", style="Card.TLabel").grid(
            row=3, column=0, sticky="w", padx=(0, 10), pady=(8, 0)
        )
        self.entrada_pasta = ttk.Entry(cartao, width=32)
        self.entrada_pasta.grid(row=3, column=1, sticky="w", pady=(8, 0))
        ttk.Label(
            cartao, text="opcional — por padrão vem do link", style="CardSuave.TLabel"
        ).grid(row=3, column=2, sticky="w", padx=(10, 0), pady=(8, 0))

        acoes = ttk.Frame(cartao, style="Card.TFrame")
        acoes.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(12, 0))
        self.botao_pasta = ttk.Button(
            acoes, text="Usar pasta já baixada…", command=self._iniciar_por_pasta
        )
        self.botao_pasta.pack(side="left")
        self.botao_cancelar = ttk.Button(
            acoes, text="Cancelar", command=self._pedir_cancelamento, state="disabled"
        )
        self.botao_cancelar.pack(side="left", padx=(8, 0))
        self.botao_destino = ttk.Button(
            acoes, text="Abrir pasta de destino", command=self._abrir_destino
        )
        self.botao_destino.pack(side="right")

        andamento = ttk.Frame(self)
        andamento.pack(fill="x", padx=12, pady=(0, 8))
        self.status = tk.StringVar(value="Pronto.")
        ttk.Label(andamento, textvariable=self.status, style="Suave.TLabel").pack(
            fill="x", anchor="w"
        )
        self.progresso = ttk.Progressbar(andamento, maximum=100)
        self.progresso.pack(fill="x", pady=(4, 0))

        corpo = ttk.PanedWindow(self, orient="horizontal")
        corpo.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        lista = ttk.Frame(corpo)
        corpo.add(lista, weight=1)
        barra = ttk.Scrollbar(lista, orient="vertical")
        barra.pack(side="right", fill="y")
        self.arvore = ttk.Treeview(
            lista,
            columns=("situacao",),
            style="Auto.Treeview",
            selectmode="browse",
            yscrollcommand=barra.set,
        )
        self.arvore.heading("#0", text="Foto", anchor="w")
        self.arvore.heading("situacao", text="Situação", anchor="w")
        self.arvore.column("#0", width=190, minwidth=150, stretch=True)
        self.arvore.column("situacao", width=170, minwidth=120, stretch=True)
        self.arvore.pack(fill="both", expand=True)
        barra.config(command=self.arvore.yview)
        self.arvore.bind("<<TreeviewSelect>>", lambda e: self._desenhar_previa())

        previa = ttk.Frame(corpo)
        corpo.add(previa, weight=3)
        topo = ttk.Frame(previa)
        topo.pack(fill="x", padx=(10, 0))
        self.ver_mascara = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            topo,
            text="Destacar área detectada",
            variable=self.ver_mascara,
            command=self._desenhar_previa,
        ).pack(side="right")
        self.titulo_previa = ttk.Label(topo, text="", style="Suave.TLabel")
        self.titulo_previa.pack(side="left")

        self.tela = tk.Canvas(previa, highlightthickness=1, bd=0)
        self.tela.pack(fill="both", expand=True, padx=(10, 0), pady=(6, 0))
        self.tela.bind("<Configure>", lambda e: self._agendar_redesenho())

    def _ao_mudar_tema(self):
        c = self.tema.cores
        self.tela.configure(bg=c["tela"], highlightbackground=c["borda"])
        self.arvore.tag_configure("ok", foreground=c["sucesso"])
        self.arvore.tag_configure("neutro", foreground=c["texto_suave"])
        self.arvore.tag_configure("aviso", foreground=c["aviso"])
        self.arvore.tag_configure("erro", foreground=c["erro"])
        self._desenhar_previa()

    # ----------------------------------------------------------------- start
    def _iniciar_por_link(self):
        if self._ocupado:
            return
        url = self.entrada_link.get().strip()
        if not re.match(r"^https?://", url):
            messagebox.showwarning("Aviso", "Cole o link completo do anúncio (https://…).")
            return

        nome = self.entrada_pasta.get().strip() or nome_da_pasta_para(url)
        nome = re.sub(r'[<>:"/\\|?*]+', "-", nome).strip(" .-") or "anuncio"
        origem = os.path.join(self.app.imagens_path, nome)
        if os.path.isdir(origem) and any(Path(origem).iterdir()):
            if not messagebox.askyesno(
                "Pasta já existe",
                f"A pasta “{nome}” já tem arquivos.\n\n"
                "Baixar de novo por cima? (Não = escolher outro nome)",
            ):
                return
        self._comecar(nome, url=url)

    def _iniciar_por_pasta(self):
        if self._ocupado:
            return
        pasta = filedialog.askdirectory(
            title="Pasta com as fotos do anúncio", initialdir=self.app.imagens_path
        )
        if not pasta:
            return
        try:
            nome = str(Path(pasta).resolve().relative_to(Path(self.app.imagens_path).resolve()))
        except ValueError:
            nome = Path(pasta).name
        if nome in ("", "."):
            nome = "avulsas"
        self._comecar(nome, pasta_origem=pasta)

    def _comecar(self, nome: str, url: str = "", pasta_origem: str = ""):
        self._ocupado = True
        self._cancelar.clear()
        self._itens.clear()
        self._saidas.clear()
        self._mascaras.clear()
        self._miniaturas.clear()
        self.arvore.delete(*self.arvore.get_children())
        self._pasta_destino = os.path.join(self.app.destino_path, nome)
        self._desenhar_previa()

        self.botao_processar.configure(state="disabled")
        self.botao_pasta.configure(state="disabled")
        self.botao_cancelar.configure(state="normal")

        threading.Thread(
            target=self._executar, args=(nome, url, pasta_origem), daemon=True
        ).start()

    def _pedir_cancelamento(self):
        self._cancelar.set()
        self._definir_status("Cancelando…")

    def _abrir_destino(self):
        pasta = self._pasta_destino
        if not pasta or not os.path.isdir(pasta):
            pasta = self.app.destino_path
        os.startfile(pasta)

    # ---------------------------------------------------------------- worker
    def _ui(self, funcao, *args):
        self.root.after(0, lambda: funcao(*args))

    def _definir_status(self, texto: str):
        self._ui(self.status.set, texto)

    def _definir_progresso(self, valor: float, maximo: float):
        def aplicar():
            self.progresso.stop()
            self.progresso.configure(mode="determinate", maximum=max(1, maximo), value=valor)

        self._ui(aplicar)

    def _executar(self, nome: str, url: str, pasta_origem: str):
        resumo = ""
        try:
            origem = pasta_origem or os.path.join(self.app.imagens_path, nome)

            if url:
                self._definir_status(
                    "Etapa 1 de 3 — baixando as fotos do anúncio… (se abrir um navegador "
                    "pedindo verificação, conclua nele)"
                )
                self._ui(lambda: (self.progresso.configure(mode="indeterminate"), self.progresso.start(12)))
                terminou = threading.Event()
                self.app.extracao(url, pasta=nome, ao_terminar=terminou.set)
                while not terminou.wait(0.2):
                    if self._cancelar.is_set():
                        break  # the download itself cannot be interrupted

            if self._cancelar.is_set():
                resumo = "Cancelado."
                return

            fotos = (
                sorted(
                    (
                        str(p)
                        for p in Path(origem).iterdir()
                        if p.is_file() and p.suffix.lower() in EXTENSOES
                    ),
                    key=_ordem_natural,
                )
                if os.path.isdir(origem)
                else []
            )
            if not fotos:
                resumo = (
                    "Nenhuma foto foi baixada — o site pode não ser suportado ou o link "
                    "está incorreto."
                    if url
                    else "A pasta escolhida não tem fotos."
                )
                return

            self._ui(self._listar_fotos, fotos)

            self._definir_status(f"Etapa 2 de 3 — procurando a logo em {len(fotos)} fotos…")
            from utils.detector_logo import detectar_logos, ler_imagem

            deteccoes = detectar_logos(
                fotos,
                ao_progresso=self._definir_progresso,
                cancelado=self._cancelar.is_set,
                pasta_biblioteca=os.path.join(self.app.home, "Logos"),
            )
            if self._cancelar.is_set():
                resumo = "Cancelado."
                return

            for foto in fotos:
                self._mascaras[foto] = deteccoes[foto].mascara
            com_logo = [f for f in fotos if deteccoes[f].mascara is not None]

            removedor = None
            if com_logo:
                self._definir_status("Etapa 3 de 3 — carregando o modelo de remoção…")
                self._ui(lambda: (self.progresso.configure(mode="indeterminate"), self.progresso.start(12)))
                from utils.removedor_logo import RemovedorLogo

                if self._removedor is None:
                    self._removedor = RemovedorLogo()
                removedor = self._removedor
                removedor.carregar()

            from utils.removedor_logo import extensao_de_saida, salvar_imagem

            destino = self._pasta_destino
            os.makedirs(destino, exist_ok=True)
            removidas = sem_logo = falhas = 0

            for i, foto in enumerate(fotos):
                if self._cancelar.is_set():
                    resumo = f"Cancelado — {i} de {len(fotos)} fotos processadas."
                    return
                self._definir_status(
                    f"Etapa 3 de 3 — removendo a logo ({i + 1} de {len(fotos)})…"
                )
                self._definir_progresso(i, len(fotos))
                deteccao = deteccoes[foto]
                saida = os.path.join(
                    destino, Path(foto).stem + extensao_de_saida(foto)
                )
                try:
                    if deteccao.erro:
                        raise OSError(deteccao.erro)
                    if deteccao.mascara is None:
                        shutil.copy2(foto, saida)
                        sem_logo += 1
                        self._ui(self._marcar, foto, saida, "Nenhuma logo encontrada", "aviso")
                    else:
                        resultado = removedor.remover(ler_imagem(foto), deteccao.mascara)
                        salvar_imagem(saida, resultado)
                        removidas += 1
                        texto = (
                            "Logo removida"
                            if deteccao.logos == 1
                            else f"{deteccao.logos} logos removidas"
                        )
                        self._ui(self._marcar, foto, saida, texto, "ok")
                except Exception as erro:
                    falhas += 1
                    self._ui(self._marcar, foto, "", f"Erro: {erro}", "erro")

            self._definir_progresso(len(fotos), len(fotos))
            partes = [f"{removidas} com logo removida"]
            if sem_logo:
                partes.append(f"{sem_logo} sem logo encontrada (copiadas como estavam)")
            if falhas:
                partes.append(f"{falhas} com erro")
            resumo = f"Concluído: {', '.join(partes)}. Salvas em Destino\\{nome}"
            if removedor is not None:
                resumo += f" · {removedor.motor}"
                if removedor.aviso:
                    resumo += f" · {removedor.aviso}"
        except Exception as erro:
            resumo = f"Erro: {erro}"
        finally:
            self._ui(self._finalizar, resumo)

    # ------------------------------------------------------- UI from worker
    def _miniatura(self, caminho: str) -> Optional[ImageTk.PhotoImage]:
        try:
            with Image.open(caminho) as img:
                img = img.convert("RGB")
                img.thumbnail((72, 50))
                return ImageTk.PhotoImage(img)
        except Exception:
            return None

    def _listar_fotos(self, fotos: list[str]):
        for foto in fotos:
            mini = self._miniatura(foto)
            opcoes = {"image": mini} if mini else {}
            if mini:
                self._miniaturas[foto] = mini
            self._itens[foto] = self.arvore.insert(
                "",
                "end",
                text="  " + os.path.basename(foto),
                values=("Na fila",),
                tags=("neutro",),
                **opcoes,
            )

    def _marcar(self, foto: str, saida: str, texto: str, tag: str):
        item = self._itens.get(foto)
        if not item or not self.arvore.exists(item):
            return
        if saida:
            self._saidas[foto] = saida
        self.arvore.item(item, values=(texto,), tags=(tag,))
        self.arvore.see(item)
        if not self.arvore.selection() or tag == "ok":
            self.arvore.selection_set(item)

    def _finalizar(self, resumo: str):
        self._ocupado = False
        self.progresso.stop()
        self.progresso.configure(mode="determinate")
        if not resumo.startswith("Concluído"):
            self.progresso.configure(value=0)
        self.status.set(resumo or "Pronto.")
        self.botao_processar.configure(state="normal")
        self.botao_pasta.configure(state="normal")
        self.botao_cancelar.configure(state="disabled")
        try:
            self.app.carregar_imagens()
            self.app.carregar_destino()
        except Exception:
            pass

    # --------------------------------------------------------------- preview
    def _agendar_redesenho(self):
        if self._redesenho is not None:
            self.after_cancel(self._redesenho)
        self._redesenho = self.after(60, self._desenhar_previa)

    def _foto_selecionada(self) -> Optional[str]:
        selecao = self.arvore.selection()
        if not selecao:
            return None
        for foto, item in self._itens.items():
            if item == selecao[0]:
                return foto
        return None

    def _desenhar_previa(self):
        self._redesenho = None
        tela = self.tela
        tela.delete("all")
        self._previas.clear()
        c = self.tema.cores
        largura, altura = tela.winfo_width(), tela.winfo_height()
        foto = self._foto_selecionada()

        if not foto:
            self.titulo_previa.configure(text="")
            tela.create_text(
                largura // 2,
                altura // 2,
                text="As fotos aparecem aqui, antes e depois.",
                fill=c["texto_suave"],
                font=("Segoe UI", 11),
            )
            return

        self.titulo_previa.configure(text=os.path.basename(foto))
        saida = self._saidas.get(foto)
        margem, vao, rotulo = 14, 14, 24
        largura_painel = max(40, (largura - 2 * margem - vao) // 2)
        altura_painel = max(40, altura - 2 * margem - rotulo)

        paineis = [("Antes", foto, True), ("Depois", saida, False)]
        for indice, (titulo, caminho, original) in enumerate(paineis):
            x0 = margem + indice * (largura_painel + vao)
            tela.create_text(
                x0,
                margem,
                text=titulo.upper(),
                anchor="nw",
                fill=c["texto_suave"],
                font=("Segoe UI Semibold", 9),
            )
            centro_x = x0 + largura_painel // 2
            centro_y = margem + rotulo + altura_painel // 2
            imagem = self._carregar_previa(
                caminho, largura_painel, altura_painel, foto if original else None
            )
            if imagem is None:
                tela.create_text(
                    centro_x,
                    centro_y,
                    text="Aguardando…" if not original else "Não foi possível abrir",
                    fill=c["texto_suave"],
                    font=("Segoe UI", 10),
                )
                continue
            self._previas.append(imagem)
            tela.create_image(centro_x, centro_y, image=imagem)

    def _carregar_previa(self, caminho, largura, altura, foto_da_mascara):
        if not caminho or not os.path.exists(caminho):
            return None
        try:
            with Image.open(caminho) as img:
                img = img.convert("RGB")
                mascara = self._mascaras.get(foto_da_mascara) if foto_da_mascara else None
                if mascara is not None and self.ver_mascara.get():
                    marca = Image.fromarray(mascara).convert("L")
                    if marca.size == img.size:
                        vermelho = Image.new("RGB", img.size, (235, 40, 40))
                        img = Image.composite(
                            Image.blend(img, vermelho, 0.6), img, marca
                        )
                img.thumbnail((largura, altura), Image.LANCZOS)
                return ImageTk.PhotoImage(img)
        except Exception:
            return None
