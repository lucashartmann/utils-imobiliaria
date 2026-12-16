import json
import os
import re
import shutil
import threading
import tkinter as tk
import tkinter.font as tkfont
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Optional
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from PIL import Image, ImageTk

# requests, bs4 and the site extractors that depend on them are imported where
# they are used: they cost ~0.3 s at startup and are only needed to download.
from utils.navegador import USER_AGENT, obter_html_renderizado
from utils.selecionar_arquivos import selecionar_arquivos
from view.automatico import AbaAutomatico
from view import icones
from view.tema import Tema, caminho_config

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif")
EXT_POR_TIPO = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
ACCEPT_IMAGEM = "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
DOWNLOADS_SIMULTANEOS = 8
NOME_APP = "Imob"

_RE_EXT_IMAGEM = re.compile(r"\.(?:jpg|jpeg|png|webp)(?:\?|$)", re.IGNORECASE)


def _resposta_imagem(resp, tipo):
    return resp.ok and tipo.startswith("image/")


def _resposta_200(resp, tipo):
    return resp.status_code == 200


def _resposta_tipo_conhecido(resp, tipo):
    return resp.ok and tipo in EXT_POR_TIPO


def _ext_pelo_tipo(url, tipo):
    return EXT_POR_TIPO.get(tipo, ".jpg")


def _ext_pela_url(url, tipo):
    return os.path.splitext(url)[1] or ".jpg"


def _sem_repetir(urls):
    return list(dict.fromkeys(urls))


def _absoluta(url_imagem: str, pagina_url: str) -> str:
    if url_imagem.startswith("//"):
        return "https:" + url_imagem
    if url_imagem.startswith("/"):
        return urljoin(pagina_url, url_imagem)
    return url_imagem


def extrair_imagens_auxiliadora(html: str, pagina_url: str):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    candidatos = {}
    imovel_match = re.search(r"/imovel/venda/(\d+)/", pagina_url)
    imovel_id = imovel_match.group(1) if imovel_match else None

    def normalizar(url_imagem: str):
        if not url_imagem:
            return None
        url_imagem = unescape(url_imagem.strip().replace("\\/", "/")).rstrip("\\")
        if imovel_id and imovel_id not in url_imagem:
            return None
        if "/thumbnail/" in url_imagem.lower():
            return None
        url_imagem = _absoluta(url_imagem, pagina_url)
        parsed = urlparse(url_imagem)
        if parsed.path.endswith(("/_next/image", "/_next/image/")):
            original = parse_qs(parsed.query).get("url", [None])[0]
            if original:
                url_imagem = _absoluta(unquote(original), pagina_url)
        return url_imagem

    def adicionar(url_imagem: str, largura_srcset: int = 0):
        url_imagem = normalizar(url_imagem)
        if not url_imagem:
            return
        caminho = urlparse(url_imagem).path
        if not caminho.lower().endswith(IMAGE_EXTENSIONS):
            return
        match_largura = re.search(r"/thumb/(\d+)/", caminho, flags=re.IGNORECASE)
        largura = int(match_largura.group(1)) if match_largura else largura_srcset
        chave = re.sub(r"/thumb/\d+/", "/thumb/", caminho, flags=re.IGNORECASE)
        atual = candidatos.get(chave)
        if atual is None or largura > atual[0]:
            candidatos[chave] = (largura, url_imagem)

    for img in soup.find_all("img"):
        for attr in ("src", "data-src", "data-lazy", "data-original"):
            adicionar(img.get(attr))
        srcset = img.get("srcset")
        if srcset:
            for parte in srcset.split(","):
                pedacos = parte.strip().split()
                if not pedacos:
                    continue
                largura = 0
                if len(pedacos) > 1:
                    match_largura = re.fullmatch(r"(\d+)w", pedacos[1])
                    if match_largura:
                        largura = int(match_largura.group(1))
                adicionar(pedacos[0], largura)

    for padrao in (
        r'https?://www\.auxiliadorapredial\.com\.br/_next/image\?url=[^"\'\\]+',
        r'https?://img\.auxiliadorapredial\.com\.br/thumb/1920/[^"\'\\]+',
        r'https?://gestor\.auxiliadorapredial\.com\.br/rest/image/[^"\'<>\s\\]+?\.(?:jpe?g|png|webp)(?:\?[^"\'<>\s\\]*)?',
    ):
        for match in re.findall(padrao, html, flags=re.IGNORECASE):
            adicionar(match)

    return [url for _, url in candidatos.values()]


def extrair_imagens_lopes(html: str, pagina_url: str):
    imovel_match = re.search(r"/imovel/(REO\d+)/", pagina_url, flags=re.IGNORECASE)
    if not imovel_match:
        return []
    padrao = re.compile(
        rf"https?://betaimages\.lopes\.com\.br/realestate/med/"
        rf"{re.escape(imovel_match.group(1))}/[^\"'<>\s\\]+?\.(?:jpe?g|png|webp)"
        rf"(?:\?[^\"'<>\s\\]*)?",
        flags=re.IGNORECASE,
    )
    return _sem_repetir(unescape(u).replace("\\/", "/") for u in padrao.findall(html))


def extrair_imagens_connectlar(html: str, pagina_url: str):
    imovel_match = re.search(r"/imovel/(\d+)/", pagina_url)
    if not imovel_match:
        return []
    html = html.replace("\\u002F", "/").replace("\\/", "/")
    padrao = re.compile(
        rf"(https?://storage\.agil\.net/cdn/agil/\d+/property/{imovel_match.group(1)}/)"
        rf"[a-z]+/([0-9a-f]+\.(?:jpe?g|png|webp))",
        flags=re.IGNORECASE,
    )
    imagens = {}
    for base, arquivo in padrao.findall(html):
        imagens.setdefault(arquivo, f"{base}big/{arquivo}")
    return list(imagens.values())


def extrair_imagens_vivareal(html: str, url: str):
    padrao = r"https?:\\?/\\?/resizedimgs\.vivareal\.com" r'\\?/img/vr-listing/[^"\'<>\s]+'
    imagens_por_hash = {}

    for src in re.findall(padrao, html, re.IGNORECASE):
        src = unquote(
            src.replace("\\/", "/").replace("\\u0026", "&").replace("&amp;", "&")
        ).rstrip("\\\"'")
        if not _RE_EXT_IMAGEM.search(src):
            continue
        match = re.search(r"/img/vr-listing/([a-f0-9]{32})/", src, re.IGNORECASE)
        if match:
            imagens_por_hash.setdefault(match.group(1), {})[src] = None

    imagens = []
    for urls in imagens_por_hash.values():
        melhor_url = None
        melhor_area = -1
        for src in urls:
            match = re.search(r"dimension=(\d+)x(\d+)", src, re.IGNORECASE)
            if match:
                largura, altura = int(match.group(1)), int(match.group(2))
                if largura <= 200 and altura <= 200:
                    continue
                if largura * altura > melhor_area:
                    melhor_area = largura * altura
                    melhor_url = src
            elif melhor_url is None:
                melhor_url = src
        if melhor_url:
            imagens.append(melhor_url)

    return imagens


def extrair_imagens_creditoreal(html: str, url: str):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    imagens = []

    def normalizar(src: str) -> str:
        return _absoluta(src.strip().replace("\\/", "/"), url)

    def valida(src: str) -> bool:
        src_lower = src.lower()
        if not any(ext in src_lower for ext in (".jpg", ".jpeg", ".png", ".webp")):
            return False
        if "storage.googleapis.com/snapproperty_imgs/creditoreal/" in src_lower:
            return True
        return any(k in src_lower for k in ("imovel", "galeria", "foto"))

    def adicionar(src: str):
        if not src:
            return
        src = normalizar(src)
        if valida(src) and src not in imagens:
            imagens.append(src)

    def extrair_base(src: str):
        nome = os.path.basename(src.split("?", 1)[0])
        match = re.match(
            r"^(?P<base>.+?)(?:_(?P<tamanho>\d+))?\.(?:jpe?g|png|webp)$",
            nome,
            flags=re.IGNORECASE,
        )
        if not match:
            return nome, 0
        return match.group("base"), int(match.group("tamanho") or 0)

    script = soup.find("script", id="__NEXT_DATA__")
    if script and script.string:
        try:
            dados = json.loads(script.string)
            imgs = (
                dados.get("props", {})
                .get("pageProps", {})
                .get("imovel", {})
                .get("images", [])
            )
            urls = []
            for item in imgs:
                if isinstance(item, dict):
                    urls.extend(normalizar(item[k]) for k in ("src", "url", "imageUrl") if item.get(k))
                elif isinstance(item, str):
                    urls.append(normalizar(item))

            melhores = {}
            for u in urls:
                if valida(u):
                    base, tamanho = extrair_base(u)
                    atual = melhores.get(base)
                    if atual is None or tamanho > atual[0]:
                        melhores[base] = (tamanho, u)
            if melhores:
                return [v[1] for v in melhores.values()]
        except Exception:
            pass

    for img in soup.select('[aria-label="Zoom na imagem"] img'):
        adicionar(img.get("src"))
        adicionar(img.get("data-src"))

    for img in soup.find_all("img"):
        for attr in ("src", "data-src", "data-lazy", "data-original"):
            adicionar(img.get(attr))
        if img.get("srcset"):
            for parte in img.get("srcset").split(","):
                adicionar(parte.strip().split(" ")[0])

    if len(imagens) < 3:
        padrao = r'https?://storage\.googleapis\.com/snapproperty_imgs/creditoreal/[^"\s>]+?\.(?:jpe?g|png|webp)(?:\?[^"\s>]*)?'
        imagens.extend(re.findall(padrao, html, flags=re.IGNORECASE))

    return imagens


def extrair_imagens_veronez(html: str, url: str):
    if not re.search(r"/imovel/(\d+)/", url):
        print("ID do imóvel não encontrado")
        return []
    return _sem_repetir(
        re.findall(
            r"https://www\.veronezimoveis\.com\.br/media/imoveis/[^\"'\s>]+?\.(?:jpe?g|png|webp)",
            html,
            flags=re.IGNORECASE,
        )
    )


def extrair_imagens_guarida(html: str, url: str):
    imovel_id_match = re.search(r"/(\d+)(?:\?|$)", url)
    if not imovel_id_match:
        print("ID do imóvel não encontrado")
        return []
    imovel_id = imovel_id_match.group(1)
    imagens_brutas = re.findall(
        rf"https:(?:\\/|/)(?:\\/|/)cdn\.imoview\.com\.br(?:\\/|/)guarida(?:\\/|/)Imoveis(?:\\/|/){imovel_id}(?:\\/|/)[^\"'\s]+?\.(?:jpe?g|png|webp)(?:\?[^\"'\s]*)?",
        html,
        flags=re.IGNORECASE,
    )
    return _sem_repetir(
        img.replace("\\/", "/").replace("\\u0026", "&") for img in imagens_brutas
    )


def _foxter_url_alta_resolucao(img_url: str) -> str:
    if img_url.startswith("http"):
        if "/foxter/wm/" in img_url:
            caminho = img_url.split("/foxter/wm/", 1)[1]
            return f"https://blob.foxter.com.br/rest/image/outer/1920/1/foxter/wm/{caminho}"
        return re.sub(r"/outer/\d+/", "/outer/1920/", img_url, count=1).replace(
            "https://images.foxter.com.br", "https://blob.foxter.com.br"
        )
    return f"https://blob.foxter.com.br/rest/image/outer/1920/1/foxter/wm/{img_url.lstrip('/')}"


def extrair_imagens_foxter(html: str, url: str):
    try:
        dados_next = json.loads(
            re.search(
                r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
                html,
            ).group(1)
        )
        produto = dados_next["props"]["pageProps"]["product"]
        return [
            _foxter_url_alta_resolucao(item["etag"])
            for item in produto.get("images", {}).get("data", [])
            if item.get("etag")
        ]
    except Exception:
        brutas = _sem_repetir(re.findall(r"https://images\.foxter\.com\.br/[^\s\"']+\.jpg", html))
        return [_foxter_url_alta_resolucao(u) for u in brutas]


def obter_imagens_zimmer(url: str, headers: dict):
    import requests

    match = re.search(r"/(\d+)/", url)
    if not match:
        print("ID do imóvel não encontrado")
        return []
    api = f"https://imobiliariazimmer.com.br/Services/RealEstate/JSONP/List.aspx?mode=realty&nt=2&ri={match.group(1)}"
    data = requests.get(api, headers=headers, timeout=30).text
    return _sem_repetir(
        re.findall(r"https://inetsoft\.imobiliariazimmer\.com\.br/Fotos/[^\"]+\.jpg", data)
    )


def obter_imagens_quintoandar(url: str):
    import requests

    id_match = re.search(r"/imovel/(\d+)/", url)
    if not id_match:
        print("ID do imóvel não encontrado")
        return [], {}
    imovel_id = id_match.group(1)
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": ACCEPT_IMAGEM,
        "Referer": f"https://www.quintoandar.com.br/imovel/{imovel_id}",
        "Origin": "https://www.quintoandar.com.br",
    }
    data = requests.get(
        f"https://www.quintoandar.com.br/property/{imovel_id}/photos?variant=0",
        headers=headers,
        timeout=30,
    ).json()

    imagens = []
    for foto in data:
        if not isinstance(foto, dict):
            continue
        url_img = foto.get("url") or foto.get("imageUrl") or foto.get("src")
        if not url_img:
            continue
        if url_img.startswith("/"):
            url_img = "https://www.quintoandar.com.br" + url_img
        elif not url_img.startswith("http"):
            url_img = "https://www.quintoandar.com.br/img/" + url_img
        imagens.append(url_img)
    return _sem_repetir(imagens), headers


def obter_imagens_imovelweb(url: str, user_agent: str, headless: bool = False):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir="./perfil_navegador",
            headless=headless,
            user_agent=user_agent,
            locale="pt-BR",
            viewport={"width": 1920, "height": 1080},
        )
        page = context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            if "Just a moment" in page.title():
                print("Aguardando Cloudflare...")
                page.wait_for_function(
                    "() => !document.title.includes('Just a moment')",
                    timeout=120000,
                )
            page.wait_for_function(
                "() => document.documentElement.innerHTML"
                ".includes('imovelwebcdn.com/avisos')",
                timeout=60000,
            )
            try:
                page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass
            html = page.content()
        finally:
            context.close()

    imagens = [
        img.replace("\\/", "/").split("?")[0]
        for img in re.findall(r'"resizeUrl1200x1200":"(https:(?:\\/\\/|//)[^"]+)"', html)
    ]
    if not imagens:
        imagens = re.findall(
            r'https://[^"\']*imovelwebcdn\.com/avisos/resize/[^"\']+?/1200x1200/[^"\'/]+?\.jpe?g',
            html,
        )
    return _sem_repetir(imagens)


COR_ICONE = "#8c8c86"


def _criar_icone_pasta(size: int = 16):
    return icones.foto(icones.icone("pasta", COR_ICONE, size))


def _criar_icone_arquivo(size: int = 16):
    return icones.foto(icones.icone("arquivo", COR_ICONE, size))


class NavegadorArquivos(tk.Frame):
    def __init__(
        self,
        parent,
        raiz: str,
        extensoes=IMAGE_EXTENSIONS,
        titulo: str = "",
        multisselecao: bool = True,
    ):
        super().__init__(parent)
        self.raiz = Path(raiz).resolve()
        self.extensoes = tuple(extensoes)
        self.titulo = titulo
        self.multisselecao = multisselecao
        self._icone_pasta = _criar_icone_pasta()
        self._icone_arquivo = None
        self._thumb_tamanho = 56
        self._thumb_cache = {}
        self._file_nodes = {}
        self._drag_item = None
        self._drag_overlay = None
        self.ao_recarregar = None
        self._zoom = 1.0
        self._estilo_arvore = f"Navegador{id(self)}.Treeview"
        self._style = ttk.Style(self)
        self._aplicar_altura_linha()

        self._build_ui()
        self.recarregar()

    def _build_ui(self):
        moldura = ttk.Frame(self, style="Card.TFrame", padding=1)
        moldura.pack(fill="both", expand=True)

        self._scroll = ttk.Scrollbar(moldura, orient="vertical")
        self._scroll.pack(side="right", fill="y")

        self.tree = ttk.Treeview(
            moldura,
            show="tree",
            selectmode="extended" if self.multisselecao else "browse",
            yscrollcommand=self._scroll.set,
            style=self._estilo_arvore,
        )
        self.tree.column("#0", minwidth=120)
        self.tree.pack(fill="both", expand=True, padx=(6, 0), pady=4)
        self._scroll.config(command=self.tree.yview)
        self.tree.tag_configure("vazio", foreground=COR_ICONE)

        self.tree.bind("<<TreeviewOpen>>", self._expandir_no)
        self.tree.bind("<Double-1>", lambda e: self._abrir_item(self.tree.focus()))
        self.tree.bind("<Button-3>", self._abrir_menu_contexto)
        self.tree.bind("<ButtonPress-1>", self._iniciar_drag)
        self.tree.bind("<B1-Motion>", self._arrastar_item)
        self.tree.bind("<ButtonRelease-1>", self._soltar_item)
        self.tree.bind("<Control-MouseWheel>", self._zoom_miniaturas)

    def _zoom_miniaturas(self, event):
        passo = 16 if event.delta > 0 else -16
        self._set_thumb_size(self._thumb_tamanho + passo)
        return "break"

    def _aplicar_altura_linha(self):
        altura = max(18, int(round((self._thumb_tamanho + 12) * self._zoom)))
        self._style.configure(self._estilo_arvore, rowheight=altura)

    def recarregar(self):
        self.tree.delete(*self.tree.get_children())
        self._file_nodes.clear()
        if self.raiz.exists():
            self._tree_adicionar_filhos("", self.raiz)
        if not self.tree.get_children():
            self.tree.insert(
                "", "end", text="Nada aqui ainda", values=(str(self.raiz), "vazio"), tags=("vazio",)
            )
        if self.ao_recarregar is not None:
            self.ao_recarregar(self.contar_imagens())

    def contar_imagens(self) -> int:
        total = 0
        for _, _, nomes in os.walk(self.raiz):
            total += sum(1 for n in nomes if n.lower().endswith(self.extensoes))
        return total

    def _tree_adicionar_filhos(self, parent, pasta: Path):
        try:
            with os.scandir(pasta) as it:
                filhos = sorted(
                    (e for e in it), key=lambda e: (not e.is_dir(), e.name.lower())
                )
        except Exception:
            return

        for filho in filhos:
            caminho = os.path.join(pasta, filho.name)
            try:
                if filho.is_dir():
                    no = self.tree.insert(
                        parent,
                        "end",
                        text="  " + filho.name,
                        image=self._icone_pasta,
                        open=False,
                        values=(caminho, "dir"),
                    )
                    self.tree.insert(no, "end", text="...", values=(caminho, "placeholder"))
                elif os.path.splitext(filho.name)[1].lower() in self.extensoes:
                    no = self.tree.insert(
                        parent,
                        "end",
                        text="  " + filho.name,
                        image=self._carregar_miniatura(caminho, filho.stat().st_mtime_ns),
                        values=(caminho, "file"),
                    )
                    self._file_nodes[os.path.normcase(caminho)] = no
            except OSError:
                continue

    def _set_thumb_size(self, tamanho: int):
        tamanho = max(24, min(160, int(tamanho)))
        if tamanho == self._thumb_tamanho:
            return
        self._thumb_tamanho = tamanho
        self._thumb_cache.clear()
        self._icone_arquivo = None
        self._aplicar_altura_linha()
        self.recarregar()

    def aplicar_zoom_interface(self, fator: float):
        self._zoom = fator
        self._aplicar_altura_linha()

    def _carregar_miniatura(self, caminho: str, mtime: int):
        chave = (caminho, mtime)
        thumb = self._thumb_cache.get(chave)
        if thumb is not None:
            return thumb

        tamanho = (self._thumb_tamanho, self._thumb_tamanho)
        try:
            with Image.open(caminho) as imagem:
                imagem.draft("RGB", tamanho)
                imagem.thumbnail(tamanho)
                thumb = ImageTk.PhotoImage(imagem)
        except Exception:
            if self._icone_arquivo is None:
                self._icone_arquivo = _criar_icone_arquivo(max(16, self._thumb_tamanho // 2))
            thumb = self._icone_arquivo

        self._thumb_cache[chave] = thumb
        return thumb

    def _expandir_no(self, event=None, no=None):
        no = no or self.tree.focus()
        caminho, tipo = self._item_caminho_tipo(no) if no else (None, None)
        if tipo != "dir":
            return
        filhos = self.tree.get_children(no)
        if len(filhos) == 1 and self._item_caminho_tipo(filhos[0])[1] == "placeholder":
            self.tree.delete(filhos[0])
            self._tree_adicionar_filhos(no, caminho)

    def _abrir_menu_contexto(self, event):
        item = self.tree.identify_row(event.y)
        if item and self._item_caminho_tipo(item)[1] == "vazio":
            item = ""
        menu = tk.Menu(self, tearoff=0)
        if item:
            self.tree.selection_set(item)
            self.tree.focus(item)
            menu.add_command(label="Abrir", command=lambda: self._abrir_item(item))
            menu.add_command(label="Copiar caminho", command=lambda: self._copiar_item(item))
            menu.add_command(label="Remover", command=lambda: self._remover_item(item))
            menu.add_separator()
            menu.add_command(label="Mostrar no Explorer", command=lambda: self._abrir_no_explorer(item))
        else:
            menu.add_command(label="Abrir pasta no Explorer", command=lambda: os.startfile(str(self.raiz)))
        menu.add_separator()
        tamanhos = tk.Menu(menu, tearoff=0)
        for rotulo, tamanho in (("Pequenas", 32), ("Médias", 56), ("Grandes", 96), ("Enormes", 144)):
            tamanhos.add_command(label=rotulo, command=lambda t=tamanho: self._set_thumb_size(t))
        menu.add_cascade(label="Miniaturas", menu=tamanhos)
        menu.tk_popup(event.x_root, event.y_root)

    def _item_caminho_tipo(self, item):
        valores = self.tree.item(item, "values")
        if not valores:
            return None, None
        return Path(valores[0]), valores[1] if len(valores) > 1 else ""

    def _abrir_item(self, item):
        if not item:
            return
        caminho, tipo = self._item_caminho_tipo(item)
        if tipo == "dir":
            aberto = bool(self.tree.item(item, "open"))
            self.tree.item(item, open=not aberto)
            if not aberto:
                self._expandir_no(no=item)
        elif tipo == "file" and hasattr(self, "on_file_selected"):
            self.on_file_selected(caminho)

    def _copiar_item(self, item):
        caminho, _ = self._item_caminho_tipo(item)
        if caminho is None:
            return
        self.clipboard_clear()
        self.clipboard_append(str(caminho))

    def _remover_item(self, item):
        caminho, tipo = self._item_caminho_tipo(item)
        if caminho is None:
            return
        if not messagebox.askyesno(
            "Confirmar",
            f"Remover {'pasta' if tipo == 'dir' else 'arquivo'}?\n{caminho}",
        ):
            return
        try:
            if caminho.is_dir():
                shutil.rmtree(caminho)
            else:
                caminho.unlink()
            self.recarregar()
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    def _abrir_no_explorer(self, item):
        caminho, _ = self._item_caminho_tipo(item)
        if caminho is None:
            return
        os.startfile(str(caminho if caminho.is_dir() else caminho.parent))

    def _iniciar_drag(self, event):
        item = self.tree.identify_row(event.y)
        self._drag_item = item if item and self._item_caminho_tipo(item)[1] in ("dir", "file") else None

    def _arrastar_item(self, event):
        if not self._drag_item:
            return
        if self._drag_overlay is None:
            self._drag_overlay = tk.Label(
                self,
                text=self.tree.item(self._drag_item, "text").strip(),
                bd=0,
                padx=8,
                pady=4,
                bg="#1f1f1d",
                fg="#fafaf8",
            )
        self._drag_overlay.place(
            x=event.x_root - self.winfo_rootx() + 12,
            y=event.y_root - self.winfo_rooty() + 12,
        )

    def _soltar_item(self, event):
        if not self._drag_item:
            return

        alvo = self.tree.identify_row(event.y)
        origem = self._drag_item
        self._drag_item = None

        if self._drag_overlay is not None:
            self._drag_overlay.destroy()
            self._drag_overlay = None

        if alvo == origem:
            return

        if alvo:
            destino_caminho, destino_tipo = self._item_caminho_tipo(alvo)
        else:
            destino_caminho, destino_tipo = self.raiz, "dir"
        origem_caminho, origem_tipo = self._item_caminho_tipo(origem)
        if destino_caminho is None or origem_caminho is None or destino_tipo != "dir":
            return
        if origem_tipo not in ("dir", "file") or origem_caminho.parent == destino_caminho:
            return
        if destino_caminho in origem_caminho.parents or destino_caminho == origem_caminho:
            return

        try:
            shutil.move(str(origem_caminho), str(destino_caminho / origem_caminho.name))
            self.recarregar()
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    def caminhos_selecionados(self):
        caminhos = {}
        for no in self.tree.selection():
            caminho, tipo = self._item_caminho_tipo(no)
            if tipo in ("dir", "file"):
                caminhos.setdefault(str(caminho.resolve()), caminho)
        return list(caminhos.values())

    def caminho_selecionado(self) -> Optional[Path]:
        selecionados = self.caminhos_selecionados()
        return selecionados[0] if selecionados else None

    def selecionar_caminho(self, caminho: str):
        alvo = Path(caminho).resolve()
        encontrado = self._file_nodes.get(os.path.normcase(str(alvo))) or self._localizar(alvo)
        if encontrado:
            self.tree.selection_set(encontrado)
            self.tree.see(encontrado)
            self.tree.focus(encontrado)

    def _localizar(self, alvo: Path):
        no = ""
        while True:
            if no:
                self._expandir_no(no=no)
            proximo = None
            for filho in self.tree.get_children(no):
                caminho_filho, _ = self._item_caminho_tipo(filho)
                if caminho_filho is None:
                    continue
                caminho_filho = caminho_filho.resolve()
                if caminho_filho == alvo:
                    return filho
                if caminho_filho in alvo.parents:
                    proximo = filho
                    break
            if proximo is None:
                return None
            no = proximo


class App:

    def __init__(self, root):

        self.root = root
        self.root.title(NOME_APP)

        self.home = os.getcwd()
        self.caminho_mascara_selecionada = ""

        self.imagens_path = os.path.join(self.home, "Imagens")
        self.mascaras_path = os.path.join(self.home, "Mascaras")
        self.destino_path = os.path.join(self.home, "Destino")
        for pasta in (self.imagens_path, self.mascaras_path, self.destino_path):
            os.makedirs(pasta, exist_ok=True)

        self._removedor = None
        self._removedor_trava = threading.Lock()
        self._ui_zoom = 1.0
        self._base_scaling = float(self.root.tk.call("tk", "scaling"))
        self._fontes_base = self._registrar_fontes_base()
        self.ZOOM_IN_SEQUENCES = (
            "<Control-plus>",
            "<Control-equal>",
            "<Control-KeyPress-equal>",
            "<Control-KeyPress-plus>",
            "<Control-KP_Add>",
            "<Control-Shift-equal>",
            "<Control-KeyPress-asterisk>",
        )
        self.ZOOM_OUT_SEQUENCES = (
            "<Control-minus>",
            "<Control-underscore>",
            "<Control-KeyPress-underscore>",
            "<Control-KeyPress-minus>",
            "<Control-KP_Subtract>",
        )

        self.tema = Tema(self.root, caminho_config(self.home))
        self._icones_tema = {}

        topo = ttk.Frame(root, padding=(20, 0, 14, 0))
        topo.pack(fill="x")
        self._logos = {}
        self.marca = ttk.Label(topo)
        self.marca.pack(side="left", pady=12)
        ttk.Label(topo, text=NOME_APP, style="Marca.TLabel").pack(side="left", padx=(8, 32))

        self.tabs = ttk.Notebook(root, style="Plano.TNotebook")

        self.tab_automatico = AbaAutomatico(self.tabs, self, self.tema)
        self.tab_imagens = ttk.Frame(self.tabs)
        self.tab_mascara = tk.Frame(self.tabs)
        self.tab_anuncio = tk.Frame(self.tabs)

        self._nav = []
        for aba, texto in (
            (self.tab_automatico, "Automático"),
            (self.tab_imagens, "Imagens"),
            (self.tab_mascara, "Máscara"),
            (self.tab_anuncio, "Anúncio"),
        ):
            self.tabs.add(aba, text=texto)
            item = ttk.Frame(topo)
            item.pack(side="left", padx=(0, 22), fill="y")
            botao = ttk.Button(
                item, text=texto, style="Nav.TButton", command=lambda a=aba: self.tabs.select(a)
            )
            botao.pack(side="top", fill="y", expand=True)
            linha = ttk.Frame(item, height=2, style="NavLinha.TFrame")
            linha.pack(side="bottom", fill="x")
            self._nav.append((aba, botao, linha))

        self.botao_tema = ttk.Button(topo, style="Tema.TButton", command=self._alternar_tema)
        self.botao_tema.pack(side="right")

        ttk.Frame(root, height=1, style="Linha.TFrame").pack(fill="x")
        self.tabs.pack(fill="both", expand=True)
        self.tabs.bind("<<NotebookTabChanged>>", self.on_tab_changed)

        self._anuncio_app = None
        self._mascara_app = None
        self._abas_indisponiveis = set()

        cabecalho = ttk.Frame(self.tab_imagens, padding=(20, 18, 20, 0))
        cabecalho.pack(fill="x")
        ttk.Label(cabecalho, text="Imagens", style="Titulo.TLabel").pack(anchor="w")
        ttk.Label(
            cabecalho,
            text="Baixe as fotos de um anúncio e aplique uma máscara para remover a logo.",
            style="Suave.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        header = ttk.Frame(self.tab_imagens, style="Card.TFrame", padding=(18, 14, 18, 16))
        header.pack(fill="x", padx=20, pady=(14, 0))
        header.columnconfigure(0, weight=3)
        header.columnconfigure(1, weight=1)

        ttk.Label(header, text="Link do anúncio", style="CardRotulo.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 4)
        )
        ttk.Label(header, text="Nome da pasta", style="CardRotulo.TLabel").grid(
            row=0, column=1, sticky="w", padx=(10, 0), pady=(0, 4)
        )
        self.input_link = ttk.Entry(header)
        self.input_link.grid(row=1, column=0, sticky="ew")
        self.input_link.bind("<Return>", lambda e: self.acao_botao("Extrair"))
        self.nome_pasta = ttk.Entry(header)
        self.nome_pasta.grid(row=1, column=1, sticky="ew", padx=(10, 0))

        botoes_header = ttk.Frame(header, style="Plano.TFrame")
        botoes_header.grid(row=1, column=2, sticky="e", padx=(10, 0))
        for i, (texto, acao, estilo) in enumerate(
            (
                ("Baixar fotos", "Extrair", "Accent.TButton"),
                ("Aplicar máscara", "Remover Logo", "TButton"),
                ("Abrir pasta", "Abrir Diretório", "TButton"),
            )
        ):
            ttk.Button(
                botoes_header,
                text=texto,
                style=estilo,
                command=lambda a=acao: self.acao_botao(a),
            ).pack(side="left", padx=(8 if i else 0, 0))

        trilho = ttk.Frame(self.tab_imagens, height=3)
        trilho.pack(fill="x", padx=20, pady=(14, 10))
        trilho.pack_propagate(False)
        self.progress = ttk.Progressbar(trilho, maximum=100)
        self.progress.pack(fill="both", expand=True)

        conteudo = ttk.PanedWindow(self.tab_imagens, orient="horizontal")
        conteudo.pack(fill="both", expand=True, padx=20, pady=(4, 20))

        self.browser_imagens = self._criar_painel(
            conteudo, "Imagens", 540, 3, self.imagens_path, True,
            (("Adicionar", "Escolher Imagens"), ("Limpar", "Limpar Imagens"), ("Atualizar", self.carregar_imagens)),
        )
        self.browser_mascaras = self._criar_painel(
            conteudo, "Máscaras", 300, 1, self.mascaras_path, False,
            (("Adicionar", "Escolher Imagens"), ("Atualizar", self.carregar_mascaras)),
        )
        self.browser_destino = self._criar_painel(
            conteudo, "Destino", 300, 1, self.destino_path, True,
            (("Adicionar", "Escolher Imagens"), ("Limpar", "Limpar Imagens"), ("Atualizar", self.carregar_destino)),
        )
        self.browser_mascaras.tree.bind("<<TreeviewSelect>>", self._atualizar_mascara_selecionada)

        self.tema.ao_mudar(self._atualizar_botao_tema)
        self.tema.aplicar()
        self._atualizar_nav()
        self._ativar_zoom_global()

    def _criar_painel(self, conteudo, titulo, largura, peso, raiz, multisselecao, botoes):
        frame = ttk.Frame(conteudo, width=largura)
        conteudo.add(frame, weight=peso)

        barra = ttk.Frame(frame)
        barra.pack(side="top", fill="x", pady=(0, 6))
        ttk.Label(barra, text=titulo, style="Painel.TLabel").pack(side="left")
        contador = ttk.Label(barra, style="Rotulo.TLabel")
        contador.pack(side="left", padx=(8, 0), pady=(2, 0))

        browser = NavegadorArquivos(frame, raiz, titulo="", multisselecao=multisselecao)
        browser.pack(fill="both", expand=True)
        browser.ao_recarregar = lambda n: contador.configure(text=str(n) if n else "")
        browser.ao_recarregar(browser.contar_imagens())

        for texto, comando in reversed(botoes):
            if isinstance(comando, str):
                comando = lambda a=comando: self.acao_botao(a, browser)
            ttk.Button(barra, text=texto, style="Plano.TButton", command=comando).pack(
                side="right", padx=(2, 0)
            )
        return browser

    def _atualizar_nav(self):
        atual = self._aba_atual()
        for aba, botao, linha in self._nav:
            ativo = aba is atual
            botao.configure(style="NavAtivo.TButton" if ativo else "Nav.TButton")
            linha.configure(style="NavLinhaAtiva.TFrame" if ativo else "NavLinha.TFrame")

    def obter_removedor(self):
        with self._removedor_trava:
            if self._removedor is None:
                from utils.removedor_logo import RemovedorLogo

                self._removedor = RemovedorLogo()
            return self._removedor

    def _alternar_tema(self):
        self.tema.alternar()

    def _atualizar_botao_tema(self):
        if self.tema.modo not in self._logos:
            self._logos[self.tema.modo] = icones.foto(icones.logo(22, self.tema.escuro))
        self.marca.configure(image=self._logos[self.tema.modo])
        nome = "sol" if self.tema.escuro else "lua"
        chave = (nome, self.tema.modo)
        if chave not in self._icones_tema:
            self._icones_tema[chave] = icones.foto(
                icones.icone(nome, self.tema.cores["texto_suave"], 18)
            )
        self.botao_tema.configure(image=self._icones_tema[chave])

    def _aba_atual(self):
        try:
            return self.tabs.nametowidget(self.tabs.select())
        except Exception:
            return None

    def _na_aba_mascara(self):
        return self._aba_atual() is self.tab_mascara and self._mascara_app is not None

    def _aba_indisponivel(self, aba, nome, erro):
        if aba in self._abas_indisponiveis:
            return
        self._abas_indisponiveis.add(aba)
        ttk.Label(
            aba,
            text=f"A aba {nome} não pôde ser carregada.",
            style="Titulo.TLabel",
        ).pack(padx=24, pady=(32, 6), anchor="w")
        ttk.Label(aba, text=str(erro), style="Suave.TLabel", wraplength=700).pack(
            padx=24, anchor="w"
        )
        self.tema.aplicar_em(aba)

    def carregar_imagens(self):
        self.browser_imagens.recarregar()

    def carregar_mascaras(self):
        self.browser_mascaras.recarregar()

    def carregar_destino(self):
        self.browser_destino.recarregar()

    def _registrar_fontes_base(self):
        fontes = {}
        for nome in (
            "TkDefaultFont",
            "TkTextFont",
            "TkMenuFont",
            "TkHeadingFont",
            "TkCaptionFont",
            "TkSmallCaptionFont",
            "TkFixedFont",
        ):
            try:
                fontes[nome] = tkfont.nametofont(nome)
            except Exception:
                continue
        return fontes

    def _atualizar_estilo_ui(self):
        for fonte in self._fontes_base.values():
            tamanho_base = abs(int(fonte.actual().get("size", 10))) or 10
            fonte.configure(size=max(7, int(round(tamanho_base * self._ui_zoom))))

        try:
            estilo = ttk.Style(self.root)
            estilo.configure("Treeview", rowheight=max(18, int(round(22 * self._ui_zoom))))
        except Exception:
            pass

        for browser in (self.browser_imagens, self.browser_mascaras, self.browser_destino):
            browser.aplicar_zoom_interface(self._ui_zoom)

    def _aplicar_zoom_ui(self, fator: float):
        self._ui_zoom = max(0.75, min(1.75, round(fator, 3)))
        self.root.tk.call("tk", "scaling", self._base_scaling * self._ui_zoom)
        self._atualizar_estilo_ui()
        self.root.title(f"{NOME_APP} · {int(self._ui_zoom * 100)}%")
        return "break"

    def _aumentar_zoom_ui(self, event=None):
        if self._na_aba_mascara():
            return "break"
        return self._aplicar_zoom_ui(self._ui_zoom * 1.1)

    def diminuir_zoom_ui(self, event=None):
        if self._na_aba_mascara():
            return "break"
        return self._aplicar_zoom_ui(self._ui_zoom / 1.1)

    def _ativar_zoom_global(self):
        if self._mascara_app is not None:
            self._mascara_app.desativar_atalhos()
        for seq in self.ZOOM_IN_SEQUENCES:
            self.root.bind_all(seq, self._aumentar_zoom_ui, add="+")
        for seq in self.ZOOM_OUT_SEQUENCES:
            self.root.bind_all(seq, self.diminuir_zoom_ui, add="+")

    def _desativar_zoom_global(self):
        for seq in self.ZOOM_IN_SEQUENCES + self.ZOOM_OUT_SEQUENCES:
            self.root.unbind_all(seq)

    def _atualizar_mascara_selecionada(self, event=None):
        selecionado = self.browser_mascaras.caminho_selecionado()
        self.caminho_mascara_selecionada = (
            str(selecionado) if selecionado and selecionado.is_file() else ""
        )

    def _carregar_tela_anuncio(self):
        if self._anuncio_app is not None or self.tab_anuncio in self._abas_indisponiveis:
            return
        try:
            from view.anuncio import AnuncioApp

            self._anuncio_app = AnuncioApp(self.root, container=self.tab_anuncio)
            self.root.title(NOME_APP)
            self.tema.aplicar_em(self.tab_anuncio)
        except Exception as erro:
            self._aba_indisponivel(self.tab_anuncio, "Anúncio", erro)

    def _carregar_tela_mascara(self):
        if self._mascara_app is None and self.tab_mascara not in self._abas_indisponiveis:
            try:
                from view.pintarImagem import LogoPainterApp

                self._mascara_app = LogoPainterApp(
                    self.root,
                    folder=str(Path(".").resolve()),
                    container=self.tab_mascara,
                    obter_removedor=self.obter_removedor,
                    tema=self.tema,
                )
                self.tema.aplicar_em(self.tab_mascara)
            except Exception as erro:
                self._aba_indisponivel(self.tab_mascara, "Máscara", erro)
        if self._mascara_app is not None:
            self._mascara_app.ativar_atalhos()

    def on_tab_changed(self, event):
        atual = self._aba_atual()
        self._atualizar_nav()
        self._desativar_zoom_global()
        if atual is self.tab_anuncio:
            self._carregar_tela_anuncio()
        elif atual is self.tab_mascara:
            self._carregar_tela_mascara()
        else:
            if self._mascara_app is not None:
                self._mascara_app.desativar_atalhos()
            self._ativar_zoom_global()

    def _pasta_e_recarga(self, container):
        if container is self.browser_imagens:
            return self.imagens_path, self.carregar_imagens
        if container is self.browser_destino:
            return self.destino_path, self.carregar_destino
        if container is self.browser_mascaras:
            return self.mascaras_path, self.carregar_mascaras
        return None, None

    def acao_botao(self, acao, container=None):

        match acao:

            case "Atualizar Máscaras":
                self.carregar_mascaras()

            case "Abrir Diretório":
                os.startfile(self.home)

            case "Escolher Imagens":
                imagens = selecionar_arquivos()
                destino, recarregar = self._pasta_e_recarga(container)
                if not imagens or destino is None:
                    return
                for imagem in imagens:
                    try:
                        shutil.copy2(imagem, os.path.join(destino, os.path.basename(imagem)))
                    except Exception as e:
                        messagebox.showerror("Erro", f"Erro ao copiar imagem: {e}")
                recarregar()

            case "Limpar Imagens":
                try:
                    if not messagebox.askyesno(
                        "Confirmação", "Deseja realmente limpar as imagens?"
                    ):
                        return
                    if container is self.browser_mascaras:
                        return
                    destino, recarregar = self._pasta_e_recarga(container)
                    if destino is None:
                        return
                    for raiz, _, arquivos in os.walk(destino):
                        for arquivo in arquivos:
                            caminho = os.path.join(raiz, arquivo)
                            if os.path.isfile(caminho):
                                os.remove(caminho)
                    recarregar()
                except Exception as e:
                    messagebox.showerror("Erro", str(e))

            case "Extrair":
                link = self.input_link.get().strip()
                try:
                    self.extracao(link)
                    self.input_link.delete(0, "end")
                except Exception as e:
                    messagebox.showerror("Erro", str(e))

            case "Remover Logo":
                try:
                    self._atualizar_mascara_selecionada()
                    if not self.caminho_mascara_selecionada:
                        messagebox.showwarning("Aviso", "Selecione uma máscara")
                        return
                    alvos = self.browser_imagens.caminhos_selecionados() or [self.imagens_path]
                    self.pintagem(self.caminho_mascara_selecionada, alvos)
                except Exception as e:
                    messagebox.showerror("Erro", str(e))

    def _listar_imagens(self, url, html, headers):
        from utils.azenha import extrair_imagens_azenha
        from utils.chavesnamao import extrair_imagens_chavesnamao
        from utils.multiimob import extrair_imagens_multiimob
        from utils.zapimoveis import extrair_imagens_zapimoveis

        padrao = {"headers": headers}
        imagem_ok = {"headers": headers, "validar": _resposta_imagem}
        com_referer = {**headers, "Referer": url, "Accept": ACCEPT_IMAGEM}

        if "lopes.com.br" in url:
            return extrair_imagens_lopes(html, url), {"headers": com_referer, "validar": _resposta_imagem}
        if "connectlar.com.br" in url:
            return extrair_imagens_connectlar(html, url), {**imagem_ok, "extensao": _ext_pela_url}
        if "azenha.com.br" in url:
            return extrair_imagens_azenha(html, url), {**imagem_ok, "timeout": 15, "extensao": _ext_pelo_tipo}
        if "auxiliadorapredial" in url:
            return extrair_imagens_auxiliadora(html, url), imagem_ok
        if "vivareal" in url:
            return extrair_imagens_vivareal(html, url), {
                **padrao,
                "validar": _resposta_tipo_conhecido,
                "extensao": _ext_pelo_tipo,
            }
        if "creditoreal" in url:
            return extrair_imagens_creditoreal(html, url), padrao
        if "chavesnamao" in url:
            return extrair_imagens_chavesnamao(html, url), padrao
        if "multiimob.com.br" in url or "urban.imb.br" in url or "novovista.com.br" in url:
            if "urban.imb.br" in url:
                html = obter_html_renderizado(url) or html
            return extrair_imagens_multiimob(html, url), padrao
        if "zapimoveis" in url:
            html = obter_html_renderizado(url) or html
            return extrair_imagens_zapimoveis(html, url), {
                "headers": {**com_referer, "Origin": "https://www.zapimoveis.com.br"},
                "validar": _resposta_200,
            }
        if "imobiliariazimmer" in url:
            return obter_imagens_zimmer(url, headers), padrao
        if "veronezimoveis.com.br" in url:
            return extrair_imagens_veronez(html, url), padrao
        if "quintoandar.com.br" in url:
            imagens, headers_qa = obter_imagens_quintoandar(url)
            return imagens, {"headers": headers_qa, "validar": _resposta_200}
        if "guarida.com.br" in url:
            return extrair_imagens_guarida(html, url), {**padrao, "validar": _resposta_200}
        if "imovelweb.com.br" in url or "wimoveis.com.br" in url:
            user_agent = USER_AGENT.replace("Chrome/120.0", "Chrome/150.0.0.0")
            return obter_imagens_imovelweb(url, user_agent), {
                "headers": {"User-Agent": user_agent, "Referer": url},
                "timeout": 15,
                "validar": _resposta_200,
            }
        if "foxterciaimobiliaria.com.br" in url:
            return extrair_imagens_foxter(html, url), {
                "headers": {
                    "User-Agent": headers["User-Agent"],
                    "Referer": "https://www.foxterciaimobiliaria.com.br/",
                },
                "validar": _resposta_200,
            }
        return [], padrao

    def _baixar_imagens(self, imagens, pasta, headers, timeout=10, validar=None, extensao=None):
        import requests

        self.root.after(0, self.resetar_progresso, len(imagens))
        local = threading.local()

        def baixar(indice, img_url):
            sessao = getattr(local, "sessao", None)
            if sessao is None:
                sessao = local.sessao = requests.Session()
            try:
                print(f"Baixando: {img_url}")
                resp = sessao.get(img_url, headers=headers, timeout=timeout)
                tipo = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if validar is not None and not validar(resp, tipo):
                    print(f"Erro ao baixar imagem: HTTP {resp.status_code} | {tipo} | {img_url}")
                    return None
                ext = extensao(img_url, tipo) if extensao else ".jpg"
                caminho = os.path.join(pasta, f"img_{indice}{ext}")
                with open(caminho, "wb") as f:
                    f.write(resp.content)
                self.root.after(0, self.avancar_progresso)
                return caminho
            except Exception as e:
                print(f"Erro ao baixar {img_url}: {e}")
                return None

        with ThreadPoolExecutor(max_workers=DOWNLOADS_SIMULTANEOS) as executor:
            salvos = [c for c in executor.map(baixar, range(len(imagens)), imagens) if c]

        if salvos:
            self.root.after(0, self.adicionar_imagem_na_ui, salvos[-1])

    def extracao(self, url, pasta=None, ao_terminar=None):

        def tarefa():
            self.root.after(0, self.resetar_progresso, 0)
            headers = {"User-Agent": USER_AGENT}

            try:
                import requests

                html = requests.get(url, headers=headers, timeout=30).text

                nome_pasta = pasta if pasta is not None else self.nome_pasta.get().strip()
                imagens_path = (
                    os.path.join(self.imagens_path, nome_pasta) if nome_pasta else self.imagens_path
                )
                os.makedirs(imagens_path, exist_ok=True)

                imagens, opcoes = self._listar_imagens(url, html, headers)
                if not imagens:
                    print("Nenhuma imagem encontrada")
                    return

                print(f"Encontradas {len(imagens)} imagens")
                self._baixar_imagens(imagens, imagens_path, **opcoes)

            except Exception as e:
                print(f"Erro geral: {e}")

            finally:
                if ao_terminar is not None:
                    ao_terminar()

        threading.Thread(target=tarefa, daemon=True).start()

    def adicionar_imagem_na_ui(self, caminho_imagem: str):
        try:
            self.carregar_imagens()
            if os.path.exists(caminho_imagem):
                self.browser_imagens.selecionar_caminho(caminho_imagem)
            else:
                messagebox.showerror("Erro", f"Arquivo não encontrado: {caminho_imagem}")
        except Exception as e:
            messagebox.showerror("Erro", f"Erro ao adicionar imagem na UI: {e}")

    def resetar_progresso(self, total: int):
        self.progress["maximum"] = total
        self.progress["value"] = 0

    def avancar_progresso(self, passos: int = 1):
        self.progress["value"] += passos

    def _coletar_imagens_para_processar(self, alvos=None):
        extensoes = IMAGE_EXTENSIONS
        arquivos = {}

        for alvo in alvos or [self.imagens_path]:
            caminho = Path(alvo)
            if caminho.is_file():
                if caminho.suffix.lower() in extensoes:
                    arquivos.setdefault(str(caminho.resolve()), None)
            elif caminho.is_dir():
                for raiz, _, nomes in os.walk(caminho):
                    for nome in nomes:
                        if nome.lower().endswith(extensoes):
                            arquivos.setdefault(str((Path(raiz) / nome).resolve()), None)

        return list(arquivos)

    def _destino_para_imagem(self, caminho_imagem: str):
        destino = Path(self.destino_path).resolve()
        try:
            rel_dir = Path(caminho_imagem).resolve().parent.relative_to(
                Path(self.imagens_path).resolve()
            )
            if str(rel_dir) != ".":
                destino = destino / rel_dir
        except Exception:
            pass
        destino.mkdir(parents=True, exist_ok=True)
        return destino

    def pintagem(self, mascara, alvos=None):

        def tarefa():
            try:
                imagens = self._coletar_imagens_para_processar(alvos)

                if not imagens:
                    self.root.after(
                        0,
                        lambda: messagebox.showwarning(
                            "Aviso", "Nenhuma imagem encontrada na seleção atual."
                        ),
                    )
                    return

                self.root.after(0, self.resetar_progresso, len(imagens))

                import numpy as np

                from utils.detector_logo import ler_imagem
                from utils.removedor_logo import salvar_imagem

                removedor = self.obter_removedor()
                with Image.open(mascara) as arquivo_mascara:
                    mascara_base = arquivo_mascara.convert("L")
                mascaras = {}

                for caminho_imagem in imagens:
                    try:
                        saida = os.path.join(
                            self._destino_para_imagem(caminho_imagem),
                            os.path.basename(caminho_imagem),
                        )
                        if os.path.exists(saida):
                            print(f"Pulando {caminho_imagem} porque já foi processada.")
                            continue

                        img = ler_imagem(caminho_imagem)
                        if img is None:
                            raise OSError("não foi possível ler a imagem")
                        altura, largura = img.shape[:2]
                        m = mascaras.get((largura, altura))
                        if m is None:
                            m = mascaras[(largura, altura)] = np.asarray(
                                mascara_base.resize((largura, altura))
                            )
                        salvar_imagem(saida, removedor.remover(img, m))
                    except Exception as e:
                        print(f"Erro ao processar {caminho_imagem}: {e}")
                    finally:
                        self.root.after(0, self.avancar_progresso)

                self.root.after(0, self.carregar_destino)

            except Exception as e:
                self.root.after(
                    0,
                    lambda erro=str(e): messagebox.showerror(
                        "Erro", f"Erro na pintagem: {erro}"
                    ),
                )

        threading.Thread(target=tarefa, daemon=True).start()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    root = tk.Tk()
    root.geometry("1000x700")
    App(root).run()
