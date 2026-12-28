"""Debug: show why a routing PDF yields no findings. Usage: python check_pdf.py <pdf>"""
import re
import sys

import pdfplumber

from app.audit.parser import extract_audit_findings

path = sys.argv[1]

with pdfplumber.open(path) as pdf:
    print("pages:", len(pdf.pages))
    text = "\n".join((p.extract_text() or "") for p in pdf.pages)

print("text chars:", len(text))
print("\n--- heading-like lines (4.x.y / 5.x.y) ---")
for line in text.split("\n"):
    if re.match(r'^\s*[45]\.\d+(\.\d+)*\s', line) and "...." not in line:
        print(repr(line))

print("\n--- lines containing 'Severity' ---")
for line in text.split("\n"):
    if "severity" in line.lower():
        print(repr(line))

print("\n--- findings parsed ---")
findings = extract_audit_findings(path)
print(len(findings))
for f in findings:
    print(f["finding_ref"], "|", f["severity"], "|", f["category"], "|",
          f["domain"], "|", f["total_nodes_impacted"], "|", f["lcs_recommendation"][:60])
