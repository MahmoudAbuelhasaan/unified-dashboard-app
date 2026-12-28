"""Print the layout of the Huawei Excel files and how well they match.

Read-only on the Excel files. Writes huawei_check.txt next to this script.
"""

import re
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent
RISK_FILE = ROOT / "Copy of Q-4_MPLS__IGW_Risk_Details.xlsx"
REPORTS_DIR = ROOT / "Q4-2026 HC Engineering Reports"
OUT_FILE = ROOT / "huawei_check.txt"

lines = []


def out(text=""):
    lines.append(str(text))


def norm(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def find_column(ws, name):
    """(row, column) of the header cell called `name`, or None."""
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 20)):
        for cell in row:
            if norm(cell.value) == norm(name):
                return cell.row, cell.column
    return None


def dump(ws, max_rows):
    out(f"  sheet={ws.title!r} rows={ws.max_row} cols={ws.max_column} state={ws.sheet_state}")
    merged = [str(r) for r in ws.merged_cells.ranges]
    out(f"  merged ranges={len(merged)} first={merged[:10]}")
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, max_rows)):
        for cell in row:
            if cell.value not in (None, ""):
                out(f"    {cell.coordinate}: {str(cell.value)[:300]!r}")


def main():
    out("===== RISK FILE =====")
    risks = []
    wb = load_workbook(RISK_FILE, data_only=True)
    for ws in wb.worksheets:
        dump(ws, 5)
        pos = find_column(ws, "Risk Description")
        out(f"  'Risk Description' header at {pos}")
        if pos:
            for r in range(pos[0] + 1, ws.max_row + 1):
                value = ws.cell(r, pos[1]).value
                if norm(value):
                    risks.append((ws.title, r, value))
        out()

    out("===== ENGINEER REPORTS =====")
    items = {}  # report folder -> {normalized inspection item: row count}
    for path in sorted(REPORTS_DIR.glob("*/Engineer Report/Engineers Report*.xlsx")):
        folder = path.parent.parent.name
        wb = load_workbook(path, data_only=True)
        out(f"--- {folder} / {path.name}")
        out(f"  sheets={wb.sheetnames}")
        ws = next((s for s in wb.worksheets if "aggregation" in s.title.lower()), None)
        if ws is None:
            out("  NO AGGREGATION SHEET")
            continue
        dump(ws, 6)
        pos = find_column(ws, "Inspection Item")
        out(f"  'Inspection Item' header at {pos}")
        counts = {}
        if pos:
            for r in range(pos[0] + 1, ws.max_row + 1):
                key = norm(ws.cell(r, pos[1]).value)
                if key:
                    counts[key] = counts.get(key, 0) + 1
        items[folder] = counts
        out(f"  distinct inspection items={len(counts)}")
        out()

    out("===== MATCHES (rows per report) =====")
    for sheet, r, value in risks:
        found = {folder: c[norm(value)] for folder, c in items.items() if norm(value) in c}
        out(f"  [{sheet} row {r}] {found or 'NO MATCH'} | {str(value)[:200]!r}")

    out()
    out("===== ALL INSPECTION ITEMS =====")
    for folder, counts in items.items():
        out(f"--- {folder}")
        for key, n in counts.items():
            out(f"  {n} x {key[:200]!r}")

    OUT_FILE.write_text("\n".join(lines), encoding="utf-8")
    print(f"Saved {OUT_FILE}")


if __name__ == "__main__":
    main()
