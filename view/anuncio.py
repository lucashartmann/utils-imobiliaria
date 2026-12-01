import re
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

from model.modelo import Modelo

MENSAGEM = """
Gerar um TEXTO anúncio com titulo e descricao com base nas imagens.

Ser profissional, não usar emojis e não falar tanto sobre valores.

Respeite esse formato:

Titulo: "titulo do anuncio"

Descrição: "descrição do anuncio"

ATENÇÃO:
A imagem enviada é referente a um imóvel,
então o anúncio deve ser sobre um imóvel,
e deve ser um anúncio profissional,
focado em vender ou alugar o imóvel.
"""

_RE_RESPOSTA = re.compile(
    r"t[íi]tulo\s*:\s*(?P<titulo>.*?)\s*descri[çc][ãa]o\s*:\s*(?P<descricao>.*)",
    re.IGNORECASE | re.DOTALL,
)


def _limpar(texto: str) -> str:
    return texto.strip().strip("*").strip().strip('"“”').strip()


class AnuncioApp:

    def __init__(self, root, container=None):
        self.root = root
        self.container = container or root

        self.imagens = []
        self.thumbnails = []
        self._ocupado = False

        self.modelo_atual = Modelo()
        self.modelo_atual.modelo = None

        self.criar_interface()
        threading.Thread(target=self.verificar_modelos_imagem, daemon=True).start()

    def _ui(self, funcao, *args):
        self.root.after(0, lambda: funcao(*args))

    def verificar_modelos_imagem(self):
        modelos = self.modelo_atual.listar_nome_modelos()
        if not modelos:
            self._ui(
                self._definir_status,
                "O Ollama não foi encontrado. Instale em ollama.com e baixe um modelo "
                "com visão, como llava.",
            )
            return

        for modelo in modelos:
            self.modelo_atual.modelo = modelo
            if self.modelo_atual.suporta_imagem():
                self._ui(self._definir_status, f"Modelo: {modelo}")
                return

        self.modelo_atual.modelo = None
        self._ui(
            self._definir_status,
            "Nenhum modelo instalado no Ollama lê imagens. Baixe um, como llava.",
        )

    def criar_interface(self):
        base = ttk.Frame(self.container)
        base.pack(fill="both", expand=True)

        cabecalho = ttk.Frame(base, padding=(20, 18, 20, 0))
        cabecalho.pack(fill="x")
        ttk.Label(cabecalho, text="Anúncio", style="Titulo.TLabel").pack(anchor="w")
        ttk.Label(
            cabecalho,
            text="Escolha as fotos do imóvel e gere um título e uma descrição.",
            style="Suave.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        fotos = ttk.Frame(base, style="Card.TFrame", padding=(18, 14, 18, 16))
        fotos.pack(fill="x", padx=20, pady=(14, 0))
        topo = ttk.Frame(fotos, style="Plano.TFrame")
        topo.pack(fill="x")
        ttk.Label(topo, text="Fotos", style="CardRotulo.TLabel").pack(side="left")
        self.botao_gerar = ttk.Button(
            topo, text="Gerar anúncio", style="Accent.TButton", command=self.gerar_anuncio
        )
        self.botao_gerar.pack(side="right")
        ttk.Button(topo, text="Selecionar fotos", command=self.selecionar_imagens).pack(
            side="right", padx=(0, 8)
        )

        self.frame_imagens = ttk.Frame(fotos, style="Plano.TFrame", height=96)
        self.frame_imagens.pack(fill="x", pady=(12, 0))
        self.vazio = ttk.Label(
            self.frame_imagens, text="Nenhuma foto selecionada.", style="CardSuave.TLabel"
        )
        self.vazio.pack(anchor="w", pady=8)

        self.status = tk.StringVar(value="Procurando modelos do Ollama…")
        ttk.Label(base, textvariable=self.status, style="Suave.TLabel").pack(
            fill="x", padx=20, pady=(12, 0)
        )

        texto = ttk.Frame(base, padding=(20, 12, 20, 20))
        texto.pack(fill="both", expand=True)

        ttk.Label(texto, text="Título", style="Rotulo.TLabel").pack(anchor="w", pady=(0, 4))
        self.entry_titulo = ttk.Entry(texto)
        self.entry_titulo.pack(fill="x")

        linha = ttk.Frame(texto)
        linha.pack(fill="x", pady=(14, 4))
        ttk.Label(linha, text="Descrição", style="Rotulo.TLabel").pack(side="left")
        ttk.Button(linha, text="Copiar tudo", style="Plano.TButton", command=self.copiar).pack(
            side="right"
        )

        moldura = ttk.Frame(texto, style="Card.TFrame", padding=1)
        moldura.pack(fill="both", expand=True)
        barra = ttk.Scrollbar(moldura, orient="vertical")
        barra.pack(side="right", fill="y")
        self.text_area = tk.Text(
            moldura,
            wrap="word",
            bd=0,
            highlightthickness=0,
            padx=12,
            pady=10,
            spacing2=3,
            yscrollcommand=barra.set,
        )
        self.text_area.pack(fill="both", expand=True)
        barra.config(command=self.text_area.yview)

    def _definir_status(self, texto):
        self.status.set(texto)

    def selecionar_imagens(self):
        arquivos = filedialog.askopenfilenames(
            title="Selecionar fotos",
            filetypes=[("Imagens", "*.png *.jpg *.jpeg *.webp *.bmp")],
        )
        if not arquivos:
            return

        self.imagens = list(arquivos)

        for widget in self.frame_imagens.winfo_children():
            widget.destroy()
        self.thumbnails.clear()

        for caminho in self.imagens:
            try:
                with Image.open(caminho) as img:
                    img.draft("RGB", (120, 90))
                    img = img.convert("RGB")
                    img.thumbnail((120, 90))
                    foto = ImageTk.PhotoImage(img)
                self.thumbnails.append(foto)
                ttk.Label(self.frame_imagens, image=foto, style="Card.TLabel").pack(
                    side="left", padx=(0, 8)
                )
            except Exception as e:
                print(e)

        quantidade = len(self.imagens)
        self._definir_status(f"{quantidade} foto{'s' if quantidade > 1 else ''} selecionada{'s' if quantidade > 1 else ''}.")

    def copiar(self):
        titulo = self.entry_titulo.get().strip()
        descricao = self.text_area.get("1.0", "end").strip()
        self.root.clipboard_clear()
        self.root.clipboard_append(f"{titulo}\n\n{descricao}".strip())
        self._definir_status("Copiado.")

    def gerar_anuncio(self):
        if self._ocupado:
            return
        if not self.imagens:
            self._definir_status("Selecione ao menos uma foto.")
            return
        if not self.modelo_atual.modelo:
            self._definir_status("Nenhum modelo com visão disponível no Ollama.")
            return

        self._ocupado = True
        self.botao_gerar.configure(state="disabled")
        self._definir_status("Gerando o anúncio…")
        threading.Thread(target=self._gerar, args=(list(self.imagens),), daemon=True).start()

    def _gerar(self, imagens):
        try:
            resposta = self.modelo_atual.enviar_mensagem(mensagem=MENSAGEM, imagens=imagens)
            self._ui(self._mostrar_resposta, str(resposta or ""))
        except Exception as e:
            self._ui(self._finalizar, f"Erro: {e}")

    def _mostrar_resposta(self, resposta):
        encontrado = _RE_RESPOSTA.search(resposta)
        self.entry_titulo.delete(0, tk.END)
        self.text_area.delete("1.0", tk.END)
        if encontrado:
            self.entry_titulo.insert(0, _limpar(encontrado.group("titulo")))
            self.text_area.insert("1.0", _limpar(encontrado.group("descricao")))
            self._finalizar("Anúncio gerado.")
        else:
            self.text_area.insert("1.0", resposta.strip())
            self._finalizar("Anúncio gerado, mas sem o formato esperado. Revise o texto.")

    def _finalizar(self, texto):
        self._ocupado = False
        self.botao_gerar.configure(state="normal")
        self._definir_status(texto)


if __name__ == "__main__":
    root = tk.Tk()
    root.geometry("1000x700")
    AnuncioApp(root)
    root.mainloop()
