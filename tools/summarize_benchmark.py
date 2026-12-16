"""Print historical measurements without network access or model calls."""

from __future__ import annotations

import json
import statistics
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "docs" / "benchmark.json"


def summarize() -> str:
    data = json.loads(SOURCE.read_text(encoding="utf-8"), parse_float=Decimal)
    if len(data["prompts"]) != 7:
        raise ValueError("Expected the seven original prompts")
    lines = [
        "| 模型 | 成功题数 | 中位耗时（秒） | 短答平均字符 | 觉醒题字符 | 型号题字符 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, rows in data["metrics"].items():
        if len(rows) != 7:
            raise ValueError(
                f"{name}: missing rows; record failures with null characters"
            )
        sizes = [row["characters"] for row in rows]
        times = [
            Decimal(row["seconds"]) for row in rows if row["characters"] is not None
        ]
        short = [sizes[i] for i in (0, 1, 3, 4, 5) if sizes[i] is not None]
        median = (
            statistics.median(times).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if times
            else "—"
        )
        mean = f"{statistics.mean(short):.1f}" if short else "—"
        lines.append(
            f"| {name} | {len(times)}/7 | {median} | {mean} | {sizes[2] or '—'} | {sizes[6] or '—'} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    print(summarize())
