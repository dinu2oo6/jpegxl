"""
JPEG XL Toolkit — compress, decompress, benchmark, and analyze image quality.
"""

__version__ = "1.0.0"
__author__ = "Dinesh Sai Kotipalli"

from .compressor import compress_image, compress_to_bytes, CompressionResult
from .decompressor import decompress_image, decompress_from_bytes
from .quality import compute_metrics, QualityMetrics
from .metrics import MetricsCollector

__all__ = [
    "compress_image",
    "compress_to_bytes",
    "CompressionResult",
    "decompress_image",
    "decompress_from_bytes",
    "compute_metrics",
    "QualityMetrics",
    "MetricsCollector",
]
