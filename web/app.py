"""
Flask web server for the JPEG XL Toolkit.

Endpoints:
  GET  /                        — serve UI
  POST /api/compress            — compress an image to JXL
  POST /api/decompress          — decompress a .jxl file
  POST /api/analyze             — compare two images with quality metrics
  POST /api/benchmark           — full codec benchmark
  GET  /api/download/<token>    — download a previously generated file
"""

from __future__ import annotations

import base64
import io
import os
import sys
import tempfile
import uuid
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file

# Make sure the parent directory is on the path so `jpegxl` is importable
sys.path.insert(0, str(Path(__file__).parent.parent))

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB

# In-memory store: token -> (bytes, suffix)
_store: dict[str, tuple[bytes, str]] = {}


def _stash(data: bytes, suffix: str) -> str:
    token = uuid.uuid4().hex
    _store[token] = (data, suffix)
    return token


def _fmt(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


# ─────────────────────────── routes ───────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/compress", methods=["POST"])
def api_compress():
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "No file uploaded"}), 400

    effort = int(request.form.get("effort", 7))
    distance = float(request.form.get("distance", 1.0))
    lossless = request.form.get("lossless", "false").lower() == "true"

    suffix = Path(f.filename).suffix.lower() or ".png"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        f.save(tmp.name)
        src = Path(tmp.name)

    try:
        from jpegxl.compressor import compress_to_bytes
        from jpegxl.decompressor import decompress_from_bytes
        from PIL import Image

        original_size = src.stat().st_size
        orig_bytes = src.read_bytes()

        jxl_bytes, enc_ms = compress_to_bytes(
            src, effort=effort, distance=distance, lossless=lossless
        )

        # reconstruct for preview
        recon_arr, _ = decompress_from_bytes(jxl_bytes)
        recon_img = Image.fromarray(recon_arr)
        buf = io.BytesIO()
        recon_img.save(buf, format="PNG")
        recon_png = buf.getvalue()

        # detect mime for original preview
        ext_mime = {
            ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".png": "image/png", ".webp": "image/webp",
        }
        orig_mime = ext_mime.get(suffix, "image/png")

        jxl_token = _stash(jxl_bytes, ".jxl")
        recon_token = _stash(recon_png, ".png")

        return jsonify({
            "original_size": original_size,
            "original_size_fmt": _fmt(original_size),
            "compressed_size": len(jxl_bytes),
            "compressed_size_fmt": _fmt(len(jxl_bytes)),
            "compression_ratio": round(original_size / len(jxl_bytes), 3),
            "size_reduction_pct": round((1 - len(jxl_bytes) / original_size) * 100, 1),
            "encode_time_ms": round(enc_ms, 1),
            "effort": effort,
            "distance": distance,
            "lossless": lossless,
            "original_b64": f"data:{orig_mime};base64,"
                            + base64.b64encode(orig_bytes).decode(),
            "recon_b64": "data:image/png;base64,"
                         + base64.b64encode(recon_png).decode(),
            "jxl_token": jxl_token,
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    finally:
        src.unlink(missing_ok=True)


@app.route("/api/decompress", methods=["POST"])
def api_decompress():
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "No file uploaded"}), 400

    out_fmt = request.form.get("format", "PNG").upper()
    jxl_bytes = f.read()

    try:
        from jpegxl.decompressor import decompress_from_bytes
        from PIL import Image

        arr, dec_ms = decompress_from_bytes(jxl_bytes)
        img = Image.fromarray(arr)

        if out_fmt == "JPEG" and img.mode == "RGBA":
            img = img.convert("RGB")

        buf = io.BytesIO()
        img.save(buf, format=out_fmt)
        out_bytes = buf.getvalue()

        suffix_map = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
        mime_map = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}

        token = _stash(out_bytes, suffix_map.get(out_fmt, ".png"))
        mime = mime_map.get(out_fmt, "image/png")

        h, w = arr.shape[:2]
        channels = arr.shape[2] if arr.ndim == 3 else 1
        mode = {1: "Grayscale", 3: "RGB", 4: "RGBA"}.get(channels, f"{channels}ch")

        return jsonify({
            "width": w,
            "height": h,
            "mode": mode,
            "decode_time_ms": round(dec_ms, 1),
            "jxl_size": len(jxl_bytes),
            "jxl_size_fmt": _fmt(len(jxl_bytes)),
            "output_size": len(out_bytes),
            "output_size_fmt": _fmt(len(out_bytes)),
            "format": out_fmt,
            "image_b64": f"data:{mime};base64," + base64.b64encode(out_bytes).decode(),
            "download_token": token,
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    orig_f = request.files.get("original")
    recon_f = request.files.get("reconstructed")
    if not orig_f or not recon_f:
        return jsonify({"error": "Both 'original' and 'reconstructed' files required"}), 400

    paths = []
    for fobj in (orig_f, recon_f):
        with tempfile.NamedTemporaryFile(
            delete=False, suffix=Path(fobj.filename).suffix.lower() or ".png"
        ) as tmp:
            fobj.save(tmp.name)
            paths.append(tmp.name)

    try:
        from jpegxl.quality import compute_metrics

        m = compute_metrics(paths[0], paths[1])
        return jsonify({
            "psnr": m.psnr if m.psnr != float("inf") else None,
            "psnr_label": "∞ (lossless)" if m.psnr == float("inf") else f"{m.psnr:.4f} dB",
            "ssim": round(m.ssim, 6),
            "ms_ssim": round(m.ms_ssim, 6),
            "mae": round(m.mae, 4),
            "mse": round(m.mse, 4),
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    finally:
        for p in paths:
            Path(p).unlink(missing_ok=True)


@app.route("/api/benchmark", methods=["POST"])
def api_benchmark():
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "No file uploaded"}), 400

    efforts_str = request.form.get("efforts", "1,3,5,7,9")
    distances_str = request.form.get("distances", "0.0,0.5,1.0,2.0,4.0")
    no_quality = request.form.get("no_quality", "false").lower() == "true"

    suffix = Path(f.filename).suffix.lower() or ".png"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        f.save(tmp.name)
        src = tmp.name

    try:
        effort_list = tuple(int(x.strip()) for x in efforts_str.split(",") if x.strip())
        dist_list = tuple(float(x.strip()) for x in distances_str.split(",") if x.strip())

        from jpegxl.benchmark import benchmark_image

        entries = benchmark_image(
            src,
            jxl_efforts=effort_list,
            jxl_distances=dist_list,
            include_quality_metrics=not no_quality,
        )
        return jsonify({"entries": [e.to_dict() for e in entries]})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    finally:
        Path(src).unlink(missing_ok=True)


@app.route("/api/download/<token>")
def api_download(token: str):
    if token not in _store:
        return "Not found", 404
    data, suffix = _store[token]
    mime_map = {
        ".jxl": "image/jxl", ".png": "image/png",
        ".jpg": "image/jpeg", ".webp": "image/webp",
    }
    mime = mime_map.get(suffix, "application/octet-stream")
    return send_file(
        io.BytesIO(data),
        mimetype=mime,
        as_attachment=True,
        download_name=f"output{suffix}",
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  JPEG XL Toolkit  →  http://127.0.0.1:{port}\n")
    app.run(debug=True, port=port)
