"""
Huawei TSS parser.

Inputs:
  - risk details Excel: one sheet per domain (MPLS, IGW) with the columns
    Risk ID / Domain / Risk Description
  - compressed engineering reports (.rar, .zip, ...) holding
    <STC_DOMAIN...>/Engineer Report/Engineers Report_*.xlsx

Each Risk Description is looked up in the "Inspection Item" column of the
"Issue Summary(Aggregation)" sheet, only in the reports of the risk's domain:
MPLS -> STC_MPLS, IGW -> STC_IGW and STC_IGW-CE Switches.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from openpyxl import load_workbook

REPORT_PATTERN = "*Engineers Report*.xlsx"
REPORT_SHEET = "issue summary(aggregation)"
EXTRACT_TIMEOUT = 600   # seconds

# Highest first; anything else ranks last.
SEVERITY_ORDER = ["critical", "major", "medium", "minor", "warning", "low", "suggestion"]

# Report column -> key used in the row dicts.
REPORT_COLUMNS = {
    "ne name": "node",
    "ne-ip": "ip",
    "ne type": "type",
    "ne version": "version",
    "categorization": "category",
    "inspection item": "item",
    "severity": "severity",
    "suggestion": "suggestion",
    "risk information": "risk_info",
    "rule description": "rule",
    "identification standard": "standard",
}


class HuaweiInputError(ValueError):
    """The uploaded files can't be used; the message is shown to the user."""


# ─── Helpers ─────────────────────────────────────────────────────────
def _text(value) -> str:
    """Cell value as clean text (no control characters)."""
    if value is None:
        return ""
    return re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(value)).strip()


def _header(value) -> str:
    """Header name: first line only, lower case, single spaces."""
    text = _text(value)
    return re.sub(r"\s+", " ", text.split("\n")[0]).strip().lower() if text else ""


def _match_key(value: str) -> str:
    """Compare letters and digits only, so 'NE8000&NE5000E' equals 'NE8000NE5000E'."""
    return re.sub(r"[\W_]+", "", value).lower()


def _tokens(value: str) -> set:
    return {t for t in re.split(r"[\W_]+", value.upper()) if t}


def _severity_rank(value: str) -> int:
    v = value.lower()
    return SEVERITY_ORDER.index(v) if v in SEVERITY_ORDER else len(SEVERITY_ORDER)


def _open(path: Path, label: str):
    try:
        return load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        raise HuaweiInputError(f"Could not open {label} as an Excel file.") from e


def _rows_as_dicts(ws, columns: Dict[str, str], required: set) -> Optional[List[dict]]:
    """Rows below the header as dicts, or None if the sheet has no such header."""
    ws.reset_dimensions()   # the stored sheet size is not always right
    positions, rows = None, []
    for n, row in enumerate(ws.iter_rows(values_only=True)):
        if positions is None:
            found = {}
            for i, cell in enumerate(row):
                key = columns.get(_header(cell))
                if key and key not in found:
                    found[key] = i
            if required <= found.keys():
                positions = found
            elif n >= 20:
                return None
            continue
        rows.append({k: _text(row[i]) if i < len(row) else "" for k, i in positions.items()})
    return rows if positions is not None else None


# ─── Archive ─────────────────────────────────────────────────────────
def _tar_tool() -> str:
    """bsdtar reads rar, zip, 7z and tar. Windows ships it as tar.exe."""
    if sys.platform == "win32":
        tool = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe")
        tool = tool if os.path.exists(tool) else None
    else:
        tool = shutil.which("bsdtar")
    if not tool:
        raise HuaweiInputError("The server can't open archives: bsdtar is not installed.")
    return tool


def extract_reports(archive: Path, out_dir: Path) -> List[Path]:
    """Extract only the engineer report Excel files from the archive."""
    try:
        result = subprocess.run(
            [_tar_tool(), "-xf", str(archive.resolve()), "--include", REPORT_PATTERN],
            cwd=out_dir, stdin=subprocess.DEVNULL, capture_output=True,
            timeout=EXTRACT_TIMEOUT, env={**os.environ, "LC_ALL": "C.UTF-8"},
        )
    except subprocess.TimeoutExpired as e:
        raise HuaweiInputError("Extracting the compressed folder took too long.") from e

    reports = sorted(
        p for p in out_dir.rglob(REPORT_PATTERN)
        if p.is_file() and not p.is_symlink() and not p.name.startswith("~$")
    )
    error = result.stderr.decode(errors="replace").strip()
    if result.returncode != 0 and "Not found in archive" not in error:
        detail = error.splitlines()[-1] if error else f"exit code {result.returncode}"
        raise HuaweiInputError(f"Could not extract the compressed folder: {detail}")
    if not reports:
        raise HuaweiInputError("No 'Engineers Report' Excel file was found in the compressed folder.")
    return reports


# ─── Excel files ─────────────────────────────────────────────────────
def read_risks(path: Path) -> List[dict]:
    """Every risk row from every sheet that has a 'Risk Description' column."""
    columns = {"risk id": "ref", "domain": "domain", "risk description": "description"}
    risks = []
    wb = _open(path, "the risk details file")
    try:
        for ws in wb.worksheets:
            for row in _rows_as_dicts(ws, columns, {"description"}) or []:
                if row["description"]:
                    risks.append({
                        "ref": row.get("ref", ""),
                        "domain": row.get("domain") or ws.title.strip(),
                        "description": row["description"],
                    })
    finally:
        wb.close()
    if not risks:
        raise HuaweiInputError("No 'Risk Description' rows were found in the risk details file.")
    return risks


def read_report(path: Path) -> Dict[str, List[dict]]:
    """Issue rows of one engineer report, grouped by inspection item."""
    folder = path.parent.parent.name
    wb = _open(path, f"the {folder} engineer report")
    try:
        ws = next((s for s in wb.worksheets if s.title.strip().lower() == REPORT_SHEET), None)
        rows = _rows_as_dicts(ws, REPORT_COLUMNS, {"item", "node"}) if ws is not None else None
    finally:
        wb.close()
    if rows is None:
        raise HuaweiInputError(
            f"The {folder} engineer report has no usable 'Issue Summary(Aggregation)' sheet."
        )
    index: Dict[str, List[dict]] = {}
    for row in rows:
        if row["item"] and row["node"]:
            index.setdefault(_match_key(row["item"]), []).append({**row, "report": folder})
    return index


# ─── Matching ────────────────────────────────────────────────────────
def _first(rows: List[dict], key: str) -> str:
    return next((r[key] for r in rows if r.get(key)), "")


def _to_finding(risk: dict, rows: List[dict]) -> dict:
    nodes: Dict[str, dict] = {}
    for r in rows:
        node = nodes.setdefault(r["node"].upper(), {"name": r["node"], "ip": ""})
        node["ip"] = node["ip"] or r.get("ip", "")

    severities = [r["severity"] for r in rows if r.get("severity")]
    tables = ""
    if rows:
        head = ["NE Name", "NE-IP", "NE Type", "NE Version", "Severity", "Risk Information", "Report"]
        keys = ["node", "ip", "type", "version", "severity", "risk_info", "report"]
        tables = json.dumps([{
            "caption": "Issue Summary(Aggregation)",
            "rows": [head] + [[r.get(k, "") for k in keys] for r in rows],
        }])

    return {
        "finding_ref": risk["ref"][:30],
        "vendor": "Huawei",
        "domain": risk["domain"][:100],
        "category": _first(rows, "category")[:200],
        "lcs_recommendation": risk["description"],
        "severity": min(severities, key=_severity_rank)[:50] if severities else "",
        "task_description": _first(rows, "rule"),
        "vendor_recommendation": _first(rows, "suggestion"),
        "verification_cli": _first(rows, "standard"),
        "total_nodes_impacted": str(len(nodes)),
        "node_tables": tables,
        "nodes": list(nodes.values()),
    }


def build_findings(risk_file: Path, archive: Path, work_dir: Path) -> List[dict]:
    """One finding per risk row, with the nodes that have that risk.
    Risks that match nothing are kept with 0 nodes."""
    risks = read_risks(risk_file)
    reports = [(_tokens(p.parent.parent.name), read_report(p)) for p in extract_reports(archive, work_dir)]

    by_domain = {}
    for domain in {r["domain"] for r in risks}:
        wanted = _tokens(domain)
        by_domain[domain] = [index for tokens, index in reports if wanted and wanted <= tokens]
        if not by_domain[domain]:
            raise HuaweiInputError(f"The compressed folder has no engineer report for domain '{domain}'.")

    findings = []
    for risk in risks:
        key = _match_key(risk["description"])
        rows = [row for index in by_domain[risk["domain"]] for row in index.get(key, [])]
        findings.append(_to_finding(risk, rows))
    return findings
