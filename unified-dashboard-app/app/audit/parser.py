"""
PDF parser for routing reports. Handles two report formats:

1. STC Unified Routing Audit — sections 4.x.y / 5.x.y.z, each with a
   "Severity | <level>" line under the heading.
2. STC National Day Assessment (quarterly "Network Assessment Report") —
   two-level headings (5.12), plus a section 6 "Log Analysis" where the
   severity lives inside the tables instead of under the heading.

The format is detected from the PDF text, so both upload to the same dashboard.
"""

import pdfplumber
import re
from typing import List, Dict
from pathlib import Path

from ..pdf_tables import page_text_with_tables, tables_in, prose_text

# Domains named in National Day table captions, e.g. "Table 10: IGW – ...".
NDA_DOMAINS = ["IGW", "SDN", "DCGW", "BNG", "MPLS", "VII", "DSL", "NorthStar"]

# Worst-first, used to pick one severity for a Log Analysis finding.
SEVERITY_ORDER = ["Critical", "Major", "Medium", "Minor", "Low"]

MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December")


def extract_report_date(text: str) -> str:
    """
    Report generation date, used to prefill "Delivered On".

    Reports date themselves as "September-2026" or "February 2026" on the
    cover/running header. Returns "" when no date is found.
    """
    m = re.search(rf'\b({MONTHS})[\s\-]+(\d{{4}})\b', text, re.IGNORECASE)
    if m:
        return f"{m.group(1).capitalize()} {m.group(2)}"
    m = re.search(r'\b(\d{1,2}[-/][A-Za-z]{3}[-/]\d{4})\b', text)
    return m.group(1) if m else ""


def extract_audit_findings(pdf_path: str | Path) -> List[Dict[str, str]]:
    """
    Extract findings from a routing report PDF.

    Returns a list of dicts with keys:
        - vendor
        - domain
        - category
        - lcs_recommendation
        - severity
        - action_required
        - total_nodes_impacted
    """
    findings = []
    vendor = "Juniper"  # default
    report_date = ""

    with pdfplumber.open(pdf_path) as pdf:
        if len(pdf.pages) > 0:
            # Analyze cover page for vendor
            cover_text = pdf.pages[0].extract_text() or ""
            cover_lower = cover_text.lower()
            if "juniper" in cover_lower:
                vendor = "Juniper"
            elif "cisco" in cover_lower:
                vendor = "Cisco"
            elif "huawei" in cover_lower:
                vendor = "Huawei"
            elif "nokia" in cover_lower:
                vendor = "Nokia"

            # Report date from the first pages, before running headers are stripped.
            head_text = "\n".join((p.extract_text() or "") for p in pdf.pages[:3])
            report_date = extract_report_date(head_text)

        full_text = ""
        table_store = []  # every PDF table; markers in full_text point here
        for i, page in enumerate(pdf.pages):
            text = page_text_with_tables(page, table_store)
            # Clean up running headers on this page
            text = re.sub(r'^\s*STC Unified Routing Audit Report.*$', '', text, flags=re.MULTILINE | re.IGNORECASE)
            text = re.sub(r'^\s*Network Assessment Report\s+\S+\s*$', '', text, flags=re.MULTILINE | re.IGNORECASE)
            text = re.sub(r'^\s*Juniper Business Use Only\s*\d*\s*$', '', text, flags=re.MULTILINE | re.IGNORECASE)
            # Clean up standalone page numbers (usually at the very bottom or top of page)
            text = re.sub(r'^\s*\d+\s*$', '', text, flags=re.MULTILINE)
            full_text += text + "\n"

    if _is_national_day(full_text):
        return _extract_national_day(full_text, vendor, report_date, table_store)

    # Finding header followed by a severity line. Supported layouts:
    #   "4.1.2 Title" + "Severity | Major"            (older reports)
    #   "4.1.2 Title" + "Severity of this audit Gap: Critical"
    #   "4.1 Title"   + "SEVERITY ●●○ Major"           (Oct 2026+; dot scale, no separator)
    # Up to 4 lines may sit between heading and severity: a wrapped title, or the
    # blank lines left by a page break. They must not be another heading.
    # Group 1: Section number  Group 2: title  Group 3: lines in between  Group 4: severity
    pattern = re.compile(
        r'^(\d+\.\d+(?:\.\d+){0,2})\s+([^\n]+?)[ \t]*\n'
        r'((?:(?![ \t]*\d+\.\d+\s)(?![ \t]*Severity\b)[^\n]*\n){0,4}?)'
        r'[ \t]*Severity\b[^\n]*?\b(Critical|Major|Medium|Minor|Low)\b',
        re.MULTILINE | re.IGNORECASE
    )

    domain_mapping_4 = {
        "1": "IGW",
        "2": "SDN, DCGW & BNG",
        "3": "VII",
        "4": "MPLS (DC-PE + North)",
        "5": "NorthStar"
    }

    domain_mapping_5 = {
        "1": "IGW",
        "2": "SDN, DCGW & BNG",
        "3": "VII",
        "4": "MPLS (DC-PE + North)"
    }

    # Each head: (start, body_start, section_num, title, severity, category)
    heads = []
    for match in pattern.finditer(full_text):
        title = match.group(2).strip()
        # A single short line right under the heading is the wrapped title.
        between = [l.strip() for l in (match.group(3) or "").split("\n") if l.strip()]
        if len(between) == 1 and len(between[0]) < 80 and not between[0].startswith("[["):
            title += " " + between[0]
        heads.append((match.start(), match.end(), match.group(1).strip(), title,
                      match.group(4).strip().capitalize()))

    # Headings with no severity line (any section, e.g. "6.1 KRT Queue Retries")
    # are findings too, with severity empty.
    heads += _heads_without_severity(full_text, {h[2] for h in heads})
    heads.sort(key=lambda h: h[0])
    chapters = _chapter_titles(full_text, heads)

    for idx, (_, body_start, section_num, title, severity) in enumerate(heads):
        # Clean up title (remove dots from TOC if any, line breaks)
        title = re.sub(r'\.{2,}.*', '', title)  # remove trailing TOC dots/page number
        title = re.sub(r'\s+', ' ', title).strip()

        # Extract text block for this finding to search for hostnames
        end_pos = heads[idx + 1][0] if idx + 1 < len(heads) else len(full_text)
        section_text = full_text[body_start:end_pos]

        # Determine category and domain
        parts = section_num.split('.')
        main_sec = parts[0]
        sub_sec = parts[1] if len(parts) > 1 else ""
        # Older reports group findings by domain (4.<domain>.<n>). Two-level
        # numbers (4.<n>) don't, so the domain comes from table captions instead.
        by_domain = len(parts) >= 3

        if main_sec == "4" and severity:
            category = "Network Health-Check"
            domain = domain_mapping_4.get(sub_sec, "Other") if by_domain else ""
        elif main_sec == "5" and severity:
            category = "Configuration Audit"
            domain = domain_mapping_5.get(sub_sec, "Other") if by_domain else ""
        else:
            # Other chapters: category = chapter title ("Log Analysis", "End of Support" ...)
            category = chapters.get(main_sec) or "Other"
            domain = ""
        if not domain:
            domain = _nda_domains(section_text) or "Other"

        # Extract hostnames
        hostname_re = re.compile(
            r'\b(?:PE|JD|RY|LA|LAS|YA|SA|CorePTX10K|isp|BNG|DCGW|SDN)-[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*\b',
            re.IGNORECASE
        )
        nodes = set()
        for node in hostname_re.findall(section_text):
            node_clean = re.sub(r'-re[0-9]+(?:-fpc[0-9]+)?$', '', node, flags=re.I)
            nodes.add(node_clean)

        total_nodes_impacted = str(len(nodes)) if len(nodes) > 0 else ""

        findings.append({
            "vendor": vendor,
            "domain": domain,
            "category": category,
            "lcs_recommendation": title,
            "severity": severity,
            "action_required": "",
            "total_nodes_impacted": total_nodes_impacted,
            "delivered_on": report_date,
            "node_tables": tables_in(section_text, table_store),
            "finding_ref": section_num,
            "finding_text": prose_text(section_text),
        })

    return findings


_HEAD_RE = re.compile(r'^[ \t]*(\d+\.\d+(?:\.\d+){0,2})[ \t]+([A-Za-z(][^\n]*?)[ \t]*$', re.MULTILINE)
_TABLE_SPAN_RE = re.compile(r'\[\[TABLE:\d+\]\].*?\[\[/TABLE\]\]', re.DOTALL)


def _heads_without_severity(full_text: str, known_refs: set) -> list:
    """
    Numbered headings ("6.1 KRT Queue Retries ...") that have no severity line.
    Skips table-of-contents lines, text inside PDF tables, refs already found,
    and group headings that have sub-sections (old reports' "4.1 IGW").
    Returns head tuples (start, body_start, section_num, title, "").
    """
    tables = [(m.start(), m.end()) for m in _TABLE_SPAN_RE.finditer(full_text)]

    def in_table(pos):
        return any(a <= pos < b for a, b in tables)

    found = {}
    for m in _HEAD_RE.finditer(full_text):
        ref, title = m.group(1), m.group(2)
        if ref in known_refs or "..." in title or in_table(m.start()):
            continue
        found[ref] = (m.start(), m.end(), ref, title, "")  # last one wins (body, not TOC)

    all_refs = known_refs | set(found)
    return [h for ref, h in found.items()
            if not any(r.startswith(ref + ".") for r in all_refs)]


def _chapter_titles(full_text: str, heads: list) -> dict:
    """Chapter number → title ("6" → "Log Analysis"), from the "<n> Title" line
    closest before that chapter's first finding."""
    first_pos = {}
    for start, _, ref, _, _ in heads:
        first_pos.setdefault(ref.split(".")[0], start)

    titles = {}
    for m in re.finditer(r'^[ \t]*(\d{1,2})[ \t]+([A-Z][^\n]{2,90}?)[ \t]*$',
                         full_text, re.MULTILINE):
        num = m.group(1)
        title = m.group(2)
        if title.endswith(".") or "..." in title:   # prose / table-of-contents line
            continue
        if title.count("(") > title.count(")"):      # title wrapped: "... (July" + "2026)"
            nxt = full_text[m.end():].lstrip("\n").split("\n", 1)[0].strip()
            if nxt and len(nxt) < 40:
                title = f"{title} {nxt}"
        if num in first_pos and m.start() < first_pos[num]:
            titles[num] = title.strip()   # keeps the closest one before
    return titles


# ─── National Day Assessment ────────────────────────────────────────────

def _is_national_day(full_text: str) -> bool:
    """True for the quarterly National Day / Network Assessment report."""
    head = full_text[:8000]
    return bool(
        re.search(r'National Day Assessment', head, re.IGNORECASE)
        or re.search(r'Network Assessment Report', head, re.IGNORECASE)
    )


def _extract_national_day(full_text: str, vendor: str, report_date: str = "",
                          table_store: list | None = None) -> List[Dict[str, str]]:
    """
    Parse sections 5 (Network Assessment) and 6 (Log Analysis).

    Section 5 headings are two-level ("5.12 BGP Error Tolerance") and are
    followed by a "Severity | Major" line, sometimes after a wrapped title.
    Section 6 headings are "6.1.7 ..." with no severity line — the severity is
    a column inside the finding's tables, so the worst one in the block wins.
    """
    lines = full_text.split("\n")

    heading_re = re.compile(r'^\s*((?:5\.\d+)|(?:6\.\d+\.\d+))\s+(\S.*)$')
    severity_re = re.compile(r'^\s*Severity[^\n]*?[|:]\s*(Critical|Major|Medium|Minor|Low)\b', re.IGNORECASE)

    # Collect heading positions first so each finding's text block is easy to slice.
    heads = []
    for idx, line in enumerate(lines):
        if "...." in line:          # table-of-contents entry
            continue
        m = heading_re.match(line)
        if m:
            heads.append((idx, m.group(1), m.group(2).strip()))

    findings = []
    for pos, (line_idx, section_num, title) in enumerate(heads):
        end_idx = heads[pos + 1][0] if pos + 1 < len(heads) else len(lines)
        block = lines[line_idx + 1:end_idx]

        severity = ""
        if section_num.startswith("5."):
            category = "Network Assessment"
            # Title can wrap; everything up to the Severity line belongs to it.
            extra = []
            for offset, line in enumerate(block[:4]):
                sev = severity_re.match(line)
                if sev:
                    severity = sev.group(1).capitalize()
                    title = " ".join([title] + extra)
                    block = block[offset + 1:]
                    break
                extra.append(line.strip())
        else:
            category = "Log Analysis"
            severity = _worst_severity("\n".join(block))

        title = re.sub(r'\s+', ' ', title).strip()
        block_text = "\n".join(block)

        findings.append({
            "vendor": vendor,
            "domain": _nda_domains(block_text),
            "category": category,
            "lcs_recommendation": title,
            "severity": severity,
            "action_required": "",
            "total_nodes_impacted": _nda_node_count(block_text),
            "delivered_on": report_date,
            "node_tables": tables_in(block_text, table_store or []),
            "finding_ref": section_num,
            "finding_text": prose_text(block_text),
        })

    return findings


def _worst_severity(text: str) -> str:
    """Highest severity word appearing in a Log Analysis block."""
    for level in SEVERITY_ORDER:
        if re.search(rf'\b{level}\b', text, re.IGNORECASE):
            return level
    return ""


def _nda_domains(block_text: str) -> str:
    """Domains named in the block's table captions ("Table 10: IGW – ...")."""
    found = []
    for caption in re.findall(r'^\s*Table\s+\d+:\s*([^\n]+)', block_text, re.MULTILINE):
        word = caption.split("–")[0].split("-")[0].strip()
        for domain in NDA_DOMAINS:
            if word.upper() == domain.upper() and domain not in found:
                found.append(domain)
    return ", ".join(found)


def _nda_node_count(block_text: str) -> str:
    """Count unique node names in the block (AB-IGW-R3, CorePTX10K-Bur-601-1, ...)."""
    node_re = re.compile(r'\b[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+){2,}\b')
    nodes = set()
    for token in node_re.findall(block_text):
        if not re.search(r'\d', token):          # config words like log-out-on-disconnect
            continue
        if not token[0].isupper():
            continue
        clean = re.sub(r'[-_]re[0-9]*(?:[-_]fpc[0-9]+)?$', '', token, flags=re.I)
        nodes.add(clean.upper())
    return str(len(nodes)) if nodes else ""
