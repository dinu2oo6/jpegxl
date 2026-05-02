"""
Image quality metrics: PSNR, SSIM, and MS-SSIM.

All functions accept numpy uint8 arrays (H, W) or (H, W, C).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Union

import numpy as np
from PIL import Image


@dataclass
class QualityMetrics:
    psnr: float       # dB; inf means identical
    ssim: float       # 0–1; 1 means identical
    ms_ssim: float    # 0–1; multi-scale SSIM
    mae: float        # mean absolute error (0–255)
    mse: float        # mean squared error

    def to_dict(self) -> dict:
        return {
            "psnr_db": round(self.psnr, 4) if self.psnr != float("inf") else "inf",
            "ssim": round(self.ssim, 6),
            "ms_ssim": round(self.ms_ssim, 6),
            "mae": round(self.mae, 4),
            "mse": round(self.mse, 4),
        }

    def summary(self) -> str:
        psnr_str = f"{self.psnr:.2f} dB" if self.psnr != float("inf") else "∞ (lossless)"
        return (
            f"PSNR={psnr_str}  SSIM={self.ssim:.4f}  "
            f"MS-SSIM={self.ms_ssim:.4f}  MAE={self.mae:.2f}"
        )


def _load_array(src: Union[np.ndarray, str, Path, Image.Image]) -> np.ndarray:
    if isinstance(src, np.ndarray):
        return src
    if isinstance(src, Image.Image):
        return np.asarray(src)
    img = Image.open(src)
    if img.mode not in ("RGB", "RGBA", "L"):
        img = img.convert("RGB")
    return np.asarray(img)


def _to_float(arr: np.ndarray) -> np.ndarray:
    return arr.astype(np.float64)


def psnr(original: np.ndarray, reconstructed: np.ndarray, max_value: float = 255.0) -> float:
    """Peak Signal-to-Noise Ratio in dB."""
    orig = _to_float(original)
    recon = _to_float(reconstructed)
    mse = np.mean((orig - recon) ** 2)
    if mse == 0.0:
        return float("inf")
    return 20.0 * np.log10(max_value / np.sqrt(mse))


def ssim(
    original: np.ndarray,
    reconstructed: np.ndarray,
    data_range: float = 255.0,
) -> float:
    """Structural Similarity Index (SSIM)."""
    from skimage.metrics import structural_similarity

    # skimage ≥0.19 uses channel_axis; older uses multichannel
    kwargs: dict = {"data_range": data_range}
    if original.ndim == 3:
        try:
            score = structural_similarity(original, reconstructed, channel_axis=2, **kwargs)
        except TypeError:
            score = structural_similarity(original, reconstructed, multichannel=True, **kwargs)
    else:
        score = structural_similarity(original, reconstructed, **kwargs)

    return float(score)


def ms_ssim(
    original: np.ndarray,
    reconstructed: np.ndarray,
    data_range: float = 255.0,
    weights: tuple[float, ...] = (0.0448, 0.2856, 0.3001, 0.2363, 0.1333),
) -> float:
    """
    Multi-Scale SSIM.

    Computed by downsampling through 5 scales and averaging SSIM with
    the standard Wang et al. (2003) weights.
    """
    from skimage.transform import resize as sk_resize

    orig = original.copy()
    recon = reconstructed.copy()
    scores = []

    for w in weights:
        s = ssim(orig, recon, data_range=data_range)
        scores.append(s ** w)

        # Halve resolution for next scale
        h, ww = orig.shape[:2]
        if h < 4 or ww < 4:
            break
        new_h, new_ww = max(h // 2, 1), max(ww // 2, 1)
        if orig.ndim == 3:
            orig = (sk_resize(orig, (new_h, new_ww, orig.shape[2]),
                              anti_aliasing=True, preserve_range=True)
                    .astype(np.uint8))
            recon = (sk_resize(recon, (new_h, new_ww, recon.shape[2]),
                               anti_aliasing=True, preserve_range=True)
                     .astype(np.uint8))
        else:
            orig = (sk_resize(orig, (new_h, new_ww),
                              anti_aliasing=True, preserve_range=True)
                    .astype(np.uint8))
            recon = (sk_resize(recon, (new_h, new_ww),
                               anti_aliasing=True, preserve_range=True)
                     .astype(np.uint8))

    return float(np.prod(scores))


def compute_metrics(
    original: Union[np.ndarray, str, Path, Image.Image],
    reconstructed: Union[np.ndarray, str, Path, Image.Image],
) -> QualityMetrics:
    """
    Compute all quality metrics between two images.

    Images are matched in size and mode before comparison;
    both are treated as uint8 0–255.
    """
    orig_arr = _load_array(original)
    recon_arr = _load_array(reconstructed)

    # Align size: crop reconstructed if larger
    h = min(orig_arr.shape[0], recon_arr.shape[0])
    w = min(orig_arr.shape[1], recon_arr.shape[1])
    orig_arr = orig_arr[:h, :w]
    recon_arr = recon_arr[:h, :w]

    # Align channel count
    if orig_arr.ndim != recon_arr.ndim:
        if orig_arr.ndim == 3 and recon_arr.ndim == 2:
            recon_arr = np.stack([recon_arr] * orig_arr.shape[2], axis=2)
        elif orig_arr.ndim == 2 and recon_arr.ndim == 3:
            orig_arr = np.stack([orig_arr] * recon_arr.shape[2], axis=2)

    psnr_val = psnr(orig_arr, recon_arr)
    ssim_val = ssim(orig_arr, recon_arr)
    ms_ssim_val = ms_ssim(orig_arr, recon_arr)

    diff = _to_float(orig_arr) - _to_float(recon_arr)
    mae_val = float(np.mean(np.abs(diff)))
    mse_val = float(np.mean(diff ** 2))

    return QualityMetrics(
        psnr=psnr_val,
        ssim=ssim_val,
        ms_ssim=ms_ssim_val,
        mae=mae_val,
        mse=mse_val,
    )
