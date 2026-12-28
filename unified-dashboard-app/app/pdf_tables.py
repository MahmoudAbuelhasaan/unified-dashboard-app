"""
Shared helpers for pulling the PDF tables that belong to each finding.

While a page is read, every real table is stored in a list and replaced in the
text by a marker line `[[TABLE:n]]` at the table's position. The table text is
kept too, so the finding regexes see exactly the same text as before. Later,
`tables_in(block)` collects the tables whose markers fall in a finding's block.
"""

import json
import re
from typing import List

MARKER_RE = re.compile(r'\[\[TABLE:(\d+)\]\]')
CAPTION_RE = re.compile(r'^\s*(Table\s+\d+:\s*.+?)\s*$', re.MULTILINE)


# Hostname-looking cell: 3+ dash/underscore parts with a digit
# (AB-IGW-R3, MAK-DSL-MX01, ViiSEG-SRX5800-MSL-DEF-1). Version strings start with a digit.
NODE_CELL_RE = re.compile(r'^[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+){2,}$')


def node_names_from_tables(tables_json: str) -> List[str]:
    """Unique node names found in a finding's stored tables, in table order."""
    if not tables_json:
        return []
    try:
        tables = json.loads(tables_json)
    except ValueError:
        return []
    seen, names = set(), []
    for t in tables:
        for row in t.get("rows", [])[1:]:          # skip header row
            for cell in row:
                cell = (cell or "").strip()
                if NODE_CELL_RE.match(cell) and re.search(r'\d', cell):
                    key = re.sub(r'[-_]re\d+$', '', cell, flags=re.I).upper()
                    if key not in seen:
                        seen.add(key)
                        names.append(cell)
    return names


def _clean_rows(raw) -> List[List[str]]:
    rows = []
    for row in raw or []:
        cells = [re.sub(r'\s+', ' ', c or '').strip() for c in row]
        if any(cells):
            rows.append(cells)
    return rows


def page_text_with_tables(page, store: list) -> str:
    """
    Page text where each real table's text is wrapped as
    `[[TABLE:n]] ... [[/TABLE]]`. The table text stays in place so the
    finding regexes and node counts see the same text as before.
    """
    kept = []
    for t in page.find_tables():
        rows = _clean_rows(t.extract())
        # Skip 1-row / 1-column boxes such as the "Severity | Major" line.
        if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
            kept.append((t.bbox[1], t.bbox[3], rows))

    if not kept:
        return page.extract_text() or ""

    kept.sort(key=lambda k: k[0])
    x0, top, x1, bottom = page.bbox

    def crop_text(y0, y1):
        return (page.crop((x0, y0, x1, y1)).extract_text() or "") if y1 - y0 > 1 else ""

    parts, cur = [], top
    for t_top, t_bottom, rows in kept:
        t_top = min(max(cur, t_top), bottom)
        t_bottom = min(max(t_top, t_bottom), bottom)
        parts.append(crop_text(cur, t_top))
        store.append(rows)
        parts.append(f"[[TABLE:{len(store) - 1}]]")
        parts.append(crop_text(t_top, t_bottom))
        parts.append("[[/TABLE]]")
        cur = t_bottom
    parts.append(crop_text(cur, bottom))
    return "\n".join(p for p in parts if p)


TABLE_BLOCK_RE = re.compile(r'\[\[TABLE:\d+\]\].*?\[\[/TABLE\]\]', re.S)
STRAY_MARKER_RE = re.compile(r'\[\[/?TABLE(?::\d+)?\]\]')


def prose_text(block: str) -> str:
    """A finding's own text: the block without table contents, captions and markers."""
    text = TABLE_BLOCK_RE.sub('', block)
    text = CAPTION_RE.sub('', text)
    text = STRAY_MARKER_RE.sub('', text)
    lines = [ln.rstrip() for ln in text.splitlines()]
    text = "\n".join(lines)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def tables_in(block: str, store: list) -> str:
    """
    JSON list of {caption, rows} for the tables marked inside `block`.

    A table that runs onto the next page is merged back into one: consecutive
    tables with the same column count and no caption between them are joined,
    and a repeated header row is dropped.
    """
    marks = list(MARKER_RE.finditer(block))
    out = []
    open_table = None  # last table still waiting for its caption

    for i, m in enumerate(marks):
        rows = store[int(m.group(1))]
        gap_end = marks[i + 1].start() if i + 1 < len(marks) else len(block)
        cap = CAPTION_RE.search(block, m.end(), gap_end)

        width = max(len(r) for r in rows)
        if open_table and open_table["width"] == width:
            new_rows = rows[1:] if rows[0] == open_table["rows"][0] else rows
            open_table["rows"].extend(new_rows)
        else:
            open_table = {"caption": "", "rows": [list(r) for r in rows], "width": width}
            out.append(open_table)

        if cap:
            open_table["caption"] = cap.group(1)
            open_table = None

    return json.dumps([{"caption": t["caption"], "rows": t["rows"]} for t in out]) if out else ""
