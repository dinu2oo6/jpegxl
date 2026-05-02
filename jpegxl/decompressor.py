"""
JPEG XL decompression engine.

Uses the same backend priority as compressor.py:
  1. pillow-jxl-plugin
  2. imagecodecs
"""

from __future__ import annotations

import io
import time
from pathlib import Path
from typing import Optional, Union

import numpy as np
from PIL import Image

from .compressor import get_backend


def decompress_from_bytes(jxl_bytes: bytes) -> tuple[np.ndarray, float]:
    """
    Decode JXL bytes into a numpy array (H, W, C) or (H, W).

    Returns (array, decode_time_ms).
    """
    backend = get_backend()

    t0 = time.perf_counter()
    if backend == "pillow_jxl":
        import pillow_jxl  # noqa: F401 — registers JXL format
        img = Image.open(io.BytesIO(jxl_bytes))
        arr = np.asarray(img)
    else:
        import imagecodecs
        arr = np.asarray(imagecodecs.jxl_decode(jxl_bytes))

    decode_ms = (time.perf_counter() - t0) * 1000
    return arr, decode_ms


def decompress_image(
    input_path: Union[str, Path],
    output_path: Optional[Union[str, Path]] = None,
    output_format: str = "PNG",
) -> tuple[Path, float]:
    """
    Decompress a .jxl file to a standard image format.

    output_format: "PNG", "JPEG", or "WEBP".
    Returns (output_path, decode_time_ms).
    """
    input_path = Path(input_path).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    if output_path is None:
        suffix = ".jpg" if output_format.upper() == "JPEG" else f".{output_format.lower()}"
        output_path = input_path.with_suffix(suffix)
    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    jxl_bytes = input_path.read_bytes()
    arr, decode_ms = decompress_from_bytes(jxl_bytes)

    img = Image.fromarray(arr)
    fmt = output_format.upper()
    save_kwargs: dict = {}

    if fmt == "JPEG":
        if img.mode == "RGBA":
            img = img.convert("RGB")
        save_kwargs = {"quality": 95, "optimize": True}
    elif fmt == "PNG":
        save_kwargs = {"compress_level": 6}
    elif fmt == "WEBP":
        save_kwargs = {"quality": 95, "method": 6}

    img.save(output_path, format=fmt, **save_kwargs)
    return output_path, decode_ms
