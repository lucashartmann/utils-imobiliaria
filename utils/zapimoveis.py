import json
import re
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

from utils.navegador import melhor_do_srcset


_RE_CDN_ZAP = re.compile(
    r"resizedimgs\.zapimoveis\.com\.br"
    r"/(?:fit-in|crop)"
    r"/\d+x\d+"
    r"(?:/filters:[^/]*)?"
    r"/(.+)",
    re.IGNORECASE,
)

_RE_CDN_BRUTA = re.compile(
    r"https?://resizedimgs\.zapimoveis\.com\.br"
    r"/(?:fit-in|crop)/\d+x\d+"
    r"(?:/filters:[^\s>]*)?"
    r"/[^\s\"'>]+?\.(?:jpe?g|png|webp)",
    re.IGNORECASE,
)

_RE_ORIG_BRUTA = re.compile(
    r"https?://vr\.ob\.(?:prod\.)?zapimoveis\.com\.br"
    r"/[^\s\"'>]+?\.(?:jpe?g|png|webp)",
    re.IGNORECASE,
)

_RE_EXT_IMAGEM = re.compile(r"\.(?:jpe?g|png|webp)", re.IGNORECASE)
_RE_DESCRITOR = re.compile(r"^(\d+(?:\.\d+)?)([wx])$", re.IGNORECASE)
_CHAVES_IMAGEM = {"images", "fotos", "photos", "medias", "gallery", "galeria", "imgs"}


def _url_original(url: str) -> str:
    m = _RE_CDN_ZAP.search(url)
    return "https://" + m.group(1) if m else url


def _eh_imagem(url: str) -> bool:
    return urlparse(url).path.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".avif"))


def extrair_imagens_zapimoveis(html: str, base_url: str) -> list[str]:
    vistos: set[str] = set()
    urls_originais: list[str] = []

    def _incluir(url: str) -> None:
        if url not in vistos and _eh_imagem(url):
            vistos.add(url)
            urls_originais.append(url)

    def _adicionar(url_thumb: str) -> None:
        _incluir(_url_original(url_thumb.replace("\\/", "/")))

    soup = BeautifulSoup(html, "html.parser")
    tag_next = soup.find("script", id="__NEXT_DATA__")
    if tag_next and tag_next.string:
        try:
            dados = json.loads(tag_next.string)
            _coletar_imagens_json(dados.get("props", {}).get("pageProps", {}), _adicionar)
        except Exception:
            pass

    if urls_originais:
        return urls_originais

    for m in _RE_CDN_BRUTA.finditer(html):
        _adicionar(m.group(0))

    for m in _RE_ORIG_BRUTA.finditer(html):
        _incluir(m.group(0).replace("\\/", "/"))

    if urls_originais:
        return urls_originais

    for tag in soup.find_all(["img", "source"]):
        for atributo in ("srcset", "data-srcset"):
            srcset = tag.get(atributo)
            if srcset:
                melhor = melhor_do_srcset(srcset, _pontuar_descritor)
                if melhor:
                    _adicionar(urljoin(base_url, melhor.replace("\\/", "/")))
                break
        else:
            for atributo in ("src", "data-src", "data-lazy", "data-original"):
                valor = tag.get(atributo)
                if valor:
                    _adicionar(urljoin(base_url, valor.replace("\\/", "/")))
                    break

    return urls_originais


def _coletar_imagens_json(obj: object, adicionar, depth: int = 0) -> None:
    if depth > 12:
        return

    if isinstance(obj, str):
        if obj.startswith("http") and _RE_EXT_IMAGEM.search(obj):
            adicionar(obj)
        return

    if isinstance(obj, list):
        for item in obj:
            _coletar_imagens_json(item, adicionar, depth + 1)
        return

    if isinstance(obj, dict):
        outros = []
        for chave, val in obj.items():
            if chave.lower() in _CHAVES_IMAGEM:
                _coletar_imagens_json(val, adicionar, depth + 1)
            else:
                outros.append(val)
        for val in outros:
            _coletar_imagens_json(val, adicionar, depth + 1)


def _pontuar_descritor(descritor: str) -> float:
    m = _RE_DESCRITOR.match(descritor.strip())
    if not m:
        return 0.0
    valor = float(m.group(1))
    return valor * 10000.0 if m.group(2).lower() == "x" else valor
