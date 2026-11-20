"""Automatic logo/watermark detection for a set of listing photos.

A watermark sits at the same place in every photo of a listing while the
scene behind it changes. So for photos of the same size, the median of the
image gradients keeps the watermark edges and cancels the scene out.

Logos learnt that way are then searched, at any position and scale, in the
photos of every other size, adding up the evidence of all the photos of a
size so that even a faint logo stands out. The best logos are also kept in a
library on disk and searched in later listings, which is what covers a
listing with too few photos to learn from.
"""

from __future__ import annotations

import hashlib
import os

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Optional

import cv2
import numpy as np

MIN_GRUPO = 4  # photos of the same size needed to learn a logo
GRUPO_CONFIAVEL = 10  # with fewer photos, coincidences start passing for logos
MAX_AMOSTRAS = 40  # photos used for the median (memory bound)
LIMIAR_FORTE = 5.0  # consistent gradient that seeds a logo edge
LIMIAR_FRACO = 1.8  # consistent gradient that extends a seeded edge
CONSISTENCIA = 0.25  # an edge must show up in (1 - this) of the photos
BORDA_IGNORADA = 3  # px at the photo border, where resizing leaves artefacts
BURACO_PEQUENO = 0.015  # enclosed areas up to this share are always filled
BURACO_GRANDE = 0.20  # ... and up to this one when the inside is brighter
FLUXO_MINIMO = 1.0  # mean inward gradient that marks a solid logo
AREA_MINIMA = 120  # px, smaller blobs are noise
COBERTURA_MAXIMA = 0.22  # a "logo" covering more than this is not a logo
NCC_MINIMO = 0.10  # per-photo confirmation that a learnt logo is present
ESCALAS = np.geomspace(0.45, 2.2, 33)
MAX_BUSCA = 12  # photos averaged when searching a logo in a group
PESO_MINIMO = 250  # edge pixels a logo needs to be searched reliably
# a searched logo is accepted on significance (z) and edge coverage together
GRUPO_Z, GRUPO_COBERTURA, GRUPO_PRODUTO = 9.5, 0.50, 6.5  # 4+ photos
UNICA_Z, UNICA_COBERTURA = 14.0, 0.62  # a single photo: stricter
COBERTURA_NA_FOTO = 0.20  # below this a photo of the group lacks the logo
BIBLIOTECA_FOTOS = 6  # photos needed before a logo goes to the library
BIBLIOTECA_COBERTURA = 0.70
BIBLIOTECA_PESO = 400
BIBLIOTECA_MAXIMO = 60
GRADIENTE_PRESENTE = 1.5  # gradient (along the logo's own) that counts as an edge


@dataclass
class Logo:
    """One connected logo learnt from a group of same-size photos."""

    bbox: tuple[int, int, int, int]  # x0, y0, x1, y1
    mascara: np.ndarray  # bool, bbox-sized
    gx: np.ndarray  # median gradients, bbox-sized
    gy: np.ndarray
    peso: np.ndarray  # bool, pixels that carry logo edges
    origem: object = None  # photo size it was learnt from, or library file


@dataclass
class Deteccao:
    mascara: Optional[np.ndarray] = None  # uint8 0/255, image-sized
    origem: str = ""  # "grupo", "modelo" or ""
    logos: int = 0
    erro: str = ""
    tamanho: tuple[int, int] = field(default=(0, 0))  # w, h


def ler_imagem(caminho: str) -> Optional[np.ndarray]:
    """Reads an image as BGR, tolerating non-ASCII paths and odd formats."""
    try:
        dados = np.fromfile(caminho, dtype=np.uint8)
        img = cv2.imdecode(dados, cv2.IMREAD_COLOR)
        if img is not None:
            return img
    except Exception:
        pass
    try:
        from PIL import Image

        with Image.open(caminho) as pil:
            return cv2.cvtColor(np.array(pil.convert("RGB")), cv2.COLOR_RGB2BGR)
    except Exception:
        return None


def _gradientes(img_bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    cinza = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    cinza = cv2.GaussianBlur(cinza, (3, 3), 0)
    gx = cv2.Sobel(cinza, cv2.CV_32F, 1, 0, ksize=3) / 4.0
    gy = cv2.Sobel(cinza, cv2.CV_32F, 0, 1, ksize=3) / 4.0
    return gx, gy


def _preencher_buracos(
    mascara: np.ndarray, med_gx: np.ndarray, med_gy: np.ndarray
) -> np.ndarray:
    """Fills the regions enclosed by logo edges.

    Small ones (letter counters) are always filled. Big ones are filled only
    when the edges around them say the inside is brighter than the outside,
    i.e. the logo is a solid translucent shape rather than an outline.
    """
    h, w = mascara.shape
    area_pequena = int(h * w * BURACO_PEQUENO)
    area_grande = int(h * w * BURACO_GRANDE)
    inverso = (mascara == 0).astype(np.uint8)
    n, rotulos, stats, _ = cv2.connectedComponentsWithStats(inverso, connectivity=4)
    saida = mascara.copy()
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if x == 0 or y == 0 or x + bw == w or y + bh == h or area > area_grande:
            continue
        if area > area_pequena:
            m = 12
            x0, y0, x1, y1 = max(0, x - m), max(0, y - m), min(w, x + bw + m), min(h, y + bh + m)
            buraco = (rotulos[y0:y1, x0:x1] == i).astype(np.uint8)
            suave = cv2.GaussianBlur(buraco.astype(np.float32), (0, 0), 3)
            nx = cv2.Sobel(suave, cv2.CV_32F, 1, 0, ksize=3)  # points inwards
            ny = cv2.Sobel(suave, cv2.CV_32F, 0, 1, ksize=3)
            norma = np.hypot(nx, ny)
            anel = (cv2.dilate(buraco, np.ones((11, 11), np.uint8)) > 0) & (buraco == 0)
            anel &= norma > 1e-4
            if not anel.any():
                continue
            fluxo = (
                med_gx[y0:y1, x0:x1][anel] * nx[anel] + med_gy[y0:y1, x0:x1][anel] * ny[anel]
            ) / norma[anel]
            if float(fluxo.mean()) < FLUXO_MINIMO:
                continue
        saida[rotulos == i] = 255
    return saida


def _sem_repetidas(caminhos: list[str], miniaturas: dict[str, np.ndarray]) -> list[str]:
    """Drops near-identical photos, which would pass for a logo in the median."""
    unicas: list[str] = []
    for caminho in caminhos:
        mini = miniaturas[caminho]
        if all(np.abs(mini - miniaturas[u]).mean() > 6.0 for u in unicas):
            unicas.append(caminho)
    return unicas


def _aprender_logos(grads: list[tuple[np.ndarray, np.ndarray]]) -> list[Logo]:
    """Learns the logos shared by a group of same-size photos."""
    if len(grads) > MAX_AMOSTRAS:
        passo = len(grads) / MAX_AMOSTRAS
        grads = [grads[int(i * passo)] for i in range(MAX_AMOSTRAS)]

    pilha_gx = np.stack([g[0] for g in grads])
    pilha_gy = np.stack([g[1] for g in grads])
    med_gx = np.median(pilha_gx, axis=0)
    med_gy = np.median(pilha_gy, axis=0)
    mag = np.hypot(med_gx, med_gy)
    h, w = mag.shape

    # A logo edge points the same way in nearly every photo; a scene edge
    # does not. Score each pixel by the gradient that most photos reach
    # along the median direction.
    seguro = np.maximum(mag, 1e-6)
    pilha_gx *= med_gx / seguro
    pilha_gy *= med_gy / seguro
    pilha_gx += pilha_gy
    del pilha_gy
    # few photos: demand the edge in every one of them
    k = int(len(grads) * CONSISTENCIA) if len(grads) >= 8 else 0
    forca = np.partition(pilha_gx, k, axis=0)[k]
    del pilha_gx
    b = BORDA_IGNORADA
    forca[:b], forca[-b:], forca[:, :b], forca[:, -b:] = 0, 0, 0, 0

    # hysteresis: weak edges only count when connected to a strong one
    fraco = (forca > LIMIAR_FRACO).astype(np.uint8)
    n, rotulos = cv2.connectedComponents(fraco, connectivity=8)
    if n <= 1:
        return []
    com_forte = np.zeros(n, dtype=bool)
    com_forte[np.unique(rotulos[forca > LIMIAR_FORTE])] = True
    com_forte[0] = False
    bordas = com_forte[rotulos]

    # join the edges of each stroke/letter into solid blobs
    solido = cv2.morphologyEx(
        bordas.astype(np.uint8) * 255,
        cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)),
    )
    solido = _preencher_buracos(solido, med_gx, med_gy)

    # letters of the same logo become one component
    unido = cv2.dilate(
        solido, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25))
    )
    n, rotulos, stats, _ = cv2.connectedComponentsWithStats(unido, connectivity=8)

    logos: list[Logo] = []
    for i in range(1, n):
        regiao = (rotulos == i) & (solido > 0)
        area = int(regiao.sum())
        if area < AREA_MINIMA:
            continue
        ys, xs = np.nonzero(regiao)
        x0, x1 = max(0, xs.min() - 6), min(w, xs.max() + 7)
        y0, y1 = max(0, ys.min() - 6), min(h, ys.max() + 7)
        if x1 - x0 < 14 or y1 - y0 < 10:
            continue
        fino = min(xs.max() - xs.min(), ys.max() - ys.min()) < 8
        na_borda = xs.min() <= 2 or ys.min() <= 2 or xs.max() >= w - 3 or ys.max() >= h - 3
        if fino and na_borda:
            continue  # resize/border artefact, not a logo
        recorte = regiao[y0:y1, x0:x1].astype(np.uint8) * 255
        recorte = cv2.dilate(
            recorte, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        )
        logos.append(
            Logo(
                bbox=(x0, y0, x1, y1),
                mascara=recorte > 0,
                gx=med_gx[y0:y1, x0:x1].copy(),
                gy=med_gy[y0:y1, x0:x1].copy(),
                peso=bordas[y0:y1, x0:x1].copy(),
            )
        )

    coberto = sum(int(l.mascara.sum()) for l in logos)
    if coberto > h * w * COBERTURA_MAXIMA:
        return []  # photos too similar to each other: nothing trustworthy
    return logos


def _ncc(logo: Logo, gx: np.ndarray, gy: np.ndarray) -> float:
    """How strongly the learnt logo edges show up in one photo (-1..1)."""
    x0, y0, x1, y1 = logo.bbox
    p = logo.peso
    ix, iy = gx[y0:y1, x0:x1][p], gy[y0:y1, x0:x1][p]
    tx, ty = logo.gx[p], logo.gy[p]
    den = np.sqrt(float((ix * ix + iy * iy).sum()) * float((tx * tx + ty * ty).sum()))
    if den <= 1e-6:
        return 0.0
    return float((ix * tx + iy * ty).sum()) / den


def _campo(gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
    return np.dstack([gx, gy, np.zeros_like(gx)])


def _reduzir(a: np.ndarray) -> np.ndarray:
    return cv2.resize(a, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)


def _escalar(logo: Logo, escala: float):
    """The logo's mask, edge pixels and gradients resized by `escala`."""
    th, tw = logo.mascara.shape
    nw, nh = max(2, int(round(tw * escala))), max(2, int(round(th * escala)))
    interp = cv2.INTER_AREA if escala < 1 else cv2.INTER_LINEAR
    tgx = cv2.resize(np.where(logo.peso, logo.gx, 0).astype(np.float32), (nw, nh), interpolation=interp)
    tgy = cv2.resize(np.where(logo.peso, logo.gy, 0).astype(np.float32), (nw, nh), interpolation=interp)
    peso = cv2.resize(logo.peso.astype(np.float32), (nw, nh), interpolation=interp) > 0.3
    mascara = cv2.resize(logo.mascara.astype(np.uint8) * 255, (nw, nh), interpolation=cv2.INTER_LINEAR) > 100
    return mascara, peso, tgx, tgy


def _respostas(campos: list[np.ndarray], tgx, tgy, escala: float):
    """Mean match map of a logo, resized by `escala`, over the photos."""
    h, w = campos[0].shape[:2]
    th, tw = tgx.shape
    nw, nh = int(round(tw * escala)), int(round(th * escala))
    if nw < 12 or nh < 6 or nw >= w or nh >= h:
        return None
    interp = cv2.INTER_AREA if escala < 1 else cv2.INTER_LINEAR
    modelo = _campo(
        cv2.resize(tgx, (nw, nh), interpolation=interp),
        cv2.resize(tgy, (nw, nh), interpolation=interp),
    )
    resposta = cv2.matchTemplate(campos[0], modelo, cv2.TM_CCORR_NORMED)
    for campo in campos[1:]:
        resposta += cv2.matchTemplate(campo, modelo, cv2.TM_CCORR_NORMED)
    resposta /= len(campos)
    _, valor, _, (px, py) = cv2.minMaxLoc(resposta)
    mediana = float(np.median(resposta))
    desvio = float(np.median(np.abs(resposta - mediana))) * 1.4826 + 1e-9
    return (float(valor) - mediana) / desvio, px, py


def _buscar(campos: list[np.ndarray], campos_menores: list[np.ndarray], logo: Logo):
    """Searches a logo, at any position and scale, in photos of the same size.

    `campos` are half-resolution gradient fields (`campos_menores`, quarter).
    The match maps of all the photos are averaged, so a logo that is faint in
    each photo still stands out. Every scale is tried at quarter resolution
    and the most promising ones again at half resolution.
    Returns (significance, scale, x, y) in full-resolution pixels, or None.
    """
    if len(campos) > MAX_BUSCA:
        indices = [int(i * len(campos) / MAX_BUSCA) for i in range(MAX_BUSCA)]
        campos = [campos[i] for i in indices]
        campos_menores = [campos_menores[i] for i in indices]
    tgx = _reduzir(np.where(logo.peso, logo.gx, 0).astype(np.float32))
    tgy = _reduzir(np.where(logo.peso, logo.gy, 0).astype(np.float32))
    tgx_menor, tgy_menor = _reduzir(tgx), _reduzir(tgy)

    triagem = []
    for i, escala in enumerate(ESCALAS):
        achado = _respostas(campos_menores, tgx_menor, tgy_menor, escala)
        if achado is not None:
            triagem.append((achado[0], i))
    triagem.sort(reverse=True)
    candidatas = set()
    for _, i in triagem[:4]:
        candidatas.update(j for j in (i - 1, i, i + 1) if 0 <= j < len(ESCALAS))

    melhor = None
    for i in sorted(candidatas):
        achado = _respostas(campos, tgx, tgy, ESCALAS[i])
        if achado is not None and (melhor is None or achado[0] > melhor[0]):
            melhor = (achado[0], float(ESCALAS[i]), achado[1] * 2, achado[2] * 2)
    return melhor


def _cobertura(peso, tgx, tgy, gx, gy, x: int, y: int) -> tuple[float, int, int]:
    """Share of the logo's edge pixels that the photo reproduces, trying small
    shifts around (x, y). Returns (share, best x, best y)."""
    nh, nw = peso.shape
    h, w = gx.shape
    norma = np.hypot(tgx, tgy)
    validos = peso & (norma > 1e-3)
    if int(validos.sum()) < 30:
        return 0.0, x, y
    ux, uy = tgx[validos] / norma[validos], tgy[validos] / norma[validos]
    melhor = (0.0, x, y)
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            x0, y0 = x + dx, y + dy
            if x0 < 0 or y0 < 0 or x0 + nw > w or y0 + nh > h:
                continue
            proj = gx[y0 : y0 + nh, x0 : x0 + nw][validos] * ux + gy[y0 : y0 + nh, x0 : x0 + nw][validos] * uy
            parte = float((proj > GRADIENTE_PRESENTE).mean())
            if parte > melhor[0]:
                melhor = (parte, x0, y0)
    return melhor


# ------------------------------------------------------------------ library
def carregar_biblioteca(pasta: Optional[str]) -> list[Logo]:
    """Logos learnt in previous listings."""
    logos: list[Logo] = []
    if not pasta or not os.path.isdir(pasta):
        return logos
    for nome in sorted(os.listdir(pasta)):
        if not nome.endswith(".npz"):
            continue
        try:
            with np.load(os.path.join(pasta, nome)) as dados:
                mascara = dados["mascara"].astype(bool)
                logos.append(
                    Logo(
                        bbox=(0, 0, mascara.shape[1], mascara.shape[0]),
                        mascara=mascara,
                        gx=dados["gx"].astype(np.float32),
                        gy=dados["gy"].astype(np.float32),
                        peso=dados["peso"].astype(bool),
                        origem=nome,
                    )
                )
        except Exception:
            continue
    return logos


def _mesmo_logo(a: Logo, b: Logo) -> bool:
    """Whether two learnt logos are the same artwork (possibly at other scale)."""
    ha, wa = a.mascara.shape
    hb, wb = b.mascara.shape
    if not 0.85 < (wa / ha) / (wb / hb) < 1.18:
        return False

    def campo(logo: Logo, tamanho):
        gx = cv2.resize(np.where(logo.peso, logo.gx, 0).astype(np.float32), tamanho, interpolation=cv2.INTER_AREA)
        gy = cv2.resize(np.where(logo.peso, logo.gy, 0).astype(np.float32), tamanho, interpolation=cv2.INTER_AREA)
        return cv2.GaussianBlur(gx, (0, 0), 2), cv2.GaussianBlur(gy, (0, 0), 2)

    tamanho = (160, max(8, int(round(160 * hb / wb))))
    ax, ay = campo(a, tamanho)
    bx, by = campo(b, tamanho)
    den = np.sqrt(float((ax * ax + ay * ay).sum()) * float((bx * bx + by * by).sum()))
    return den > 1e-9 and float((ax * bx + ay * by).sum()) / den >= 0.5


def _guardar_na_biblioteca(pasta: str, logo: Logo, biblioteca: list[Logo]) -> None:
    try:
        if len(biblioteca) >= BIBLIOTECA_MAXIMO or any(_mesmo_logo(logo, b) for b in biblioteca):
            return
        os.makedirs(pasta, exist_ok=True)
        resumo = hashlib.sha1(logo.mascara.tobytes() + logo.gx.tobytes()).hexdigest()[:10]
        nome = f"logo_{resumo}.npz"
        np.savez_compressed(
            os.path.join(pasta, nome),
            mascara=logo.mascara,
            peso=logo.peso,
            gx=logo.gx.astype(np.float16),
            gy=logo.gy.astype(np.float16),
        )
        biblioteca.append(
            Logo(logo.bbox, logo.mascara, logo.gx, logo.gy, logo.peso, origem=nome)
        )
    except Exception:
        pass  # the library is a bonus; never fail a run because of it


# ------------------------------------------------------------------- driver
def _ja_coberto(mascara: np.ndarray, x0: int, y0: int, forma: np.ndarray) -> bool:
    """Whether most of a logo's shape is already masked (same logo found twice).
    Two different logos may overlap, so a partial overlap does not count."""
    regiao = mascara[y0 : y0 + forma.shape[0], x0 : x0 + forma.shape[1]]
    forma = forma[: regiao.shape[0], : regiao.shape[1]]
    total = int(forma.sum())
    return total == 0 or int((regiao[forma] > 0).sum()) > 0.5 * total


def detectar_logos(
    caminhos: list[str],
    ao_progresso: Optional[Callable[[int, int], None]] = None,
    cancelado: Optional[Callable[[], bool]] = None,
    pasta_biblioteca: Optional[str] = None,
) -> dict[str, Deteccao]:
    """Returns, for every photo, the mask of the logos found in it."""
    resultados: dict[str, Deteccao] = {c: Deteccao() for c in caminhos}
    grads: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    miniaturas: dict[str, np.ndarray] = {}
    grupos: dict[tuple[int, int], list[str]] = defaultdict(list)
    total = len(caminhos) * 2

    for i, caminho in enumerate(caminhos):
        if cancelado and cancelado():
            return resultados
        img = ler_imagem(caminho)
        if img is None:
            resultados[caminho].erro = "não foi possível ler a imagem"
        else:
            h, w = img.shape[:2]
            resultados[caminho].tamanho = (w, h)
            grads[caminho] = _gradientes(img)
            miniaturas[caminho] = cv2.resize(
                cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (24, 24), interpolation=cv2.INTER_AREA
            ).astype(np.float32)
            grupos[(h, w)].append(caminho)
        if ao_progresso:
            ao_progresso(i + 1, total)

    # 1. learn the logos of every photo size that has enough distinct photos
    distintas: dict[tuple[int, int], list[str]] = {}
    logos_por_grupo: dict[tuple[int, int], list[Logo]] = {}
    for tamanho, membros in grupos.items():
        distintas[tamanho] = _sem_repetidas(membros, miniaturas)
        if len(distintas[tamanho]) >= MIN_GRUPO:
            logos = _aprender_logos([grads[m] for m in distintas[tamanho]])
            for logo in logos:
                logo.origem = tamanho
            logos_por_grupo[tamanho] = logos

    # Logos learnt from many photos are reliable and double as templates for
    # the other photo sizes. The biggest group always counts as reliable.
    ordem = sorted(logos_por_grupo, key=lambda t: -len(distintas[t]))
    confiaveis = {
        t for i, t in enumerate(ordem) if i == 0 or len(distintas[t]) >= GRUPO_CONFIAVEL
    }
    biblioteca = carregar_biblioteca(pasta_biblioteca)
    modelos: list[Logo] = []
    for logo in [l for t in ordem if t in confiaveis for l in logos_por_grupo[t]] + biblioteca:
        # the same logo learnt twice (two photo sizes, or already in the
        # library) would only be searched twice
        if not any(_mesmo_logo(logo, m) for m in modelos):
            modelos.append(logo)
    modelos = [m for m in modelos if int(m.peso.sum()) >= PESO_MINIMO]

    # 2. find the logos of every photo
    feitos = float(len(caminhos))
    for tamanho, membros in grupos.items():
        if cancelado and cancelado():
            return resultados
        h, w = tamanho
        confiavel = tamanho in confiaveis
        mascaras = {m: np.zeros((h, w), dtype=np.uint8) for m in membros}
        contagem = {m: 0 for m in membros}
        origens = {m: "" for m in membros}
        passo = len(membros) / (len(modelos) + 1.0)

        def marcar(membro, x0, y0, forma, origem):
            regiao = mascaras[membro][y0 : y0 + forma.shape[0], x0 : x0 + forma.shape[1]]
            regiao[forma[: regiao.shape[0], : regiao.shape[1]]] = 255
            contagem[membro] += 1
            origens[membro] = origens[membro] or origem

        # logos learnt from this very group sit exactly where they were learnt
        if confiavel:
            for logo in logos_por_grupo[tamanho]:
                x0, y0, _, _ = logo.bbox
                for membro in membros:
                    if _ncc(logo, *grads[membro]) >= NCC_MINIMO:
                        marcar(membro, x0, y0, logo.mascara, "grupo")

        # logos known from the other sizes and from the library
        campos = [_campo(_reduzir(grads[m][0]), _reduzir(grads[m][1])) for m in distintas[tamanho]]
        menores = [_campo(_reduzir(c[..., 0]), _reduzir(c[..., 1])) for c in campos]
        aceitos = []
        for logo in modelos:
            if cancelado and cancelado():
                return resultados
            feitos += passo
            if ao_progresso:
                ao_progresso(int(feitos), total)
            if logo.origem == tamanho:
                continue
            achado = _buscar(campos, menores, logo)
            if achado is None:
                continue
            z, escala, x, y = achado
            forma, peso, tgx, tgy = _escalar(logo, escala)
            coberturas = {m: _cobertura(peso, tgx, tgy, *grads[m], x, y) for m in membros}
            tipica = float(np.median([coberturas[m][0] for m in distintas[tamanho]]))
            if len(campos) >= MIN_GRUPO:
                aceito = z >= GRUPO_Z and tipica >= GRUPO_COBERTURA and z * tipica >= GRUPO_PRODUTO
            else:
                aceito = z >= UNICA_Z and tipica >= UNICA_COBERTURA
            if aceito:
                aceitos.append((z * tipica, forma, coberturas))

        # strongest first, so a weaker lookalike never displaces the real logo
        for _, forma, coberturas in sorted(aceitos, key=lambda a: -a[0]):
            for membro in membros:
                cobertura, x0, y0 = coberturas[membro]
                if cobertura < COBERTURA_NA_FOTO:
                    continue
                if _ja_coberto(mascaras[membro], x0, y0, forma):
                    continue
                marcar(membro, x0, y0, forma, "modelo")

        # a small group's own findings only fill what nothing reliable covered
        if not confiavel:
            for logo in logos_por_grupo.get(tamanho, []):
                x0, y0, _, _ = logo.bbox
                for membro in membros:
                    if _ja_coberto(mascaras[membro], x0, y0, logo.mascara):
                        continue
                    if _ncc(logo, *grads[membro]) >= NCC_MINIMO:
                        marcar(membro, x0, y0, logo.mascara, "grupo")

        for membro in membros:
            if contagem[membro]:
                resultados[membro].mascara = mascaras[membro]
                resultados[membro].origem = origens[membro]
                resultados[membro].logos = contagem[membro]
        feitos = float(int(feitos + passo + 0.5))
        if ao_progresso:
            ao_progresso(min(int(feitos), total), total)

    # 3. remember the clearest logos for the next listings
    if pasta_biblioteca:
        for tamanho in confiaveis:
            if len(distintas[tamanho]) < BIBLIOTECA_FOTOS:
                continue
            for logo in logos_por_grupo[tamanho]:
                if int(logo.peso.sum()) < BIBLIOTECA_PESO:
                    continue
                x0, y0, _, _ = logo.bbox
                tipica = np.median(
                    [
                        _cobertura(logo.peso, logo.gx, logo.gy, *grads[m], x0, y0)[0]
                        for m in distintas[tamanho]
                    ]
                )
                if tipica >= BIBLIOTECA_COBERTURA:
                    _guardar_na_biblioteca(pasta_biblioteca, logo, biblioteca)

    if ao_progresso:
        ao_progresso(total, total)
    return resultados
