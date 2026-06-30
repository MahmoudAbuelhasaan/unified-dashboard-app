"""
Extract IGW findings from Routing Audit PDF into CSV.
Columns: Vendor, Domain, LCS Recommendation Provided, action required
"""

import pdfplumber
import csv
import re
from pathlib import Path


def extract_igw_findings(pdf_path):
    """Extract IGW (section 4.1.x) health-check findings from routing audit PDF."""
    findings = []

    with pdfplumber.open(pdf_path) as pdf:
        # IGW health-check is on pages 11-21 (0-indexed: 10-21)
        # based on the TOC: 4.1.1 starts on page 11, 4.1.18 ends around page 21
        # Section 4.2 starts after that
        igw_text = ""
        for i in range(10, 22):  # pages 11-22
            page = pdf.pages[i]
            text = page.extract_text() or ""
            igw_text += text + "\n"

    # Find all section headers with severity
    section_pattern = re.compile(
        r'(4\.1\.(\d+))\s+(.+?)\n\s*Severity\s*\|\s*(Critical|Major)',
        re.DOTALL
    )

    for match in section_pattern.finditer(igw_text):
        section_num = match.group(1)
        sub_num = int(match.group(2))
        title = match.group(3).strip()
        severity = match.group(4).strip()

        # Only 4.1.1 through 4.1.18
        if sub_num > 18:
            continue

        # Clean up title (remove dots from TOC, line breaks)
        title = re.sub(r'\.{2,}.*', '', title)  # remove "...page num"
        title = re.sub(r'\s+', ' ', title).strip()

        findings.append({
            "Vendor": "Juniper",
            "Domain": "IGW",
            "LCS Recommendation Provided": title,
            "action required": severity
        })

    return findings


def main():
    workspace = Path(r"c:\Users\Mahmoud Abuelhassan\Desktop\pdf parsing usecase")
    pdf_path = workspace / "Unified Routing Devices Audit + Configuration Best Practices Report - February 2026 Ver1.1 (1).pdf"
    csv_path = workspace / "igw_findings.csv"

    findings = extract_igw_findings(pdf_path)

    # Write CSV
    headers = ["Vendor", "Domain", "LCS Recommendation Provided", "action required"]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        for finding in findings:
            writer.writerow(finding)

    print(f"Extracted {len(findings)} IGW findings to: {csv_path.name}\n")
    # Print results
    print(f"{'Vendor':<10} {'Domain':<8} {'LCS Recommendation Provided':<55} {'action required'}")
    print("-" * 95)
    for f in findings:
        print(f"{f['Vendor']:<10} {f['Domain']:<8} {f['LCS Recommendation Provided']:<55} {f['action required']}")


if __name__ == "__main__":
    main()
