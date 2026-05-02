# JPEG XL Toolkit

A production-grade Python toolkit for **JPEG XL (JXL)** image compression, benchmarking, and quality analysis. Includes a full CLI, a REST API server, and an interactive web UI.

---

## Table of Contents

1. [What is JPEG XL?](#what-is-jpeg-xl)
2. [Why JPEG XL?](#why-jpeg-xl)
3. [Project Architecture](#project-architecture)
4. [Key Concepts Explained](#key-concepts-explained)
   - [Effort (1–9)](#effort-19)
   - [Distance (0–25)](#distance-025)
   - [Lossless vs Lossy](#lossless-vs-lossy)
   - [Backend Abstraction](#backend-abstraction)
5. [Quality Metrics Explained](#quality-metrics-explained)
   - [PSNR](#psnr-peak-signal-to-noise-ratio)
   - [SSIM](#ssim-structural-similarity-index)
   - [MS-SSIM](#ms-ssim-multi-scale-ssim)
   - [MAE](#mae-mean-absolute-error)
   - [MSE](#mse-mean-squared-error)
6. [Benchmarking](#benchmarking)
7. [Installation](#installation)
8. [CLI Usage](#cli-usage)
9. [Web UI Usage](#web-ui-usage)
10. [Python API](#python-api)
11. [Project Structure](#project-structure)
12. [Understanding the Output](#understanding-the-output)

---

## What is JPEG XL?

**JPEG XL** (`.jxl`) is a next-generation image format developed by the JPEG committee. It was finalized in 2022 and is designed to replace JPEG, PNG, WebP, and even HEIC in most use cases.

Key highlights:
- **Backward compatible** with JPEG: existing JPEG files can be re-encoded to JXL with no quality loss and ~20% smaller size (and perfectly re-decoded back to the original JPEG bytes)
- **True lossless compression** for archiving (PNG replacement)
- **Perceptually superior lossy compression** — better quality at the same file size compared to WebP and JPEG
- **Wide color gamut** support (HDR, Rec. 2100, PQ/HLG)
- **Fast progressive decoding** for web delivery
- **Animations** and **alpha channel** support

---

## Why JPEG XL?

| Format | Lossy Quality | Lossless | HDR | Progressive | Browser Support |
|--------|---------------|----------|-----|-------------|-----------------|
| JPEG   | Baseline      | No       | No  | Partial     | Universal       |
| PNG    | N/A           | Yes      | No  | No          | Universal       |
| WebP   | ~30% better than JPEG | Yes | No | Yes | Broad |
| HEIC   | ~40% better than JPEG | No | Yes | No | Apple only |
| **JXL** | **~50% better than JPEG** | **Yes** | **Yes** | **Yes** | Growing |

At the same perceptual quality:
- JXL files are **~40–50% smaller** than JPEG
- JXL lossless files are **~15–20% smaller** than PNG
- JXL files are **~10–15% smaller** than WebP at comparable quality

---

## Project Architecture

```
jpegxl/
├── jpegxl/               ← Core Python package
│   ├── __init__.py       ← Public API surface
│   ├── compressor.py     ← Compression engine (effort, distance, lossless)
│   ├── decompressor.py   ← Decompression engine (JXL → PNG/JPEG/WebP)
│   ├── quality.py        ← Quality metrics (PSNR, SSIM, MS-SSIM, MAE, MSE)
│   ├── metrics.py        ← Session-based metrics collection & JSON export
│   ├── benchmark.py      ← Codec benchmarking suite (JXL vs PNG vs WebP vs JPEG)
│   └── cli.py            ← Click-based CLI with Rich formatting
│
├── web/
│   ├── app.py            ← Flask REST API (compress, decompress, analyze, benchmark)
│   └── templates/
│       └── index.html    ← Interactive dark-theme web UI (Chart.js, drag-and-drop)
│
├── setup.py              ← Package definition & `jxl` CLI entry point
└── requirements.txt      ← Python dependencies
```

### Data Flow

```
Input Image (PNG/JPEG/WebP)
        │
        ▼
  compressor.py ──────────────────────────────────┐
  [effort + distance + lossless]                  │
        │                                          │
        ▼                                          ▼
   .jxl file                              CompressionResult
  (smaller file)                         (size, ratio, time)
        │
        ▼
  decompressor.py
  [JXL → PNG/JPEG/WebP]
        │
        ▼
  quality.py
  [compare original vs decoded]
        │
        ▼
  QualityMetrics
  (PSNR, SSIM, MS-SSIM, MAE, MSE)
        │
        ▼
  metrics.py
  [session aggregation + JSON export]
```

---

## Key Concepts Explained

### Effort (1–9)

**Effort** controls the **encoder's computational budget** — how hard it works to find the best compression.

| Effort | Speed | Quality | Use Case |
|--------|-------|---------|----------|
| 1      | Fastest (~0.2s/MP) | Lowest | Live streaming, real-time encoding |
| 3      | Fast (~0.5s/MP)    | Good   | Web serving, bulk conversion |
| 5      | Medium (~1.5s/MP)  | Better | General purpose (default) |
| 7      | Slow (~5s/MP)      | High   | Photography, archiving |
| 9      | Slowest (~20s/MP)  | Best   | Master archives, publishing |

- Higher effort = **more CPU time**, but **smaller file** at the **same quality**
- The improvement from effort 7→9 is typically only 1–3% file size reduction
- **Recommended default: 7** for good balance between speed and quality

### Distance (0–25)

**Distance** is JXL's psychovisual quality setting — it controls **how far** the encoded image is allowed to deviate from the original, as perceived by the human visual system (using the Butteraugli metric).

| Distance | Quality | Description |
|----------|---------|-------------|
| 0.0      | Lossless | Mathematically identical to original |
| 0.5      | Visually lossless | Differences invisible at normal viewing distance |
| 1.0      | Very high quality | Practically indistinguishable from original |
| 2.0      | High quality | Slight differences only on close inspection |
| 4.0      | Medium quality | Visible artifacts, good for thumbnails |
| 10.0+    | Low quality | Heavy compression, significant quality loss |

- Lower distance = **better quality**, **larger file**
- Distance 0 is true lossless (ignores effort in the standard sense)
- **Recommended default: 1.0** (visually lossless for most photos)

> Unlike JPEG's quality scale (0–100, higher = better), JXL's distance is an error scale (lower = better quality).

### Lossless vs Lossy

| Mode | How it Works | Best For | Typical Ratio vs PNG |
|------|-------------|----------|----------------------|
| **Lossless** | Exact pixel reproduction | Screenshots, artwork, archives | 0.75–0.85× (15–25% smaller) |
| **Lossy** (distance > 0) | Perceptual approximation | Photos, video frames | 0.3–0.5× (50–70% smaller) |

### Backend Abstraction

The toolkit supports two JXL encoding backends and auto-selects the best available:

1. **`pillow-jxl-plugin`** (preferred) — Pre-built binary wheels, easy to install via pip, works on macOS/Windows/Linux without system dependencies.
2. **`imagecodecs`** (fallback) — Alternative backend that requires `libjxl` to be compiled/installed at the system level.

Both backends produce identical output for the same parameters. The backend is selected at import time via `get_backend()`.

---

## Quality Metrics Explained

After compressing and decompressing an image, the toolkit compares the original and the decoded version using five metrics. These measure **how much quality was lost** during compression.

### PSNR (Peak Signal-to-Noise Ratio)

**What it measures:** The ratio of the maximum possible signal power to the power of corrupting noise (errors introduced by compression).

**Formula:**
```
PSNR = 10 × log₁₀(MAX² / MSE)
```
where `MAX = 255` for 8-bit images and `MSE` is the Mean Squared Error.

**Scale:** Measured in **decibels (dB)**

| PSNR (dB) | Perceptual Quality |
|-----------|--------------------|
| ∞ (Infinity) | Lossless — pixel-identical |
| ≥ 50 dB | Visually indistinguishable from original |
| 40–50 dB | Very high quality, minor differences |
| 30–40 dB | Good quality, small visible differences |
| 20–30 dB | Moderate quality, visible degradation |
| < 20 dB  | Poor quality, heavy artifacts |

**Limitation:** PSNR correlates poorly with perceived quality for very different types of distortions. It's best used to compare the **same algorithm at different settings**, not different algorithms.

### SSIM (Structural Similarity Index)

**What it measures:** How similar the **structures** (luminance, contrast, and structural patterns) of two images are, modeled after the human visual system.

**Formula:** Compares local windows (11×11 pixels) across three components:
```
SSIM(x, y) = [l(x,y)]^α × [c(x,y)]^β × [s(x,y)]^γ
```
- `l` = luminance comparison
- `c` = contrast comparison  
- `s` = structure comparison

**Scale:** 0.0 to 1.0

| SSIM | Quality |
|------|---------|
| 1.0  | Identical |
| > 0.99 | Excellent — visually indistinguishable |
| 0.95–0.99 | Very good |
| 0.90–0.95 | Good |
| 0.80–0.90 | Fair — visible differences |
| < 0.80 | Poor |

**Advantage over PSNR:** Better matches human perception because it considers structural information, not just pixel-level differences.

**Note:** For RGB images, SSIM is computed per-channel and averaged.

### MS-SSIM (Multi-Scale SSIM)

**What it measures:** An improved version of SSIM computed at **5 different scales** (resolutions) simultaneously. This mimics how the human visual system evaluates images at different viewing distances.

**How it works:**
1. Compute SSIM at the original resolution (scale 1)
2. Downsample by factor 2 (scale 2)
3. Repeat until scale 5
4. Combine using Wang et al. (2003) weights: `[0.0448, 0.2856, 0.3001, 0.2363, 0.1333]`

**Scale:** 0.0 to 1.0 (same interpretation as SSIM, but more accurate for real-world images)

**Why use it:** MS-SSIM is more robust than SSIM and tends to correlate better with human quality ratings across diverse image types.

### MAE (Mean Absolute Error)

**What it measures:** The average absolute difference between corresponding pixels.

**Formula:**
```
MAE = (1/N) × Σ |original[i] - decoded[i]|
```

**Scale:** 0 to 255 (pixel intensity units)

| MAE | Quality |
|-----|---------|
| 0.0 | Lossless |
| < 1.0 | Excellent (sub-pixel error) |
| 1–5 | Good |
| 5–15 | Fair |
| > 15 | Poor |

**Use:** Simple, interpretable, but less perceptually meaningful than SSIM.

### MSE (Mean Squared Error)

**What it measures:** The average of squared differences between pixels. Penalizes large errors more heavily than MAE.

**Formula:**
```
MSE = (1/N) × Σ (original[i] - decoded[i])²
```

**Scale:** 0 to 65025 (0 = lossless)

**Relationship to PSNR:** `PSNR = 10 × log₁₀(255² / MSE)`

**Use:** Primarily useful as a mathematical foundation for PSNR; less intuitive on its own.

---

## Benchmarking

The benchmarking suite compresses the **same image** with multiple codecs and settings, then compares the results.

### What Gets Benchmarked

| Codec | Settings Tested |
|-------|----------------|
| JXL   | Effort sweep (default: 1, 5, 9) at fixed distance; Distance sweep at fixed effort |
| PNG   | Compression levels 1, 6, 9 |
| WebP  | Quality 75, 85, 95 |
| JPEG  | Quality 60, 75, 85, 95 |

### Benchmark Metrics

For each codec/setting combination, the benchmark measures:

| Metric | Description |
|--------|-------------|
| **File Size** | Output file size in KB/MB |
| **Compression Ratio** | `original_size / compressed_size` (higher = better compression) |
| **Encode Time** | Seconds to compress the image |
| **Decode Time** | Seconds to decompress back to pixels |
| **PSNR** | Quality versus original (optional, adds time) |
| **SSIM** | Structural similarity to original (optional) |

### Reading Benchmark Results

```
Codec  Setting   Size (KB)   Ratio   Encode (s)  PSNR (dB)  SSIM
JXL    effort=9  145.2       8.2×    18.3        48.7       0.9971
JXL    effort=5  152.4       7.8×    4.1         48.5       0.9968
PNG    lvl=9     487.3       2.4×    0.8         ∞          1.0000
WebP   q=85      198.6       6.0×    0.3         44.2       0.9941
JPEG   q=85      221.7       5.4×    0.1         42.1       0.9902
```

**How to interpret:**
- JXL at effort=9 achieves 8.2× compression (vs 2.4× for lossless PNG) with PSNR=48.7 dB — nearly visually lossless
- WebP at quality=85 achieves 6.0× compression with slightly lower quality (PSNR=44.2 dB)
- Higher ratio + higher PSNR = better codec

---

## Installation

### Prerequisites

- Python 3.9 or later
- pip

### Step 1 — Clone the repository

```bash
git clone https://github.com/dinu2oo6/jpegxl.git
cd jpegxl
```

### Step 2 — Create and activate a virtual environment

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate

# Windows (PowerShell)
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### Step 3 — Install dependencies

```bash
pip install -r requirements.txt
```

> `pillow-jxl-plugin` provides pre-built binary wheels for macOS, Windows, and Linux. No system-level `libjxl` installation is required.

### Step 4 — Install the package (for the `jxl` CLI command)

```bash
pip install -e .
```

This registers the `jxl` command in your virtual environment.

### Verify installation

```bash
jxl --help
```

You should see:
```
Usage: jxl [OPTIONS] COMMAND [ARGS]...

  JPEG XL toolkit — compress, decompress, analyze, and benchmark images.
```

---

## CLI Usage

All commands follow the pattern: `jxl <subcommand> [options]`

---

### `jxl compress` — Compress an image to JXL

```bash
jxl compress <input> [output.jxl] [options]
```

| Option | Default | Description |
|--------|---------|-------------|
| `-e, --effort` | 7 | Encoder effort (1=fastest, 9=best compression) |
| `-d, --distance` | 1.0 | Psychovisual quality distance (0=lossless, higher=worse) |
| `--lossless` | off | Force mathematically exact compression (overrides distance) |
| `--analyze` | off | Also compute quality metrics after compression |
| `--json` | off | Output results as JSON to stdout |

**Examples:**

```bash
# Basic compression (effort 7, distance 1.0)
jxl compress photo.png

# High quality compression
jxl compress photo.png photo.jxl --effort 9 --distance 0.5

# Lossless compression (for screenshots, artwork)
jxl compress screenshot.png --lossless

# Compress and immediately check quality
jxl compress photo.png --analyze

# Output compression stats as JSON
jxl compress photo.png --json
```

**Sample output:**
```
╭─────────────────────────────────────────╮
│  Compression Result                     │
│  Input:    photo.png     (1.24 MB)      │
│  Output:   photo.jxl     (187.3 KB)     │
│  Ratio:    6.78×                        │
│  Effort:   7                            │
│  Distance: 1.0                          │
│  Time:     1.24 s                       │
╰─────────────────────────────────────────╯
```

---

### `jxl decompress` — Decompress a JXL file

```bash
jxl decompress <input.jxl> [output] [options]
```

| Option | Default | Description |
|--------|---------|-------------|
| `-f, --format` | PNG | Output format: `PNG`, `JPEG`, or `WEBP` |

**Examples:**

```bash
# Decompress to PNG (lossless decode)
jxl decompress photo.jxl

# Decompress to JPEG
jxl decompress photo.jxl photo.jpg --format JPEG

# Decompress to WebP
jxl decompress photo.jxl output.webp --format WEBP
```

> Always use PNG output when comparing quality metrics — JPEG output introduces an additional lossy step.

---

### `jxl analyze` — Compare two images with quality metrics

```bash
jxl analyze <original> <decoded> [--json output.json]
```

**Examples:**

```bash
# Compare original and compressed-then-decompressed image
jxl compress photo.png photo.jxl
jxl decompress photo.jxl decoded.png
jxl analyze photo.png decoded.png

# Save metrics to JSON
jxl analyze photo.png decoded.png --json quality.json
```

**Sample output:**
```
╭───────────────────────────────────────────╮
│  Quality Metrics                          │
│  PSNR:     48.73 dB   ████████████████   │
│  SSIM:     0.9971     ████████████████   │
│  MS-SSIM:  0.9988     ████████████████   │
│  MAE:      0.83                          │
│  MSE:      0.87                          │
╰───────────────────────────────────────────╯
```

---

### `jxl batch` — Compress an entire directory

```bash
jxl batch <input_dir> [options]
```

| Option | Default | Description |
|--------|---------|-------------|
| `-o, --output` | `<input_dir>_jxl` | Output directory |
| `-r, --recursive` | off | Recurse into subdirectories |
| `--ext` | `.png .jpg .jpeg .webp` | File extensions to process (repeatable) |
| `-e, --effort` | 7 | Encoder effort |
| `-d, --distance` | 1.0 | Quality distance |
| `--lossless` | off | Lossless mode |
| `--json` | off | Save metrics summary to JSON |

**Examples:**

```bash
# Compress all images in a folder
jxl batch ./photos/ -o ./photos_jxl/

# Recurse subdirectories, only PNG files
jxl batch ./assets/ -r --ext .png -o ./assets_jxl/

# High quality batch with JSON report
jxl batch ./images/ --effort 9 --distance 0.5 --json report.json
```

---

### `jxl benchmark` — Full codec comparison

```bash
jxl benchmark <image> [options]
```

| Option | Default | Description |
|--------|---------|-------------|
| `--efforts` | `1,5,9` | Comma-separated JXL effort values to test |
| `--distances` | `0.5,1.0,2.0,4.0` | Comma-separated JXL distance values to test |
| `--skip-quality` | off | Skip quality metrics (faster benchmark) |
| `--json` | off | Save results to JSON file |

**Examples:**

```bash
# Full benchmark on a photo
jxl benchmark photo.png

# Quick benchmark (no quality metrics)
jxl benchmark photo.png --skip-quality

# Custom effort/distance sweep
jxl benchmark photo.png --efforts 3,7,9 --distances 0.5,1.0,3.0

# Save results to JSON
jxl benchmark photo.png --json benchmark_results.json
```

---

### `jxl info` — Inspect a JXL file

```bash
jxl info <file.jxl>
```

**Sample output:**
```
╭──────────────────────────────────────╮
│  JXL File Info                       │
│  File:       photo.jxl               │
│  Size:       187.3 KB                │
│  Resolution: 3840 × 2160            │
│  Color:      RGB                     │
│  Megapixels: 8.29 MP                 │
│  Decode time: 0.38 s                 │
╰──────────────────────────────────────╯
```

---

## Web UI Usage

The web interface provides all CLI features in a browser-based UI with interactive charts, drag-and-drop, and real-time progress feedback.

### Start the server

```bash
# Activate your virtual environment first
source .venv/bin/activate

# Run the Flask development server
python web/app.py
```

The server starts at `http://localhost:5000`.

> For production deployment, use Gunicorn: `gunicorn -w 4 web.app:app`

### Web UI Tabs

#### Compress Tab
- Drag and drop any PNG/JPEG/WebP image (max 50 MB)
- Adjust **Effort** and **Distance** sliders interactively
- Toggle **Lossless mode**
- View before/after comparison with a draggable split slider
- See compression stats: ratio, size saved, time
- Download the `.jxl` file

#### Decompress Tab
- Upload a `.jxl` file
- Choose output format (PNG/JPEG/WebP)
- Preview the decoded image
- Download the result

#### Analyze Tab
- Upload two images (original and decoded)
- View all five quality metrics with visual bars
- All metrics computed client-side via the Flask API

#### Benchmark Tab
- Upload any image
- Select which effort values and distance values to benchmark
- Watch progress in real time
- View results as:
  - **Bar chart**: File sizes by codec/setting
  - **Scatter plot**: PSNR vs file size (quality/size tradeoff frontier)
  - **Results table**: Full metric details for every setting

### REST API Endpoints

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/` | Serve the web UI |
| POST | `/api/compress` | Compress image → JXL (returns base64 preview + download token) |
| POST | `/api/decompress` | Decompress `.jxl` → PNG/JPEG/WebP |
| POST | `/api/analyze` | Compare two images, return quality metrics JSON |
| POST | `/api/benchmark` | Run full codec benchmark, return JSON results |
| GET | `/api/download/<token>` | Download a previously generated file |

**Example: Compress via API**
```bash
curl -s -X POST http://localhost:5000/api/compress \
  -F "file=@photo.png" \
  -F "effort=7" \
  -F "distance=1.0" | python3 -m json.tool
```

Response:
```json
{
  "success": true,
  "original_size": 1302584,
  "compressed_size": 191743,
  "compression_ratio": 6.79,
  "encode_time": 1.24,
  "download_token": "abc123...",
  "preview": "data:image/jpeg;base64,..."
}
```

---

## Python API

The toolkit can be used as a library in your own Python scripts.

### Compress an image

```python
from jpegxl import compress_image, compress_to_bytes

# File → .jxl file
result = compress_image("photo.png", "photo.jxl", effort=7, distance=1.0)
print(f"Compression ratio: {result.compression_ratio:.2f}×")
print(f"Time: {result.encode_time:.2f} s")

# File → bytes (no disk I/O)
jxl_bytes = compress_to_bytes("photo.png", effort=5, distance=2.0)
print(f"Compressed size: {len(jxl_bytes)} bytes")
```

### Decompress a JXL file

```python
from jpegxl import decompress_image, decompress_from_bytes

# .jxl file → PNG
decompress_image("photo.jxl", "output.png")

# .jxl bytes → numpy array
import numpy as np
array = decompress_from_bytes(jxl_bytes)
print(f"Image shape: {array.shape}")   # (H, W, C)
```

### Compute quality metrics

```python
from jpegxl import compute_metrics

metrics = compute_metrics("original.png", "decoded.png")
print(f"PSNR:    {metrics.psnr:.2f} dB")
print(f"SSIM:    {metrics.ssim:.4f}")
print(f"MS-SSIM: {metrics.ms_ssim:.4f}")
print(f"MAE:     {metrics.mae:.3f}")
print(f"MSE:     {metrics.mse:.3f}")

# Export to dict or JSON
print(metrics.to_dict())
print(metrics.summary())
```

### Collect metrics across a session

```python
from jpegxl import MetricsCollector, compress_image, compute_metrics

collector = MetricsCollector()

for filename in ["a.png", "b.png", "c.png"]:
    result = compress_image(filename, filename.replace(".png", ".jxl"))
    metrics = compute_metrics(filename, filename.replace(".png", "_decoded.png"))
    collector.record(filename, result, metrics)

# Print a rich table
collector.print_table()

# Save full session to JSON
collector.save_json("session_report.json")

# Get aggregate stats
summary = collector.summary()
print(f"Total saved: {summary['total_bytes_saved'] / 1e6:.1f} MB")
print(f"Average PSNR: {summary['avg_psnr']:.1f} dB")
```

### Run a benchmark programmatically

```python
from jpegxl.benchmark import run_benchmark, print_benchmark_table

results = run_benchmark(
    "photo.png",
    efforts=[1, 5, 9],
    distances=[0.5, 1.0, 2.0],
    include_quality=True,
    output_json="benchmark.json"
)

print_benchmark_table(results)
```

---

## Project Structure

```
jpegxl/
│
├── jpegxl/                    ← Python package (importable as `import jpegxl`)
│   ├── __init__.py            ← Exports: compress_image, decompress_image,
│   │                             compute_metrics, QualityMetrics, MetricsCollector
│   │
│   ├── compressor.py          ← JXL encoder
│   │   ├── CompressionResult  ← Dataclass: size, ratio, time, effort, distance
│   │   ├── compress_image()   ← file path → .jxl file
│   │   ├── compress_to_bytes()← PIL Image / path → raw JXL bytes
│   │   ├── batch_compress()   ← directory → multiple .jxl files
│   │   └── get_backend()      ← auto-detect pillow-jxl or imagecodecs
│   │
│   ├── decompressor.py        ← JXL decoder
│   │   ├── decompress_image() ← .jxl file → PNG/JPEG/WebP file
│   │   └── decompress_from_bytes() ← JXL bytes → numpy array
│   │
│   ├── quality.py             ← Metrics computation
│   │   ├── QualityMetrics     ← Dataclass: psnr, ssim, ms_ssim, mae, mse
│   │   ├── compute_metrics()  ← Compare two images, return QualityMetrics
│   │   ├── psnr()             ← Individual PSNR computation
│   │   ├── ssim()             ← Individual SSIM computation
│   │   └── ms_ssim()          ← Individual MS-SSIM (5-scale)
│   │
│   ├── metrics.py             ← Session tracking & JSON export
│   │   └── MetricsCollector   ← record(), summary(), save_json(), print_table()
│   │
│   ├── benchmark.py           ← Cross-codec benchmarking
│   │   ├── BenchmarkEntry     ← Single result: codec, setting, size, time, PSNR
│   │   ├── benchmark_image()  ← Run all codecs on one image
│   │   └── run_benchmark()    ← Wrapper with JSON output
│   │
│   └── cli.py                 ← Click CLI: compress/decompress/batch/analyze/benchmark/info
│
├── web/
│   ├── app.py                 ← Flask server with REST API
│   └── templates/
│       └── index.html         ← SPA web UI (dark theme, Chart.js, drag-and-drop)
│
├── setup.py                   ← `pip install -e .` registers `jxl` CLI command
└── requirements.txt           ← pillow-jxl-plugin, Pillow, numpy, scikit-image,
                                   click, rich, tqdm
```

---

## Understanding the Output

### JSON Output Format (compression)

```json
{
  "session_id": "abc-123",
  "started_at": "2026-05-02T10:30:00",
  "finished_at": "2026-05-02T10:31:45",
  "results": [
    {
      "filename": "photo.png",
      "original_size": 1302584,
      "compressed_size": 191743,
      "compression_ratio": 6.79,
      "encode_time": 1.24,
      "effort": 7,
      "distance": 1.0,
      "lossless": false,
      "quality": {
        "psnr": 48.73,
        "ssim": 0.9971,
        "ms_ssim": 0.9988,
        "mae": 0.83,
        "mse": 0.87
      }
    }
  ],
  "summary": {
    "total_files": 1,
    "total_original_bytes": 1302584,
    "total_compressed_bytes": 191743,
    "average_ratio": 6.79,
    "total_bytes_saved": 1110841,
    "avg_psnr": 48.73,
    "avg_ssim": 0.9971
  }
}
```

### Compression Ratio

```
ratio = original_size / compressed_size

Examples:
  2.0× = file is half the original size (50% smaller)
  5.0× = file is one-fifth the original size (80% smaller)
  8.0× = file is one-eighth the original size (87.5% smaller)
```

---

## Troubleshooting

### `ImportError: No JXL backend found`
Install the JXL backend:
```bash
pip install pillow-jxl-plugin
```

### `jxl: command not found`
Make sure the virtual environment is activated and the package is installed:
```bash
source .venv/bin/activate
pip install -e .
```

### Web server not starting
Make sure Flask is installed:
```bash
pip install flask
python web/app.py
```

### MS-SSIM fails on small images
MS-SSIM requires at least 176×176 pixels (5 downsampling scales × 11-pixel window). The toolkit automatically falls back to SSIM for smaller images.

---

## License

MIT License. See [LICENSE](LICENSE) for details.

---

## Author

**Dinesh Sai Kotipalli** — [kotipallidinesh2006@gmail.com](mailto:kotipallidinesh2006@gmail.com)
