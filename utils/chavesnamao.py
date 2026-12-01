import os
import re

from bs4 import BeautifulSoup
from urllib.parse import urljoin


MIN_LARGURA = 1200
MIN_ALTURA = 800

_RE_TAMANHO = re.compile(r"/imn/(\d+)x(\d+)/")
_RE_FALLBACK = re.compile(
    r"https://www\.chavesnamao\.com\.br/imn/[^\"']+?\.(?:jpe?g|png|webp)", re.IGNORECASE
)


def _area_valida(url_imagem: str) -> int:
    match = _RE_TAMANHO.search(url_imagem)
    if not match:
        return 0
    largura, altura = int(match.group(1)), int(match.group(2))
    if largura < MIN_LARGURA or altura < MIN_ALTURA:
        return 0
    return largura * altura


def extrair_imagens_chavesnamao(html: str, base_url: str) -> list[str]:
    def _normalizar_url(url_imagem: str) -> str:
        return urljoin(base_url, url_imagem.replace("\\/", "/"))

    candidatos: dict[str, tuple[int, str]] = {}

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("img"):
        valores = [
            tag.get("src"),
            tag.get("data-src"),
            tag.get("data-lazy-src"),
            tag.get("data-original"),
        ]
        srcset = tag.get("srcset")
        if srcset:
            valores.extend(parte.strip().split(" ")[0] for parte in srcset.split(","))

        for valor in valores:
            if not valor or "/imn/" not in valor:
                continue
            url_imagem = _normalizar_url(valor)
            area = _area_valida(url_imagem)
            if not area:
                continue
            chave = os.path.basename(url_imagem.split("?", 1)[0])
            if chave not in candidatos or area > candidatos[chave][0]:
                candidatos[chave] = (area, url_imagem)

    if candidatos:
        return list(dict.fromkeys(url for _, url in candidatos.values()))

    urls = (_normalizar_url(u) for u in _RE_FALLBACK.findall(html))
    return list(dict.fromkeys(u for u in urls if _area_valida(u)))
