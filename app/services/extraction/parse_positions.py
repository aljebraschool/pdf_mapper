from __future__ import annotations

import re
import statistics
from typing import Any, Dict, List, Tuple

from app.schemas import HeaderRaw, PositionRaw


def _normalize_ws(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def _extract_number_with_unit(s: str) -> str:
    s = s or ""
    m = re.search(r"\b(\d{2,5})\s*(mm)?\b", s, flags=re.IGNORECASE)
    if not m:
        return ""
    number = m.group(1)
    unit = m.group(2)
    return f"{number}{'mm' if unit else ''}"


def _extract_int(s: str) -> str:
    m = re.search(r"\b(\d+)\b", s or "")
    return m.group(1) if m else ""


def _extract_pos_token(s: str) -> str:
    m = re.search(r"\b([A-Z]{1,2}\d{1,2})\b", s or "", flags=re.IGNORECASE)
    return m.group(1).upper() if m else ""


def _cluster_lines(words: List, *, y_tol: float = 12.0) -> List[Dict[str, Any]]:
    # Words are OCRWord objects. We'll cluster by y_center on each page.
    words_sorted = sorted(words, key=lambda w: (w.y_center, w.x_center))
    lines: List[Dict[str, Any]] = []

    current: List = []
    current_y: float | None = None

    for w in words_sorted:
        if current_y is None:
            current = [w]
            current_y = w.y_center
            continue

        if abs(w.y_center - current_y) <= y_tol:
            current.append(w)
            current_y = statistics.mean([x.y_center for x in current])
        else:
            lines.append({"words": current, "y_center": current_y})
            current = [w]
            current_y = w.y_center

    if current:
        lines.append({"words": current, "y_center": current_y})

    # Sort words within each line by x to preserve reading order.
    for line in lines:
        line["words"] = sorted(line["words"], key=lambda w: w.x_center)
        line["text"] = _normalize_ws(" ".join(getattr(w, "text", "") for w in line["words"]))

    return lines


def parse_positions(ocr_data: Any, header: HeaderRaw) -> List[PositionRaw]:
    # OCR path.
    words = ocr_data.get("words") or []
    text = (ocr_data.get("text") or "").strip()

    if not words:
        return _parse_positions_from_text(text)

    # Group by page.
    by_page: Dict[int, List] = {}
    for w in words:
        by_page.setdefault(getattr(w, "page", 1), []).append(w)

    positions: List[PositionRaw] = []

    for page_num, page_words in by_page.items():
        lines = _cluster_lines(page_words)

        header_line_idx = _find_table_header_line(lines)
        if header_line_idx is None:
            # Fallback: still try segment-based extraction (OCR can split headers).
            positions.extend(_parse_positions_from_ocr_segments(lines))
            continue

        added_before_page = len(positions)

        # Table headers can be split across 1-2 OCR lines; merge a small window.
        header_words = list(lines[header_line_idx]["words"])
        if header_line_idx + 1 < len(lines):
            next_text = (lines[header_line_idx + 1].get("text") or "").strip()
            # Avoid merging obvious data lines like "EG1", "DG4", ...
            if not re.search(r"\b[A-Z]{1,2}\d{1,2}\b", next_text, flags=re.IGNORECASE):
                header_words.extend(lines[header_line_idx + 1]["words"])

        centers = _compute_column_centers(header_words)
        if not centers:
            continue

        # Data lines are after the header line.
        for line in lines[header_line_idx + 1 :]:
            line_text = line.get("text", "")
            if not line_text:
                continue

            # Skip repeated header rows.
            if _looks_like_header_line(line_text):
                continue

            # Quick candidate filter: need at least two numbers (width + height).
            numbers = re.findall(r"\b\d{2,5}\b", line_text)
            if len(numbers) < 2:
                continue

            cell_map = _assign_words_to_columns(line["words"], centers)

            pos_token = _extract_pos_token(cell_map.get("pos", ""))
            breite = _extract_number_with_unit(cell_map.get("breite", ""))
            hoehe = _extract_number_with_unit(cell_map.get("hoehe", ""))
            l_cell = _normalize_ws(cell_map.get("l", ""))
            r_cell = _normalize_ws(cell_map.get("r", ""))
            antrieb_cell = _normalize_ws(cell_map.get("antrieb", ""))
            bemerkung_raw = _normalize_ws(cell_map.get("bemerkung", ""))
            stuck = _extract_int(cell_map.get("stuck", "")) or _extract_int(cell_map.get("bemerkung", ""))

            bemerkung_number_raw = ""
            m = re.search(r"\b(\d{2,5}\s*mm)\b", bemerkung_raw, flags=re.IGNORECASE)
            if m:
                bemerkung_number_raw = _normalize_ws(m.group(1)).lower().replace(" ", "")

            # POS might not be detected reliably; still allow if we have width/height.
            if not breite or not hoehe:
                continue

            positions.append(
                PositionRaw(
                    pos=pos_token,
                    breite=breite,
                    hoehe=hoehe,
                    l_cell=l_cell,
                    r_cell=r_cell,
                    antrieb_cell=antrieb_cell,
                    bemerkung_raw=bemerkung_raw,
                    bemerkung_number_raw=bemerkung_number_raw,
                    stuck=stuck,
                )
            )

        # If the coordinate-based parser couldn't find width/height pairs,
        # attempt a more forgiving segment-based parse (robust to OCR row splitting).
        if len(positions) == added_before_page:
            positions.extend(_parse_positions_from_ocr_segments(lines))

    return positions


def _parse_positions_from_ocr_segments(lines: List[Dict[str, Any]]) -> List[PositionRaw]:
    """
    OCR can split table rows across multiple Y-clusters, so width/height may not
    appear on the same clustered line. This fallback groups lines into segments
    starting from POS tokens (e.g. EG / DG) and then extracts the best candidates
    for width/height/stück inside that segment.
    """
    # Find approximate start indices for each POS section.
    pos_indices: List[int] = []
    for i, line in enumerate(lines):
        t = (line.get("text") or "").strip()
        if not t:
            continue
        if re.search(r"\b(EG|DG|OG)\b", t, flags=re.IGNORECASE):
            pos_indices.append(i)

    if not pos_indices:
        return []

    # Build segments until the next POS or until "Gesamt" appears.
    segments: List[Tuple[int, int]] = []
    for idx, start in enumerate(pos_indices):
        end = len(lines)
        if idx + 1 < len(pos_indices):
            end = pos_indices[idx + 1]
        # Cut off at totals.
        for j in range(start, end):
            if "gesamt" in (lines[j].get("text") or "").lower():
                end = j
                break
        segments.append((start, end))

    positions: List[PositionRaw] = []
    for start, end in segments:
        seg_text = " ".join((lines[k].get("text") or "") for k in range(start, end))
        seg_text_norm = _normalize_ws(seg_text)
        seg_lower = seg_text_norm.lower()

        pos_match = re.search(r"\b(EG|DG|OG)\b\s*(\d{1,2})?", seg_text_norm, flags=re.IGNORECASE)
        pos_token = ""
        if pos_match:
            pos_token = pos_match.group(1).upper() + (pos_match.group(2) or "")

        nums = [int(x) for x in re.findall(r"\b\d+\b", seg_text_norm) if len(x) <= 4]
        nums_filtered = [n for n in nums if 50 <= n <= 2500]

        # Heuristics:
        # - Breite: smallest "reasonable" number
        # - Höhe: largest number >= 900 (common height scale)
        width = str(min(nums_filtered)) if nums_filtered else ""
        height_candidates = [n for n in nums_filtered if n >= 900]
        height = str(max(height_candidates)) if height_candidates else ""

        # Add mm suffix when we have a value.
        breite = f"{width}mm" if width else ""
        hoehe = f"{height}mm" if height else ""

        # L/R presence.
        l_has = bool(re.search(r"\b\d*L\b", seg_text_norm, flags=re.IGNORECASE))
        r_has = bool(re.search(r"\b\d*R\b", seg_text_norm, flags=re.IGNORECASE))

        antrieb_cell = "Elektro" if "elektro" in seg_lower else ""

        bemerkung_raw = ""
        if "notkurbel" in seg_lower or "nothurbel" in seg_lower:
            bemerkung_raw = "Notkurbel"
        elif "rolladenkasten" in seg_lower:
            bemerkung_raw = "Rolladenkasten"

        # Extract Bemerkung number (e.g., 180mm) if present.
        bemerkung_number_raw = ""
        m = re.search(r"\b(\d{2,5})\s*mm\b", seg_lower, flags=re.IGNORECASE)
        if m:
            bemerkung_number_raw = f"{m.group(1)}mm"

        # Stück: pick last small integer in the segment.
        small_ints = [int(x) for x in re.findall(r"\b\d+\b", seg_text_norm) if int(x) <= 99]
        stuck = str(small_ints[-1]) if small_ints else ""

        if not breite or not hoehe:
            continue

        positions.append(
            PositionRaw(
                pos=pos_token,
                breite=breite,
                hoehe=hoehe,
                l_cell="L" if l_has else "",
                r_cell="R" if r_has else "",
                antrieb_cell=antrieb_cell,
                bemerkung_raw=bemerkung_raw,
                bemerkung_number_raw=bemerkung_number_raw,
                stuck=stuck,
            )
        )

    return positions


def _looks_like_header_line(line_text: str) -> bool:
    lower = line_text.lower()
    return ("breite" in lower or "hohe" in lower or "höhe" in lower) and ("stück" in lower or "stuck" in lower or "bemerkung" in lower)


def _find_table_header_line(lines: List[Dict[str, Any]]) -> int | None:
    for idx, line in enumerate(lines):
        t = (line.get("text") or "").lower()
        if ("breite" in t) and ("höhe" in t or "hohe" in t or "heng" in t) and ("stück" in t or "stuck" in t or "stick" in t):
            return idx
        # Common OCR failure mode: width/height labels are misread, but Pos/Bemerkung/Antrieb/Stück appear.
        if ("pos" in t or t.startswith("pos")) and ("bemerkung" in t or "bemerk" in t) and ("antrieb" in t) and ("stück" in t or "stuck" in t or "stick" in t):
            return idx
    return None


def _compute_column_centers(header_words: List) -> Dict[str, float]:
    # header_words are OCRWord objects within the header line.
    # We'll locate x centers for known column headers; if missing, use fallbacks.
    def _median_x_for_contains(needles: List[str]) -> float | None:
        xs: List[float] = []
        for w in header_words:
            t = (getattr(w, "text", "") or "").lower()
            for n in needles:
                if n in t:
                    xs.append(getattr(w, "x_center"))
                    break
        return statistics.median(xs) if xs else None

    breite_x = _median_x_for_contains(["breite"])
    hoehe_x = _median_x_for_contains(["höhe", "hohe", "heng"])
    antrieb_x = _median_x_for_contains(["antrieb"])
    bemerkung_x = _median_x_for_contains(["bemerkung"])
    stuck_x = _median_x_for_contains(["stück", "stuck", "stick"])
    pos_x = _median_x_for_contains(["pos"])

    l_xs: List[float] = []
    r_xs: List[float] = []
    for w in header_words:
        t = (getattr(w, "text", "") or "").strip().lower()
        if t == "l":
            l_xs.append(getattr(w, "x_center"))
        if t == "r":
            r_xs.append(getattr(w, "x_center"))

    l_x = statistics.median(l_xs) if l_xs else None
    r_x = statistics.median(r_xs) if r_xs else None

    # Fallback ordering based on x positions.
    xs_all = [getattr(w, "x_center") for w in header_words]
    if not xs_all:
        return {}

    xs_sorted = sorted(xs_all)
    leftmost = xs_sorted[0]
    rightmost = xs_sorted[-1]

    # If some centers missing, approximate.
    if pos_x is None:
        pos_x = leftmost
    if stuck_x is None:
        stuck_x = rightmost

    # If Antrieb missing, approximate it as near-right between hoehe and stuck.
    if antrieb_x is None:
        antrieb_x = (hoehe_x + stuck_x) / 2 if hoehe_x is not None else (pos_x + stuck_x) / 2

    # If breite/hoehe missing, approximate via ordering.
    if breite_x is None:
        # choose roughly 1/3 from left
        breite_x = pos_x + (antrieb_x - pos_x) / 3
    if hoehe_x is None:
        hoehe_x = pos_x + 2 * (antrieb_x - pos_x) / 3

    if bemerkung_x is None:
        # Bemerkung is typically between antrieb and stuck
        bemerkung_x = (antrieb_x + stuck_x) / 2

    if l_x is None:
        l_x = breite_x + (hoehe_x - breite_x) / 2
    if r_x is None:
        r_x = hoehe_x + (antrieb_x - hoehe_x) / 2

    return {
        "pos": pos_x,
        "breite": breite_x,
        "hoehe": hoehe_x,
        "l": l_x,
        "r": r_x,
        "antrieb": antrieb_x,
        "bemerkung": bemerkung_x,
        "stuck": stuck_x,
    }


def _assign_words_to_columns(words: List, centers: Dict[str, float]) -> Dict[str, str]:
    center_items = list(centers.items())
    # Use a distance tolerance based on column spacing.
    xs = sorted(centers.values())
    gaps = [abs(xs[i + 1] - xs[i]) for i in range(len(xs) - 1)]
    median_gap = statistics.median(gaps) if gaps else 50.0
    tol = max(18.0, median_gap * 0.6)

    buckets: Dict[str, List[str]] = {k: [] for k in centers.keys()}

    for w in words:
        x = getattr(w, "x_center")
        t = getattr(w, "text", "")
        if not t:
            continue
        # nearest center
        best_key = None
        best_dist = float("inf")
        for key, cx in center_items:
            dist = abs(x - cx)
            if dist < best_dist:
                best_dist = dist
                best_key = key
        if best_key is not None and best_dist <= tol:
            buckets[best_key].append(t)

    return {k: _normalize_ws(" ".join(v)) for k, v in buckets.items()}


def _parse_positions_from_text(text: str) -> List[PositionRaw]:
    # Last resort: try to extract rows from plain text using regex.
    # This is expected to work only for PDFs where pdfplumber extracted table text.
    if not text:
        return []

    # Identify likely row lines by looking for mm and Elektro/Notkurbel/Rolladenkasten.
    lines = [l.strip() for l in re.split(r"[\n\r]+", text) if l.strip()]
    positions: List[PositionRaw] = []
    for l in lines:
        ll = l.lower()
        if not re.search(r"\b\d{2,5}\b", l):
            continue
        if "mm" not in ll and "elektro" not in ll and "notkurbel" not in ll and "rolladenkasten" not in ll:
            continue

        width = _extract_number_with_unit(l)
        height = ""
        # pick second number with unit if available
        nums = re.findall(r"\b(\d{2,5})\s*mm\b", l, flags=re.IGNORECASE)
        if len(nums) >= 2:
            width = f"{nums[0]}mm"
            height = f"{nums[1]}mm"
        else:
            # fallback: first two plain numbers
            plain = re.findall(r"\b(\d{2,5})\b", l)
            if len(plain) >= 2:
                width = f"{plain[0]}mm"
                height = f"{plain[1]}mm"

        if not height:
            continue

        pos_token = _extract_pos_token(l)
        stuck = _extract_int(l)

        bemerkung_raw = ""
        if "notkurbel" in ll:
            bemerkung_raw = "Notkurbel"
        elif "rolladenkasten" in ll:
            bemerkung_raw = "Rolladenkasten"

        bemerkung_number_raw = ""
        m = re.search(r"\b(\d{2,5}\s*mm)\b", l, flags=re.IGNORECASE)
        if m:
            bemerkung_number_raw = m.group(1).lower().replace(" ", "")

        antrieb_cell = "Elektro" if "elektro" in ll else ""
        l_cell = "L" if re.search(r"\bL\b", l, flags=re.IGNORECASE) else ""
        r_cell = "R" if re.search(r"\bR\b", l, flags=re.IGNORECASE) else ""

        positions.append(
            PositionRaw(
                pos=pos_token,
                breite=width,
                hoehe=height,
                l_cell=l_cell,
                r_cell=r_cell,
                antrieb_cell=antrieb_cell,
                bemerkung_raw=bemerkung_raw,
                bemerkung_number_raw=bemerkung_number_raw,
                stuck=str(stuck) if stuck else "",
            )
        )

    return positions

