"""
PDF parser for extracting findings from STC Unified Security Audit reports.
Mirrors the routing-audit parser but is tuned for the Security/Switching report
(domains, running header and node-name patterns differ).
"""

import pdfplumber
import re
from typing import List, Dict
from pathlib import Path

from ..audit.parser import extract_report_date
from ..pdf_tables import page_text_with_tables, tables_in, prose_text


def extract_audit_findings(pdf_path: str | Path) -> List[Dict[str, str]]:
    """
    Extract all health-check and configuration audit findings from a security audit PDF.
    Supports sections 4.x.y and 5.x.y.z.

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
            text = re.sub(r'^\s*STC Unified Security.*Audit Report.*$', '', text, flags=re.MULTILINE | re.IGNORECASE)
            # Clean up standalone page numbers (usually at the very bottom or top of page)
            text = re.sub(r'^\s*\d+\s*$', '', text, flags=re.MULTILINE)
            full_text += text + "\n"

    # Regex to match finding headers like "4.1.2 Unknown SNMP Trap-Host..." followed by a
    # severity line. Most findings use "Severity | Major", but the separator between
    # "Severity" and the level may be a pipe or a colon (with arbitrary words in between).
    # Group 1: Section number
    # Group 2: Finding title / LCS Recommendation
    # Group 3: Severity
    pattern = re.compile(
        r'^([45]\.\d+\.\d+(?:\.\d+)?)\s+(.+?)\n\s*Severity[^\n]*?[|:]\s*(Critical|Major|Medium|Minor|Low)',
        re.MULTILINE | re.IGNORECASE
    )

    # Security/Switching report domains, keyed by the sub-section number (4.x / 5.x).
    domain_mapping_4 = {
        "1": "Gi, SDN, IMS, Gp, OAM Firewalls",
        "2": "QFXs/EX4300/EX4200",
    }

    domain_mapping_5 = {
        "1": "Gi, SDN, OAM, IMS, Gp Firewalls",
        "2": "QFXs/EX4300/EX4200",
    }

    matches = list(pattern.finditer(full_text))

    for idx, match in enumerate(matches):
        section_num = match.group(1).strip()
        title = match.group(2).strip()
        severity = match.group(3).strip()

        # Clean up title (remove dots from TOC if any, line breaks)
        title = re.sub(r'\.{2,}.*', '', title)  # remove trailing TOC dots/page number
        title = re.sub(r'\s+', ' ', title).strip()

        # Determine category and domain
        parts = section_num.split('.')
        main_sec = parts[0]
        sub_sec = parts[1] if len(parts) > 1 else ""

        if main_sec == "4":
            category = "Network Health-Check"
            domain = domain_mapping_4.get(sub_sec, "Other")
        elif main_sec == "5":
            category = "Configuration Audit"
            domain = domain_mapping_5.get(sub_sec, "Other")
        else:
            category = "Other"
            domain = "Other"

        # Extract text block for this finding to search for hostnames
        start_pos = match.end()
        end_pos = matches[idx + 1].start() if idx + 1 < len(matches) else len(full_text)
        section_text = full_text[start_pos:end_pos]

        # Extract hostnames. Security/Switching nodes are SRX/QFX/EX firewalls & switches,
        # e.g. ViiSEG-SRX5800-MSL-DEF-1, VII-SRX1500-SAH-211-1, SDN-FW-MUJ-1, QFX5100-...
        hostname_re = re.compile(
            r'\b(?:Vii[A-Za-z]*-SRX|VII-SRX|SRX|QFX|EX|SDN-FW|FW)[0-9A-Za-z]*(?:-[A-Za-z0-9]+)*\b',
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
