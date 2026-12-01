from __future__ import annotations

import math

from PIL import Image, ImageDraw, ImageTk

ESCALA = 8
COR_LOGO = "#1f1f1d"
COR_LOGO_DETALHE = "#f4f3ef"


def _tela(tamanho: int):
    lado = tamanho * ESCALA
    img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img), lado


def _reduzir(img: Image.Image, tamanho: int) -> Image.Image:
    return img.resize((tamanho, tamanho), Image.LANCZOS)


def logo(tamanho: int = 256, invertido: bool = False) -> Image.Image:
    fundo, frente = (COR_LOGO_DETALHE, COR_LOGO) if invertido else (COR_LOGO, COR_LOGO_DETALHE)
    img, d, lado = _tela(tamanho)
    u = lado / 64
    d.rounded_rectangle((0, 0, lado - 1, lado - 1), radius=14 * u, fill=fundo)
    d.line(
        [(12 * u, 31 * u), (32 * u, 14 * u), (52 * u, 31 * u)],
        fill=frente,
        width=int(5.5 * u),
        joint="curve",
    )
    d.rectangle((19 * u, 34 * u, 45 * u, 51 * u), fill=frente)
    d.rectangle((34 * u, 39 * u, 40 * u, 45 * u), fill=fundo)
    return _reduzir(img, tamanho)


def _sol(d, lado, cor, traco):
    c = lado / 2
    r = lado * 0.17
    d.ellipse((c - r, c - r, c + r, c + r), outline=cor, width=traco)
    for i in range(8):
        a = i * math.pi / 4
        x0, y0 = c + math.cos(a) * lado * 0.30, c + math.sin(a) * lado * 0.30
        x1, y1 = c + math.cos(a) * lado * 0.42, c + math.sin(a) * lado * 0.42
        d.line((x0, y0, x1, y1), fill=cor, width=traco)


def _lua(d, lado, cor, traco):
    r = lado * 0.34
    c = lado / 2
    d.ellipse((c - r, c - r, c + r, c + r), fill=cor)
    deslocamento = lado * 0.20
    d.ellipse(
        (c - r + deslocamento, c - r - deslocamento * 0.6, c + r + deslocamento, c + r - deslocamento * 0.6),
        fill=(0, 0, 0, 0),
    )


def _pasta(d, lado, cor, traco):
    u = lado / 16
    d.rounded_rectangle((1.5 * u, 4 * u, 14.5 * u, 13 * u), radius=1.5 * u, outline=cor, width=traco)
    d.line((1.5 * u, 6 * u, 14.5 * u, 6 * u), fill=cor, width=traco)
    d.line((2 * u, 4 * u, 6 * u, 4 * u), fill=cor, width=traco)
    d.line((2 * u, 2.6 * u, 5.6 * u, 2.6 * u), fill=cor, width=traco)
    d.line((5.6 * u, 2.6 * u, 7 * u, 4 * u), fill=cor, width=traco)
    d.line((2 * u, 2.6 * u, 2 * u, 4 * u), fill=cor, width=traco)


def _arquivo(d, lado, cor, traco):
    u = lado / 16
    d.line((3.5 * u, 1.5 * u, 9.5 * u, 1.5 * u), fill=cor, width=traco)
    d.line((9.5 * u, 1.5 * u, 12.5 * u, 4.5 * u), fill=cor, width=traco)
    d.line((12.5 * u, 4.5 * u, 12.5 * u, 14.5 * u), fill=cor, width=traco)
    d.line((12.5 * u, 14.5 * u, 3.5 * u, 14.5 * u), fill=cor, width=traco)
    d.line((3.5 * u, 14.5 * u, 3.5 * u, 1.5 * u), fill=cor, width=traco)


DESENHOS = {"sol": _sol, "lua": _lua, "pasta": _pasta, "arquivo": _arquivo}


def icone(nome: str, cor: str, tamanho: int = 16) -> Image.Image:
    img, d, lado = _tela(tamanho)
    DESENHOS[nome](d, lado, cor, max(1, int(round(1.4 * ESCALA * tamanho / 16))))
    return _reduzir(img, tamanho)


def foto(img: Image.Image) -> ImageTk.PhotoImage:
    return ImageTk.PhotoImage(img)
