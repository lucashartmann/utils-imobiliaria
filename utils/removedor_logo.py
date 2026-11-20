"""Erases masked regions from photos with LaMa (through IOPaint), in-process.

The model is loaded once and reused for every photo, instead of spawning
`iopaint run` per image. Falls back to OpenCV inpainting when IOPaint/torch
are not available.
"""

from __future__ import annotations

import os
from typing import Optional

import cv2
import numpy as np


class RemovedorLogo:
    def __init__(self):
        self._modelo = None
        self._config = None
        self.motor = ""  # human readable: "LaMa (GPU)", "LaMa (CPU)", "OpenCV"
        self.aviso = ""

    def carregar(self) -> None:
        if self.motor:
            return
        try:
            import torch
            from iopaint.model_manager import ModelManager
            from iopaint.schema import HDStrategy, InpaintRequest

            cuda = torch.cuda.is_available()
            self._modelo = ModelManager(
                name="lama", device=torch.device("cuda" if cuda else "cpu")
            )
            # only the area around each logo goes through the model, at native
            # resolution; the rest of the photo is left untouched
            self._config = InpaintRequest(
                hd_strategy=HDStrategy.CROP,
                hd_strategy_crop_trigger_size=640,
                hd_strategy_crop_margin=160,
            )
            self.motor = "LaMa (GPU)" if cuda else "LaMa (CPU)"
        except Exception as erro:  # IOPaint missing or model failed to load
            self._modelo = None
            self.motor = "OpenCV"
            self.aviso = f"IOPaint indisponível ({erro}); usando OpenCV, com qualidade inferior."

    def remover(self, img_bgr: np.ndarray, mascara: np.ndarray) -> np.ndarray:
        """Returns the photo (BGR) with the masked area repainted."""
        self.carregar()
        mascara = (mascara > 127).astype(np.uint8) * 255
        if self._modelo is None:
            return cv2.inpaint(img_bgr, mascara, 5, cv2.INPAINT_TELEA)

        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        resultado = self._modelo(rgb, mascara, self._config)  # BGR
        resultado = np.ascontiguousarray(resultado[:, :, :3]).astype(np.uint8)

        # keep every pixel outside the (slightly feathered) mask exactly as it was
        alfa = cv2.GaussianBlur(
            cv2.dilate(mascara, np.ones((5, 5), np.uint8)), (7, 7), 0
        ).astype(np.float32)[..., None] / 255.0
        return (resultado * alfa + img_bgr * (1.0 - alfa)).round().astype(np.uint8)


def salvar_imagem(caminho: str, img_bgr: np.ndarray, qualidade: int = 95) -> None:
    """Writes an image keeping the format given by the extension (unicode-safe)."""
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
