"""
Metrics collection, aggregation, and JSON reporting.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Union

from .compressor import CompressionResult
from .quality import QualityMetrics


class MetricsCollector:
    """Accumulates compression and quality results across a session."""

    def __init__(self, session_id: Optional[str] = None) -> None:
        self.session_id = session_id or str(uuid.uuid4())[:8]
        self.started_at = datetime.now(timezone.utc).isoformat()
        self._records: list[dict] = []

    def record(
        self,
        compression: CompressionResult,
        quality: Optional[QualityMetrics] = None,
        tag: Optional[str] = None,
    ) -> None:
        entry = compression.to_dict()
        if quality is not None:
            entry["quality_metrics"] = quality.to_dict()
        if tag:
            entry["tag"] = tag
        entry["recorded_at"] = datetime.now(timezone.utc).isoformat()
        self._records.append(entry)

    def record_raw(self, data: dict) -> None:
        """Record an arbitrary dict (used by the benchmark module)."""
        self._records.append(data)

    @property
    def count(self) -> int:
        return len(self._records)

    def summary(self) -> dict:
        if not self._records:
            return {"total_files": 0}

        total_orig = sum(r.get("original_size", 0) for r in self._records)
        total_comp = sum(r.get("compressed_size", 0) for r in self._records)
        ratios = [r["compression_ratio"] for r in self._records if "compression_ratio" in r]
        times = [r["encode_time_ms"] for r in self._records if "encode_time_ms" in r]

        summary: dict[str, Any] = {
            "total_files": len(self._records),
            "total_original_bytes": total_orig,
            "total_compressed_bytes": total_comp,
        }
        if total_orig > 0:
            summary["overall_compression_ratio"] = round(total_orig / total_comp, 3) if total_comp else 0
            summary["overall_size_reduction_pct"] = round((1 - total_comp / total_orig) * 100, 2)
        if ratios:
            summary["avg_compression_ratio"] = round(sum(ratios) / len(ratios), 3)
        if times:
            summary["avg_encode_time_ms"] = round(sum(times) / len(times), 2)
            summary["total_encode_time_ms"] = round(sum(times), 2)

        # Aggregate quality metrics if present
        psnr_vals = [
            r["quality_metrics"]["psnr_db"]
            for r in self._records
            if "quality_metrics" in r and r["quality_metrics"]["psnr_db"] != "inf"
        ]
        ssim_vals = [
            r["quality_metrics"]["ssim"]
            for r in self._records
            if "quality_metrics" in r
        ]
        if psnr_vals:
            summary["avg_psnr_db"] = round(sum(psnr_vals) / len(psnr_vals), 4)
        if ssim_vals:
            summary["avg_ssim"] = round(sum(ssim_vals) / len(ssim_vals), 6)

        return summary

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "started_at": self.started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "summary": self.summary(),
            "results": self._records,
        }

    def save_json(self, path: Union[str, Path], indent: int = 2) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=indent), encoding="utf-8")
        return path

    @classmethod
    def load_json(cls, path: Union[str, Path]) -> "MetricsCollector":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        collector = cls(session_id=data.get("session_id"))
        collector.started_at = data.get("started_at", collector.started_at)
        for record in data.get("results", []):
            collector._records.append(record)
        return collector

    def print_table(self) -> None:
        """Print a human-readable table of all collected results."""
        try:
            from rich.table import Table
            from rich.console import Console

            console = Console()
            table = Table(title=f"Session {self.session_id}")
            table.add_column("File", style="cyan", no_wrap=True)
            table.add_column("Effort", justify="right")
            table.add_column("Dist", justify="right")
            table.add_column("Orig", justify="right")
            table.add_column("JXL", justify="right")
            table.add_column("Ratio", justify="right", style="green")
            table.add_column("Save%", justify="right", style="green")
            table.add_column("Time ms", justify="right")
            table.add_column("PSNR", justify="right")
            table.add_column("SSIM", justify="right")

            for r in self._records:
                qm = r.get("quality_metrics", {})
                psnr_s = str(qm.get("psnr_db", "—"))
                ssim_s = str(qm.get("ssim", "—"))
                inp = Path(r.get("input_path") or "").name or "—"
                table.add_row(
                    inp,
                    str(r.get("effort", "—")),
                    str(r.get("distance", "—")),
                    _fmt_bytes(r.get("original_size", 0)),
                    _fmt_bytes(r.get("compressed_size", 0)),
                    f"{r.get('compression_ratio', 0):.2f}×",
                    f"{r.get('size_reduction_pct', 0):.1f}%",
                    f"{r.get('encode_time_ms', 0):.1f}",
                    psnr_s if psnr_s == "inf" else f"{float(psnr_s):.2f}" if psnr_s != "—" else "—",
                    f"{float(ssim_s):.4f}" if ssim_s not in ("—", "") else "—",
                )
            console.print(table)
        except ImportError:
            # Fallback plain text
            for r in self._records:
                print(r)


def _fmt_bytes(n: int) -> str:
    if n >= 1_048_576:
        return f"{n / 1_048_576:.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} B"
