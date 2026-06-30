"""
PDF First-Page Parser
Extracts metadata fields and tables from the first page of each PDF.
"""

import pdfplumber
import json
import re
from pathlib import Path


def parse_first_page(pdf_path):
    """Parse only the first page of a PDF."""
    with pdfplumber.open(pdf_path) as pdf:
        page = pdf.pages[0]
        text = page.extract_text() or ""
        lines = [l.strip() for l in text.split("\n") if l.strip()]

        # --- Extract key-value fields ---
        fields = {}
        field_keys = ["Generated For", "Deliverable", "Domains", "Generated On", "Version"]
        for line in lines:
            if line == "Document Control":
                break
            for key in field_keys:
                if line.startswith(key):
                    # Remove the key and any leading ": " or " : "
                    value = line[len(key):].strip().strip(": ").strip()
                    fields[key] = value
                    break

        # --- Extract Document Control table ---
        doc_control = []
        in_dc = False
        for line in lines:
            if line == "Document Control":
                in_dc = True
                continue
            if in_dc and line.startswith("Reviewers"):
                break
            if in_dc:
                # Skip header row
                if "Version" in line and "Date Issued" in line:
                    continue
                # Match rows like: "1.0 15-Apr-2026 Draft HPE Juniper TSS Team Initial Draft Issued"
                row_match = re.match(
                    r'^(\d+\.\d+)\s+(\d{1,2}-\w{3}-\d{4})\s+(\S+(?:\s+\S+)?)\s+(HPE\s+Juniper\s+TSS\s+Team)\s+(.+)$',
                    line
                )
                if row_match:
                    doc_control.append({
                        "Version": row_match.group(1),
                        "Date Issued": row_match.group(2),
                        "Status": row_match.group(3),
                        "Author": row_match.group(4),
                        "Reason for Change": row_match.group(5)
                    })

        # --- Extract Reviewers table ---
        reviewers = []
        in_rv = False
        for line in lines:
            if line.startswith("Reviewers"):
                in_rv = True
                continue
            if in_rv and ("Intellectual" in line or "Property" in line or "HPE Business" in line):
                break
            if in_rv:
                if line.startswith("Department"):
                    continue
                # Match rows like: "HPE Juniper TSS Team Samer Sammour 21-Feb-2026"
                row_match = re.match(r'^(.+?Team)\s+(.+?)\s+(\d{1,2}-\w{3}-\d{4})$', line)
                if not row_match:
                    # Fallback: grab everything before the date as dept+name
                    row_match = re.match(r'^(.+)\s+(\d{1,2}-\w{3}-\d{4})$', line)
                    if row_match:
                        parts = row_match.group(1).strip()
                        date = row_match.group(2)
                        # Split name from department (last 2 words = name)
                        words = parts.split()
                        if len(words) >= 3:
                            name = " ".join(words[-2:])
                            dept = " ".join(words[:-2])
                        else:
                            name = parts
                            dept = ""
                        reviewers.append({
                            "Department": dept,
                            "Name": name,
                            "Approval Date": date
                        })
                else:
                    reviewers.append({
                        "Department": row_match.group(1).strip(),
                        "Name": row_match.group(2).strip(),
                        "Approval Date": row_match.group(3)
                    })

        return {
            "file": pdf_path.name,
            "fields": fields,
            "document_control": doc_control,
            "reviewers": reviewers
        }


def main():
    workspace = Path(r"c:\Users\Mahmoud Abuelhassan\Desktop\pdf parsing usecase")

    pdfs = [
        ("STC Unified Security Audit Report - April 2026 Ver1.pdf", "output_security_audit.json"),
        ("Unified Routing Devices Audit + Configuration Best Practices Report - February 2026 Ver1.1 (1).pdf", "output_routing_audit.json"),
    ]

    for pdf_name, out_name in pdfs:
        pdf_path = workspace / pdf_name
        if not pdf_path.exists():
            print(f"Not found: {pdf_name}")
            continue

        data = parse_first_page(pdf_path)
        out_path = workspace / out_name
        out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Done: {out_name}")
        print(json.dumps(data, indent=2, ensure_ascii=False))
        print()


if __name__ == "__main__":
    main()
