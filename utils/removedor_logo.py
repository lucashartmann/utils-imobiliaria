from __future__ import annotations

import os
import threading
from typing import Optional

import cv2
import numpy as np


class RemovedorLogo:
    def __init__(self):
        self._modelo = None
        self._config = None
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
            from iopaint.model_manager import ModelManager
            from iopaint.schema import HDStrategy, InpaintRequest

            cuda = torch.cuda.is_available()
            self._modelo = ModelManager(
                name="lama", device=torch.device("cuda" if cuda else "cpu")
            )
            self._config = InpaintRequest(
                hd_strategy=HDStrategy.CROP,
                hd_strategy_crop_trigger_size=640,
                hd_strategy_crop_margin=160,
            )
            self.motor = "LaMa (GPU)" if cuda else "LaMa (CPU)"
        except Exception as erro:
            self._modelo = None
            self.motor = "OpenCV"
            self.aviso = f"IOPaint indisponível ({erro}); usando OpenCV, com qualidade inferior."

    def remover(self, img_bgr: np.ndarray, mascara: np.ndarray) -> np.ndarray:
        self.carregar()
        mascara = (mascara > 127).astype(np.uint8) * 255
        if self._modelo is None:
            return cv2.inpaint(img_bgr, mascara, 5, cv2.INPAINT_TELEA)

        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        with self._trava:
            resultado = self._modelo(rgb, mascara, self._config)
        resultado = np.ascontiguousarray(resultado[:, :, :3]).astype(np.uint8)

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
