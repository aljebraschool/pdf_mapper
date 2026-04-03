from __future__ import annotations

from typing import Dict, List


def export_mapped_txt(mapped: Dict, *, sep: str = "|") -> str:
    header: Dict[str, str] = mapped.get("header") or {}
    positions: List[Dict[str, str]] = mapped.get("position") or []

    header_cols = [header.get(f"COL{i}", "") for i in range(1, 12)]
    lines: List[str] = [sep.join(header_cols)]

    for row in positions:
        row_cols = [str(row.get(f"COL{i}", "")) for i in range(1, 11)]
        lines.append(sep.join(row_cols))

    return "\n".join(lines).strip() + "\n"

