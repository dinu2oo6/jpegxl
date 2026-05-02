"""
Benchmarking suite.

Tests JXL across effort levels and distance values, then compares against
PNG, WebP, and JPEG baselines. Results feed into MetricsCollector for
JSON export and pretty-printing.
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

import numpy as np
from PIL import Image

from .compressor import compress_to_bytes
from .decompressor import decompress_from_bytes
from .quality import compute_metrics, QualityMetrics
from .metrics import MetricsCollector, _fmt_bytes


@dataclass
class BenchmarkEntry:
    codec: str
    variant: str        # e.g. "effort=7,dist=1.0" or "quality=85"
    original_size: int
    encoded_size: int
    encode_time_ms: float
    decode_time_ms: float
    quality: Optional[QualityMetrics]

    @property
    def compression_ratio(self) -> float:
        return self.original_size / self.encoded_size if self.encoded_size else 0.0

    @property
    def size_reduction_pct(self) -> float:
        return (1 - self.encoded_size / self.original_size) * 100 if self.original_size else 0.0

    def to_dict(self) -> dict:
        d: dict = {
            "codec": self.codec,
            "variant": self.variant,
            "original_size": self.original_size,
            "encoded_size": self.encoded_size,
            "compression_ratio": round(self.compression_ratio, 3),
            "size_reduction_pct": round(self.size_reduction_pct, 2),
            "encode_time_ms": round(self.encode_time_ms, 2),
            "decode_time_ms": round(self.decode_time_ms, 2),
        }
        if self.quality:
            d["quality_metrics"] = self.quality.to_dict()
        return d


def _encode_pillow(
    arr: np.ndarray,
    fmt: str,
    save_kwargs: dict,
) -> tuple[bytes, float]:
    img = Image.fromarray(arr)
    if fmt == "JPEG" and img.mode == "RGBA":
        img = img.convert("RGB")
    buf = io.BytesIO()
    t0 = time.perf_counter()
    img.save(buf, format=fmt, **save_kwargs)
    encode_ms = (time.perf_counter() - t0) * 1000
    return buf.getvalue(), encode_ms


def _decode_pillow(data: bytes) -> tuple[np.ndarray, float]:
    t0 = time.perf_counter()
    arr = np.asarray(Image.open(io.BytesIO(data)))
    decode_ms = (time.perf_counter() - t0) * 1000
    return arr, decode_ms


def benchmark_image(
    image_path: Union[str, Path],
    jxl_efforts: tuple[int, ...] = (1, 3, 5, 7, 9),
    jxl_distances: tuple[float, ...] = (0.0, 0.5, 1.0, 2.0, 4.0),
    fixed_effort: int = 7,
    fixed_distance: float = 1.0,
    png_levels: tuple[int, ...] = (1, 6, 9),
    webp_qualities: tuple[int, ...] = (75, 85, 95),
    jpeg_qualities: tuple[int, ...] = (60, 75, 85, 95),
    include_quality_metrics: bool = True,
    progress_callback=None,
) -> list[BenchmarkEntry]:
    """
    Run a comprehensive benchmark on a single image.

    Sweeps JXL effort (at fixed_distance) and JXL distance (at fixed_effort),
    then benchmarks PNG, WebP, and JPEG baselines.
    """
    image_path = Path(image_path)
    original_size = image_path.stat().st_size
    img = Image.open(image_path)
    if img.mode not in ("RGB", "RGBA", "L"):
        img = img.convert("RGB")
    orig_arr = np.asarray(img)

    results: list[BenchmarkEntry] = []

    def _do_jxl(effort: int, distance: float, lossless: bool = False) -> BenchmarkEntry:
        variant = f"effort={effort},dist={distance:.1f}"
        if lossless:
            variant = f"effort={effort},lossless"
        encoded, enc_ms = compress_to_bytes(
            orig_arr, effort=effort, distance=distance, lossless=lossless
        )
        recon_arr, dec_ms = decompress_from_bytes(encoded)
        quality = compute_metrics(orig_arr, recon_arr) if include_quality_metrics else None
        return BenchmarkEntry(
            codec="JXL",
            variant=variant,
            original_size=original_size,
            encoded_size=len(encoded),
            encode_time_ms=enc_ms,
            decode_time_ms=dec_ms,
            quality=quality,
        )

    total = (
        len(jxl_efforts) + len(jxl_distances)
        + len(png_levels) + len(webp_qualities) + len(jpeg_qualities)
    )
    done = 0

    def _tick(label: str) -> None:
        nonlocal done
        done += 1
        if progress_callback:
            progress_callback(done, total, label)

    # JXL: sweep effort at fixed distance
    for effort in jxl_efforts:
        lossless = fixed_distance == 0.0
        entry = _do_jxl(effort, fixed_distance, lossless)
        results.append(entry)
        _tick(f"JXL effort={effort}")

    # JXL: sweep distance at fixed effort
    for dist in jxl_distances:
        lossless = dist == 0.0
        entry = _do_jxl(fixed_effort, dist, lossless)
        results.append(entry)
        _tick(f"JXL dist={dist}")

    # PNG baseline
    for level in png_levels:
        encoded, enc_ms = _encode_pillow(orig_arr, "PNG", {"compress_level": level})
        recon_arr, dec_ms = _decode_pillow(encoded)
        quality = compute_metrics(orig_arr, recon_arr) if include_quality_metrics else None
        results.append(BenchmarkEntry(
            codec="PNG",
            variant=f"compress={level}",
            original_size=original_size,
            encoded_size=len(encoded),
            encode_time_ms=enc_ms,
            decode_time_ms=dec_ms,
            quality=quality,
        ))
        _tick(f"PNG level={level}")

    # WebP baseline
    for q in webp_qualities:
        encoded, enc_ms = _encode_pillow(orig_arr, "WEBP", {"quality": q, "method": 6})
        recon_arr, dec_ms = _decode_pillow(encoded)
        quality = compute_metrics(orig_arr, recon_arr) if include_quality_metrics else None
        results.append(BenchmarkEntry(
            codec="WebP",
            variant=f"quality={q}",
            original_size=original_size,
            encoded_size=len(encoded),
            encode_time_ms=enc_ms,
            decode_time_ms=dec_ms,
            quality=quality,
        ))
        _tick(f"WebP q={q}")

    # JPEG baseline
    for q in jpeg_qualities:
        arr_for_jpeg = orig_arr
        if arr_for_jpeg.ndim == 3 and arr_for_jpeg.shape[2] == 4:
            arr_for_jpeg = arr_for_jpeg[:, :, :3]
        encoded, enc_ms = _encode_pillow(arr_for_jpeg, "JPEG", {"quality": q, "optimize": True})
        recon_arr, dec_ms = _decode_pillow(encoded)
        # align channel count for metrics
        ref = orig_arr[:, :, :3] if orig_arr.ndim == 3 and orig_arr.shape[2] == 4 else orig_arr
        quality = compute_metrics(ref, recon_arr) if include_quality_metrics else None
        results.append(BenchmarkEntry(
            codec="JPEG",
            variant=f"quality={q}",
            original_size=original_size,
            encoded_size=len(encoded),
            encode_time_ms=enc_ms,
            decode_time_ms=dec_ms,
            quality=quality,
        ))
        _tick(f"JPEG q={q}")

    return results


def run_benchmark(
    image_path: Union[str, Path],
    output_json: Optional[Union[str, Path]] = None,
    **kwargs,
) -> tuple[list[BenchmarkEntry], MetricsCollector]:
    """
    Run benchmark and optionally save results to JSON.

    Returns (entries, collector).
    """
    entries = benchmark_image(image_path, **kwargs)
    collector = MetricsCollector()
    for entry in entries:
        collector.record_raw(entry.to_dict())

    if output_json:
        collector.save_json(output_json)

    return entries, collector


def print_benchmark_table(entries: list[BenchmarkEntry]) -> None:
    """Pretty-print benchmark results using Rich."""
    try:
        from rich.table import Table
        from rich.console import Console
        from rich import box

        console = Console()
        table = Table(
            title="Benchmark Results",
            box=box.ROUNDED,
            show_header=True,
            header_style="bold magenta",
        )
        table.add_column("Codec", style="cyan")
        table.add_column("Variant", style="dim")
        table.add_column("Size", justify="right")
        table.add_column("Ratio", justify="right", style="green")
        table.add_column("Save%", justify="right", style="green")
        table.add_column("Enc ms", justify="right")
        table.add_column("Dec ms", justify="right")
        table.add_column("PSNR dB", justify="right")
        table.add_column("SSIM", justify="right")
        table.add_column("MS-SSIM", justify="right")

        prev_codec = None
        for e in entries:
            if prev_codec and e.codec != prev_codec:
                table.add_section()
            prev_codec = e.codec

            psnr_s = ssim_s = ms_ssim_s = "—"
            if e.quality:
                psnr_v = e.quality.psnr
                psnr_s = "∞" if psnr_v == float("inf") else f"{psnr_v:.2f}"
                ssim_s = f"{e.quality.ssim:.4f}"
                ms_ssim_s = f"{e.quality.ms_ssim:.4f}"

            table.add_row(
                e.codec,
                e.variant,
                _fmt_bytes(e.encoded_size),
                f"{e.compression_ratio:.2f}×",
                f"{e.size_reduction_pct:.1f}%",
                f"{e.encode_time_ms:.1f}",
                f"{e.decode_time_ms:.1f}",
                psnr_s,
                ssim_s,
                ms_ssim_s,
            )

        console.print(table)

    except ImportError:
        for e in entries:
            print(
                f"{e.codec:6} {e.variant:25} "
                f"{_fmt_bytes(e.encoded_size):10} "
                f"{e.compression_ratio:.2f}x  "
                f"enc={e.encode_time_ms:.1f}ms"
            )
