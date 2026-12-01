from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import cv2
import numpy as np

URL_LAMA = "https://github.com/Sanster/models/releases/download/add_big_lama/big-lama.pt"
GATILHO_RECORTE = 640
MARGEM_RECORTE = 160


def caminho_modelo_lama() -> Path:
    import torch

    candidatos = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidatos.append(Path(base) / "modelos" / "big-lama.pt")
    candidatos.append(Path(__file__).resolve().parent.parent / "modelos" / "big-lama.pt")
    candidatos.append(Path(torch.hub.get_dir()) / "checkpoints" / "big-lama.pt")
    for caminho in candidatos:
        if caminho.is_file():
            return caminho
    destino = candidatos[-1]
    destino.parent.mkdir(parents=True, exist_ok=True)
    torch.hub.download_url_to_file(URL_LAMA, str(destino), progress=False)
    return destino


def _preencher(arr: np.ndarray, modulo: int = 8) -> np.ndarray:
    altura, largura = arr.shape[:2]
    extra = ((0, -altura % modulo), (0, -largura % modulo)) + ((0, 0),) * (arr.ndim - 2)
    return np.pad(arr, extra, mode="symmetric")


def _caixas(mascara: np.ndarray):
    altura, largura = mascara.shape[:2]
    _, limiar = cv2.threshold(mascara, 127, 255, 0)
    contornos, _ = cv2.findContours(limiar, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contorno in contornos:
        x, y, w, h = cv2.boundingRect(contorno)
        yield (
            min(max(x, 0), largura),
            min(max(y, 0), altura),
            min(max(x + w, 0), largura),
            min(max(y + h, 0), altura),
        )


def _recorte(forma, caixa, margem):
    alt_img, larg_img = forma[:2]
    cx, cy = (caixa[0] + caixa[2]) // 2, (caixa[1] + caixa[3]) // 2
    w = caixa[2] - caixa[0] + margem * 2
    h = caixa[3] - caixa[1] + margem * 2
    _l, _r, _t, _b = cx - w // 2, cx + w // 2, cy - h // 2, cy + h // 2
    l, r, t, b = max(_l, 0), min(_r, larg_img), max(_t, 0), min(_b, alt_img)
    if _l < 0:
        r += abs(_l)
    if _r > larg_img:
        l -= _r - larg_img
    if _t < 0:
        b += abs(_t)
    if _b > alt_img:
        t -= _b - alt_img
    return max(l, 0), max(t, 0), min(r, larg_img), min(b, alt_img)


class RemovedorLogo:
    def __init__(self):
        self._modelo = None
        self._dispositivo = None
        self.motor = ""
        self.aviso = ""
        self._trava = threading.Lock()

    def carregar(self) -> None:
        with self._trava:
            if not self.motor:
                self._carregar()

    def _carregar(self) -> None:
        try:
            import torch

            cuda = torch.cuda.is_available()
            self._dispositivo = torch.device("cuda" if cuda else "cpu")
            modelo = torch.jit.load(str(caminho_modelo_lama()), map_location="cpu")
            self._modelo = modelo.to(self._dispositivo).eval()
            self.motor = "LaMa (GPU)" if cuda else "LaMa (CPU)"
        except Exception as erro:
            self._modelo = None
            self.motor = "OpenCV"
            self.aviso = f"LaMa indisponível ({erro}); usando OpenCV, com qualidade inferior."

    def _inferir(self, rgb: np.ndarray, mascara: np.ndarray) -> np.ndarray:
        import torch

        altura, largura = rgb.shape[:2]
        imagem = _preencher(rgb).transpose(2, 0, 1).astype(np.float32) / 255.0
        marca = (_preencher(mascara) > 0).astype(np.float32)[None]
        with torch.no_grad():
            saida = self._modelo(
                torch.from_numpy(imagem)[None].to(self._dispositivo),
                torch.from_numpy(marca)[None].to(self._dispositivo),
            )
        resultado = saida[0].permute(1, 2, 0).cpu().numpy()
        resultado = np.clip(resultado * 255, 0, 255).astype(np.uint8)[:altura, :largura]
        return cv2.cvtColor(resultado, cv2.COLOR_RGB2BGR)

    def _lama(self, img_bgr: np.ndarray, mascara: np.ndarray) -> np.ndarray:
        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        if max(img_bgr.shape[:2]) <= GATILHO_RECORTE:
            return self._inferir(rgb, mascara)
        resultado = img_bgr.copy()
        for caixa in list(_caixas(mascara)):
            l, t, r, b = _recorte(img_bgr.shape, caixa, MARGEM_RECORTE)
            resultado[t:b, l:r] = self._inferir(rgb[t:b, l:r], mascara[t:b, l:r])
        return resultado

    def remover(self, img_bgr: np.ndarray, mascara: np.ndarray) -> np.ndarray:
        self.carregar()
        mascara = (mascara > 127).astype(np.uint8) * 255
        if self._modelo is None:
            return cv2.inpaint(img_bgr, mascara, 5, cv2.INPAINT_TELEA)

        with self._trava:
            resultado = self._lama(img_bgr, mascara)

        alfa = cv2.GaussianBlur(
            cv2.dilate(mascara, np.ones((5, 5), np.uint8)), (7, 7), 0
        ).astype(np.float32)[..., None] / 255.0
        return (resultado * alfa + img_bgr * (1.0 - alfa)).round().astype(np.uint8)


def salvar_imagem(caminho: str, img_bgr: np.ndarray, qualidade: int = 95) -> None:
    ext = os.path.splitext(caminho)[1].lower() or ".jpg"
    parametros: list[int] = []
    if ext in (".jpg", ".jpeg"):
        parametros = [cv2.IMWRITE_JPEG_QUALITY, qualidade]
    elif ext == ".webp":
        parametros = [cv2.IMWRITE_WEBP_QUALITY, qualidade]
    ok, dados = cv2.imencode(ext, img_bgr, parametros)
    if not ok:
        raise OSError(f"não foi possível codificar {caminho}")
    dados.tofile(caminho)


def extensao_de_saida(caminho_origem: str) -> str:
    ext = os.path.splitext(caminho_origem)[1].lower()
    return ext if ext in (".jpg", ".jpeg", ".png", ".webp") else ".jpg"
