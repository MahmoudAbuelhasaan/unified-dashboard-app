"""
PDF parser for extracting IGW findings from Routing Audit reports.
Adapted from extract_igw.py.
"""

import pdfplumber
import re
from typing import List, Dict
from pathlib import Path


def extract_audit_findings(pdf_path: str | Path) -> List[Dict[str, str]]:
    """
    Extract all health-check and configuration audit findings from a routing audit PDF.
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

        full_text = ""
        for i, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            # Clean up running headers on this page
            text = re.sub(r'^\s*STC Unified Routing Audit Report.*$', '', text, flags=re.MULTILINE | re.IGNORECASE)
            # Clean up standalone page numbers (usually at the very bottom or top of page)
            text = re.sub(r'^\s*\d+\s*$', '', text, flags=re.MULTILINE)
            full_text += text + "\n"

    # Regex to match finding headers like "4.1.2 Prefix limit breaches..." followed by a
    # severity line. Most findings use "Severity | Major", but some use an alternate
    # phrasing such as "Severity of this audit Gap: Critical", so the separator between
    # "Severity" and the level may be a pipe or a colon (with arbitrary words in between).
    # Group 1: Section number
    # Group 2: Finding title / LCS Recommendation
    # Group 3: Severity
    pattern = re.compile(
        r'^([45]\.\d+\.\d+(?:\.\d+)?)\s+(.+?)\n\s*Severity[^\n]*?[|:]\s*(Critical|Major|Medium|Low)',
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
        })

    return findings
