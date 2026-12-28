"""Dump the text of a .docx to brd.txt using only the standard library.

Usage: python read_brd.py
"""

import re
import zipfile

DOCX = "COAP_BRD_Document_Dashboard.docx"
OUT = "brd.txt"

with zipfile.ZipFile(DOCX) as z:
    xml = z.read("word/document.xml").decode("utf-8", "ignore")

lines = []
for para in re.findall(r"<w:p[ >].*?</w:p>|<w:p/>", xml, re.S):
    style = re.search(r'<w:pStyle w:val="([^"]+)"', para)
    text = "".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", para, re.S))
    text = re.sub(r"<[^>]+>", "", text)
    text = (text.replace("&amp;", "&").replace("&lt;", "<")
                .replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'"))
    tag = f"[{style.group(1)}] " if style else ""
    if text.strip() or tag:
        lines.append(tag + text)

with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"{len(lines)} paragraphs -> {OUT}")
