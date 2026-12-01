import re
from bs4 import BeautifulSoup
from urllib.parse import urljoin

from utils.navegador import melhor_do_srcset


PADRAO_URL_IMAGEM = re.compile(
    r"https?://cdn\.vistahost\.com\.br/[^\"'\s>/]+/vista\.imobi/fotos/\d+/[^\"'\s>]+?\.(?:jpe?g|png|webp)",
    flags=re.IGNORECASE,
)

PADRAO_URL_IMAGEM_URBAN = re.compile(
    r"https?://www\.urban\.imb\.br/media/imoveis/\d+/[^\"'\s>]+?\.(?:jpe?g|png|webp)",
    flags=re.IGNORECASE,
)

_RE_PREVIEW = re.compile(r"_p\.(?:jpe?g|png|webp)(?:$|\?)", flags=re.IGNORECASE)
_RE_LARGURA = re.compile(r"(\d+)w$")


def _obter_id_imovel(base_url: str) -> str | None:
    match = re.search(r"/imovel/(\d+)/", base_url)
    return match.group(1) if match else None


def _largura(descritor: str) -> float:
    match = _RE_LARGURA.search(descritor)
    return float(match.group(1)) if match else 0.0


def extrair_imagens_multiimob(html: str, base_url: str) -> list[str]:
    urls: list[str] = []
    vistos: set[str] = set()
    imovel_id = _obter_id_imovel(base_url)
    pasta_imovel = f"/media/imoveis/{imovel_id}/" if imovel_id else None

    def _adicionar(url_imagem: str | None, exigir_media: bool = False) -> None:
        if not url_imagem:
            return
        url = urljoin(base_url, url_imagem.replace("\\/", "/"))
        if pasta_imovel and pasta_imovel not in url:
            return
        if exigir_media and "/media/imoveis/" not in url:
            return
        if url not in vistos:
            vistos.add(url)
            urls.append(url)

    if "urban.imb.br" in base_url:
        soup = BeautifulSoup(html, "html.parser")
        for img in soup.find_all("img"):
            for atributo in ("src", "data-src", "data-lazy", "data-original"):
                _adicionar(img.get(atributo), exigir_media=True)
            srcset = img.get("srcset")
            if srcset:
                _adicionar(melhor_do_srcset(srcset, _largura), exigir_media=True)
        if urls:
            return urls

    for url_imagem in PADRAO_URL_IMAGEM.findall(html):
        url = urljoin(base_url, url_imagem.replace("\\/", "/"))
        if not _RE_PREVIEW.search(url) and url not in vistos:
            vistos.add(url)
            urls.append(url)

    for url_imagem in PADRAO_URL_IMAGEM_URBAN.findall(html):
        _adicionar(url_imagem)

    return urls
