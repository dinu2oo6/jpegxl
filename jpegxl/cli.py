"""
Command-line interface for the JPEG XL toolkit.

Sub-commands
------------
  compress    Compress one image to .jxl
  decompress  Decompress a .jxl back to a standard format
  batch       Compress all images in a directory
  analyze     Compare two images with quality metrics
  benchmark   Benchmark JXL vs PNG / WebP / JPEG on one image
  info        Print metadata about a .jxl file
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

console = Console()


# ─────────────────────────── helpers ──────────────────────────────────────────

def _echo_result(result, label: str = "Compressed") -> None:
    from .metrics import _fmt_bytes

    ratio = result.compression_ratio
    save = result.size_reduction_pct
    time_ms = result.encode_time_ms

    console.print(
        Panel(
            Text.from_markup(
                f"[bold green]{label}[/bold green]\n"
                f"  Input:  [cyan]{result.input_path}[/cyan]\n"
                f"  Output: [cyan]{result.output_path}[/cyan]\n"
                f"  Original: [yellow]{_fmt_bytes(result.original_size)}[/yellow]  →  "
                f"JXL: [yellow]{_fmt_bytes(result.compressed_size)}[/yellow]\n"
                f"  Ratio: [bold]{ratio:.2f}×[/bold]  |  "
                f"Saved: [bold]{save:.1f}%[/bold]  |  "
                f"Effort: {result.effort}  |  "
                f"Distance: {result.distance}  |  "
                f"Time: {time_ms:.0f} ms"
            ),
            title="JPEG XL Toolkit",
        )
    )


def _check_jxl_support() -> None:
    try:
        from .compressor import get_backend
        get_backend()
    except RuntimeError as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}", style="red")
        sys.exit(1)


# ─────────────────────────── CLI root ─────────────────────────────────────────

@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option("1.0.0", "-V", "--version")
def cli():
    """JPEG XL compression toolkit — compress, analyze, and benchmark images."""


# ─────────────────────────── compress ─────────────────────────────────────────

@cli.command()
@click.argument("input_path", type=click.Path(exists=True, dir_okay=False))
@click.argument("output_path", type=click.Path(), required=False, default=None)
@click.option("-e", "--effort", default=7, show_default=True,
              help="Encoder effort (1=fast/worse … 9=slow/best).", type=click.IntRange(1, 9))
@click.option("-d", "--distance", default=1.0, show_default=True,
              help="Psychovisual distance (0=lossless, 1=visually lossless, higher=smaller).",
              type=click.FloatRange(0.0, 15.0))
@click.option("--lossless", is_flag=True, default=False,
              help="Force mathematically lossless compression (overrides --distance).")
@click.option("--analyze", is_flag=True, default=False,
              help="After compression, decompress and report quality metrics.")
@click.option("--json", "json_out", type=click.Path(), default=None,
              help="Save metrics to this JSON file.")
def compress(input_path, output_path, effort, distance, lossless, analyze, json_out):
    """Compress INPUT_PATH to JPEG XL.

    OUTPUT_PATH defaults to the input file with a .jxl extension.

    \b
    Examples
    --------
      jxl compress photo.png
      jxl compress photo.png photo.jxl -e 7 -d 1.0
      jxl compress photo.png --lossless --analyze
    """
    _check_jxl_support()
    from .compressor import compress_image
    from .decompressor import decompress_from_bytes
    from .quality import compute_metrics
    from .metrics import MetricsCollector

    try:
        result = compress_image(
            input_path, output_path,
            effort=effort, distance=distance, lossless=lossless,
        )
    except Exception as exc:
        console.print(f"[red]Compression failed:[/red] {exc}")
        sys.exit(1)

    _echo_result(result)

    quality = None
    if analyze:
        console.print("[dim]Running quality analysis…[/dim]")
        try:
            jxl_bytes = result.output_path.read_bytes()
            recon_arr, _ = decompress_from_bytes(jxl_bytes)
            quality = compute_metrics(input_path, recon_arr)
            console.print(f"  Quality → [bold]{quality.summary()}[/bold]")
        except Exception as exc:
            console.print(f"[yellow]Quality analysis failed:[/yellow] {exc}")

    if json_out:
        collector = MetricsCollector()
        collector.record(result, quality)
        saved = collector.save_json(json_out)
        console.print(f"  Metrics saved → [cyan]{saved}[/cyan]")


# ─────────────────────────── decompress ───────────────────────────────────────

@cli.command()
@click.argument("input_path", type=click.Path(exists=True, dir_okay=False))
@click.argument("output_path", type=click.Path(), required=False, default=None)
@click.option("-f", "--format", "output_format", default="PNG", show_default=True,
              type=click.Choice(["PNG", "JPEG", "WEBP"], case_sensitive=False),
              help="Output image format.")
def decompress(input_path, output_path, output_format):
    """Decompress a .jxl file back to a standard image format.

    \b
    Examples
    --------
      jxl decompress photo.jxl
      jxl decompress photo.jxl out.png -f PNG
    """
    _check_jxl_support()
    from .decompressor import decompress_image
    from .metrics import _fmt_bytes

    try:
        out_path, decode_ms = decompress_image(
            input_path, output_path, output_format=output_format.upper()
        )
    except Exception as exc:
        console.print(f"[red]Decompression failed:[/red] {exc}")
        sys.exit(1)

    size = out_path.stat().st_size
    console.print(
        f"[green]Decompressed[/green] → [cyan]{out_path}[/cyan]  "
        f"({_fmt_bytes(size)}, {decode_ms:.0f} ms)"
    )


# ─────────────────────────── batch ────────────────────────────────────────────

@cli.command()
@click.argument("input_dir", type=click.Path(exists=True, file_okay=False))
@click.option("-o", "--output-dir", type=click.Path(), default=None,
              help="Output directory (default: <input_dir>/jxl_output).")
@click.option("-e", "--effort", default=7, show_default=True, type=click.IntRange(1, 9))
@click.option("-d", "--distance", default=1.0, show_default=True, type=click.FloatRange(0.0, 15.0))
@click.option("--lossless", is_flag=True, default=False)
@click.option("-r", "--recursive", is_flag=True, default=False,
              help="Recurse into sub-directories.")
@click.option("--ext", multiple=True, default=(".jpg", ".jpeg", ".png", ".webp"),
              show_default=True, help="File extensions to include (repeatable).")
@click.option("--json", "json_out", type=click.Path(), default=None,
              help="Save per-file metrics to JSON.")
def batch(input_dir, output_dir, effort, distance, lossless, recursive, ext, json_out):
    """Compress all matching images in INPUT_DIR to JPEG XL.

    \b
    Examples
    --------
      jxl batch ./images/
      jxl batch ./images/ -o ./compressed/ -e 7 -d 1.0 -r
      jxl batch ./images/ --ext .png --ext .jpg --json metrics.json
    """
    _check_jxl_support()
    from .compressor import batch_compress
    from .metrics import MetricsCollector, _fmt_bytes

    try:
        from tqdm import tqdm
        _tqdm_available = True
    except ImportError:
        _tqdm_available = False

    console.print(f"[bold]Batch compressing[/bold] [cyan]{input_dir}[/cyan]")
    console.print(
        f"  effort={effort}  distance={distance}  lossless={lossless}  "
        f"recursive={recursive}  extensions={list(ext)}"
    )

    extensions = tuple(e if e.startswith(".") else f".{e}" for e in ext)

    try:
        results = batch_compress(
            input_dir, output_dir,
            extensions=extensions,
            effort=effort, distance=distance, lossless=lossless,
            recursive=recursive,
        )
    except Exception as exc:
        console.print(f"[red]Batch failed:[/red] {exc}")
        sys.exit(1)

    if not results:
        console.print("[yellow]No images found or all conversions failed.[/yellow]")
        return

    total_orig = sum(r.original_size for r in results)
    total_comp = sum(r.compressed_size for r in results)
    overall_ratio = total_orig / total_comp if total_comp else 0
    total_time = sum(r.encode_time_ms for r in results)

    console.print(
        f"\n[green]Done.[/green] {len(results)} files  |  "
        f"{_fmt_bytes(total_orig)} → {_fmt_bytes(total_comp)}  "
        f"({overall_ratio:.2f}×, {(1-total_comp/total_orig)*100:.1f}% smaller)  "
        f"| {total_time/1000:.1f} s total"
    )

    if json_out:
        collector = MetricsCollector()
        for r in results:
            collector.record(r)
        saved = collector.save_json(json_out)
        console.print(f"  Metrics saved → [cyan]{saved}[/cyan]")


# ─────────────────────────── analyze ──────────────────────────────────────────

@cli.command()
@click.argument("original", type=click.Path(exists=True, dir_okay=False))
@click.argument("reconstructed", type=click.Path(exists=True, dir_okay=False))
@click.option("--json", "json_out", type=click.Path(), default=None)
def analyze(original, reconstructed, json_out):
    """Compare two images and report PSNR, SSIM, and MS-SSIM.

    ORIGINAL is the reference image; RECONSTRUCTED is the (de)compressed version.

    \b
    Examples
    --------
      jxl analyze photo.png photo_reconstructed.png
      jxl analyze original.png decoded.png --json quality.json
    """
    from .quality import compute_metrics

    console.print(f"[dim]Loading images…[/dim]")
    try:
        metrics = compute_metrics(original, reconstructed)
    except Exception as exc:
        console.print(f"[red]Analysis failed:[/red] {exc}")
        sys.exit(1)

    psnr_s = (
        "∞ (lossless)" if metrics.psnr == float("inf")
        else f"{metrics.psnr:.4f} dB"
    )
    console.print(
        Panel(
            Text.from_markup(
                f"[bold]Quality Analysis[/bold]\n"
                f"  Reference:     [cyan]{original}[/cyan]\n"
                f"  Reconstructed: [cyan]{reconstructed}[/cyan]\n\n"
                f"  [bold]PSNR[/bold]    = {psnr_s}\n"
                f"  [bold]SSIM[/bold]    = {metrics.ssim:.6f}\n"
                f"  [bold]MS-SSIM[/bold] = {metrics.ms_ssim:.6f}\n"
                f"  [bold]MAE[/bold]     = {metrics.mae:.4f}\n"
                f"  [bold]MSE[/bold]     = {metrics.mse:.4f}"
            ),
            title="JPEG XL Toolkit — Analyze",
        )
    )

    if json_out:
        out = {
            "original": str(original),
            "reconstructed": str(reconstructed),
            "metrics": metrics.to_dict(),
        }
        Path(json_out).write_text(json.dumps(out, indent=2))
        console.print(f"  Saved → [cyan]{json_out}[/cyan]")


# ─────────────────────────── benchmark ────────────────────────────────────────

@cli.command()
@click.argument("image_path", type=click.Path(exists=True, dir_okay=False))
@click.option("--efforts", default="1,3,5,7,9", show_default=True,
              help="Comma-separated JXL effort levels to test.")
@click.option("--distances", default="0.0,0.5,1.0,2.0,4.0", show_default=True,
              help="Comma-separated JXL distance values to test.")
@click.option("--fixed-effort", default=7, show_default=True, type=click.IntRange(1, 9),
              help="Fixed effort used when sweeping distances.")
@click.option("--fixed-distance", default=1.0, show_default=True, type=click.FloatRange(0.0, 15.0),
              help="Fixed distance used when sweeping efforts.")
@click.option("--no-quality", is_flag=True, default=False,
              help="Skip quality metric computation (faster).")
@click.option("--json", "json_out", type=click.Path(), default=None,
              help="Save benchmark results to JSON.")
def benchmark(image_path, efforts, distances, fixed_effort, fixed_distance, no_quality, json_out):
    """Benchmark JXL compression on IMAGE_PATH vs PNG, WebP, and JPEG.

    Sweeps effort levels and distance values, then measures file size,
    compression ratio, encode/decode speed, PSNR, and SSIM.

    \b
    Examples
    --------
      jxl benchmark photo.png
      jxl benchmark photo.png --efforts 1,5,9 --distances 0.5,1.0,2.0
      jxl benchmark photo.png --no-quality --json results.json
    """
    _check_jxl_support()
    from .benchmark import benchmark_image, print_benchmark_table
    from .metrics import MetricsCollector

    try:
        effort_list = tuple(int(x.strip()) for x in efforts.split(","))
        dist_list = tuple(float(x.strip()) for x in distances.split(","))
    except ValueError:
        console.print("[red]Invalid efforts or distances. Use comma-separated numbers.[/red]")
        sys.exit(1)

    console.print(
        f"[bold]Benchmarking[/bold] [cyan]{image_path}[/cyan]\n"
        f"  JXL efforts:   {effort_list}\n"
        f"  JXL distances: {dist_list}\n"
        f"  Quality metrics: {'off' if no_quality else 'on'}"
    )

    try:
        from tqdm import tqdm

        _pbar = tqdm(total=1, desc="Running", unit="codec", leave=False)

        def _progress(done, total, label):
            _pbar.total = total
            _pbar.n = done - 1
            _pbar.set_description(label)
            _pbar.update(1)

        entries = benchmark_image(
            image_path,
            jxl_efforts=effort_list,
            jxl_distances=dist_list,
            fixed_effort=fixed_effort,
            fixed_distance=fixed_distance,
            include_quality_metrics=not no_quality,
            progress_callback=_progress,
        )
        _pbar.close()

    except ImportError:
        console.print("[dim]tqdm not installed — running without progress bar[/dim]")
        entries = benchmark_image(
            image_path,
            jxl_efforts=effort_list,
            jxl_distances=dist_list,
            fixed_effort=fixed_effort,
            fixed_distance=fixed_distance,
            include_quality_metrics=not no_quality,
        )

    print_benchmark_table(entries)

    if json_out:
        collector = MetricsCollector()
        for e in entries:
            collector.record_raw(e.to_dict())
        saved = collector.save_json(json_out)
        console.print(f"\nBenchmark saved → [cyan]{saved}[/cyan]")


# ─────────────────────────── info ─────────────────────────────────────────────

@cli.command()
@click.argument("jxl_path", type=click.Path(exists=True, dir_okay=False))
def info(jxl_path):
    """Print metadata about a .jxl file by decoding its header.

    \b
    Examples
    --------
      jxl info photo.jxl
    """
    _check_jxl_support()
    from .decompressor import decompress_from_bytes
    from .metrics import _fmt_bytes

    path = Path(jxl_path)
    file_size = path.stat().st_size
    jxl_bytes = path.read_bytes()

    try:
        arr, decode_ms = decompress_from_bytes(jxl_bytes)
    except Exception as exc:
        console.print(f"[red]Could not decode file:[/red] {exc}")
        sys.exit(1)

    h, w = arr.shape[:2]
    channels = arr.shape[2] if arr.ndim == 3 else 1
    mode = {1: "Grayscale", 3: "RGB", 4: "RGBA"}.get(channels, f"{channels} channels")

    console.print(
        Panel(
            Text.from_markup(
                f"  File:       [cyan]{path}[/cyan]\n"
                f"  File size:  [yellow]{_fmt_bytes(file_size)}[/yellow]\n"
                f"  Resolution: [bold]{w} × {h}[/bold] px\n"
                f"  Mode:       {mode}\n"
                f"  Megapixels: {w * h / 1_000_000:.2f} MP\n"
                f"  Decode time: {decode_ms:.0f} ms"
            ),
            title="JPEG XL File Info",
        )
    )


if __name__ == "__main__":
    cli()
