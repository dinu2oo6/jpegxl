"""
Core JPEG XL compression engine.

Backend priority:
  1. pillow-jxl-plugin  (pip install pillow-jxl-plugin)
  2. imagecodecs        (pip install imagecodecs, needs libjxl build)

Effort 1-9: lower = faster but worse ratio.
Distance 0.0-25.0: 0 = mathematically lossless, 1.0 = visually lossless,
higher = more aggressive lossy compression.
"""

from __future__ import annotations

import io
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

import numpy as np
from PIL import Image


# ─────────────────────────── backend detection ────────────────────────────────

def _get_backend() -> str:
    """Return the first available JXL backend name, or raise."""
    try:
        import pillow_jxl  # noqa: F401 — registers JXL into Pillow
        return "pillow_jxl"
    except ImportError:
        pass

    try:
        import imagecodecs
        if hasattr(imagecodecs, "jxl_encode"):
            return "imagecodecs"
    except ImportError:
        pass

    raise RuntimeError(
        "No JXL backend found.\n"
        "Install one of:\n"
        "  pip install pillow-jxl-plugin\n"
        "  pip install imagecodecs  (requires libjxl)"
    )


_BACKEND: Optional[str] = None


def get_backend() -> str:
    global _BACKEND
    if _BACKEND is None:
        _BACKEND = _get_backend()
    return _BACKEND


# ─────────────────────────── result type ──────────────────────────────────────

@dataclass
class CompressionResult:
    input_path: Optional[Path]
    output_path: Optional[Path]
    original_size: int
    compressed_size: int
    effort: int
    distance: float
    lossless: bool
    encode_time_ms: float

    @property
    def compression_ratio(self) -> float:
        return self.original_size / self.compressed_size if self.compressed_size else 0.0

    @property
    def size_reduction_pct(self) -> float:
        return (1 - self.compressed_size / self.original_size) * 100 if self.original_size else 0.0

    def to_dict(self) -> dict:
        return {
            "input_path": str(self.input_path) if self.input_path else None,
            "output_path": str(self.output_path) if self.output_path else None,
            "original_size": self.original_size,
            "compressed_size": self.compressed_size,
            "compression_ratio": round(self.compression_ratio, 3),
            "size_reduction_pct": round(self.size_reduction_pct, 2),
            "effort": self.effort,
            "distance": self.distance,
            "lossless": self.lossless,
            "encode_time_ms": round(self.encode_time_ms, 2),
        }


# ─────────────────────────── internal helpers ─────────────────────────────────

def _load_pil(src: Union[str, Path, np.ndarray, Image.Image]) -> Image.Image:
    if isinstance(src, Image.Image):
        return src
    if isinstance(src, np.ndarray):
        return Image.fromarray(src)
    img = Image.open(src)
    if img.mode not in ("RGB", "RGBA", "L"):
        img = img.convert("RGB")
    return img


def _encode_pillow_jxl(
    img: Image.Image,
    effort: int,
    distance: float,
    lossless: bool,
) -> tuple[bytes, float]:
    import pillow_jxl  # noqa: F401

    buf = io.BytesIO()
    save_kwargs: dict = {"effort": effort}
    if lossless:
        save_kwargs["lossless"] = True
    else:
        save_kwargs["distance"] = distance

    t0 = time.perf_counter()
    img.save(buf, format="JXL", **save_kwargs)
    encode_ms = (time.perf_counter() - t0) * 1000
    return buf.getvalue(), encode_ms


def _encode_imagecodecs(
    img: Image.Image,
    effort: int,
    distance: float,
    lossless: bool,
) -> tuple[bytes, float]:
    import imagecodecs

    arr = np.asarray(img)
    t0 = time.perf_counter()
    encoded = imagecodecs.jxl_encode(
        arr,
        level=effort,
        distance=0.0 if lossless else distance,
        lossless=lossless,
    )
    encode_ms = (time.perf_counter() - t0) * 1000
    return bytes(encoded), encode_ms


# ─────────────────────────── public API ───────────────────────────────────────

def compress_to_bytes(
    image: Union[np.ndarray, str, Path, Image.Image],
    effort: int = 7,
    distance: float = 1.0,
    lossless: bool = False,
) -> tuple[bytes, float]:
    """
    Compress an image to JXL bytes.

    Returns (jxl_bytes, encode_time_ms).
    Selects the best available backend automatically.
    """
    effort = max(1, min(9, effort))
    distance = max(0.0, min(25.0, distance))

    img = _load_pil(image)
    backend = get_backend()

    if backend == "pillow_jxl":
        return _encode_pillow_jxl(img, effort, distance, lossless)
    else:
        return _encode_imagecodecs(img, effort, distance, lossless)


def compress_image(
    input_path: Union[str, Path],
    output_path: Optional[Union[str, Path]] = None,
    effort: int = 7,
    distance: float = 1.0,
    lossless: bool = False,
) -> CompressionResult:
    """
    Compress a single image file to JPEG XL.

    If output_path is None, the .jxl is placed next to the source.
    """
    input_path = Path(input_path).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    if output_path is None:
        output_path = input_path.with_suffix(".jxl")
    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    original_size = input_path.stat().st_size
    jxl_bytes, encode_time_ms = compress_to_bytes(
        input_path, effort=effort, distance=distance, lossless=lossless
    )
    output_path.write_bytes(jxl_bytes)

    return CompressionResult(
        input_path=input_path,
        output_path=output_path,
        original_size=original_size,
        compressed_size=len(jxl_bytes),
        effort=effort,
        distance=distance,
        lossless=lossless,
        encode_time_ms=encode_time_ms,
    )


def batch_compress(
    input_dir: Union[str, Path],
    output_dir: Optional[Union[str, Path]] = None,
    extensions: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp"),
    effort: int = 7,
    distance: float = 1.0,
    lossless: bool = False,
    recursive: bool = False,
) -> list[CompressionResult]:
    """
    Compress all matching images in a directory.

    Failures are printed to stderr and skipped so the batch continues.
    """
    input_dir = Path(input_dir).resolve()
    if not input_dir.is_dir():
        raise NotADirectoryError(f"Not a directory: {input_dir}")

    if output_dir is None:
        output_dir = input_dir / "jxl_output"
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    glob = "**/*" if recursive else "*"
    candidates = [
        p for p in input_dir.glob(glob)
        if p.is_file() and p.suffix.lower() in extensions
    ]

    results: list[CompressionResult] = []
    for path in candidates:
        rel = path.relative_to(input_dir)
        dest = (output_dir / rel).with_suffix(".jxl")
        try:
            result = compress_image(path, dest, effort=effort, distance=distance, lossless=lossless)
            results.append(result)
        except Exception as exc:
            print(f"[WARN] Skipping {path.name}: {exc}", file=sys.stderr)

    return results
