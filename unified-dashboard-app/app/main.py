"""
Unified Dashboard service.

One FastAPI app serving three dashboards behind a shared nav:
  - Routing Audit   → pages under /audit,   API under /api/audit
  - Security Audit  → pages under /security, API under /api/security
  - Huawei TSS      → pages under /huawei,  API under /api/huawei

The dashboards reuse the same frontend (rendered from templates with the
section injected) and the same DB engine, but keep separate tables.
"""

import os

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, RedirectResponse

from .audit.routes import router as audit_router
from .security.routes import router as security_router
from .huawei.routes import router as huawei_router

app = FastAPI(title="STC Unified Dashboards", version="1.0.0")

BASE_DIR = os.path.dirname(__file__)
STATIC_DIR = os.path.join(BASE_DIR, "static")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# ─── API routers ─────────────────────────────────────────────────────
app.include_router(audit_router)
app.include_router(security_router)
app.include_router(huawei_router)

# ─── Section registry ────────────────────────────────────────────────
SECTIONS = {
    "audit":    {"title": "Routing Audit",  "subtitle": "Routing Devices Audit"},
    "security": {"title": "Security Audit", "subtitle": "Security & Switching Audit"},
    # Optional keys: "index" = own dashboard template,
    # "labels" = text replaced in the shared details and nodes pages.
    "huawei": {
        "title": "Huawei TSS",
        "subtitle": "Huawei Health Check",
        "index": "huawei.html",
        "labels": {
            "Parsed from PDF": "Risk details",
            "· AI generated, editable": "· from the engineer report, editable",
            "Tables from the PDF": "Rows from the engineer reports",
            "No nodes were found in this finding\\'s PDF tables.": "No nodes match this risk in the engineer reports.",
            "No tables found. Upload the PDF again if it was uploaded before tables were stored.": "No matching rows in the engineer reports.",
            "Could not load the PDF tables.": "Could not load the report rows.",
            "No proposed CLI yet. Run AI analysis on the dashboard.": "No proposed CLI yet.",
        },
    },
}

# Menu tabs, one per vendor. A tab with several sections opens the first one
# and shows a switch between them at the top of the dashboard.
VENDORS = [
    {
        "title": "Juniper", "icon": "⇄", "sections": ["audit", "security"],
        "blurb": "Upload the routing and security audit PDFs, track findings and run commands on nodes.",
    },
    {
        "title": "Huawei", "icon": "◈", "sections": ["huawei"],
        "blurb": "Upload the risk details Excel and the engineering reports, track risks and run commands on nodes.",
    },
]


def _vendor_of(section: str) -> dict:
    return next(v for v in VENDORS if section in v["sections"])


def _section_switch(section: str) -> str:
    """Links between the sections of one vendor; empty when there is only one."""
    vendor = _vendor_of(section)
    if len(vendor["sections"]) < 2:
        return ""
    links = "".join(
        f'<a class="btn" href="/{key}"{" aria-current=page" if key == section else ""}>{SECTIONS[key]["title"]}</a>'
        for key in vendor["sections"]
    )
    return f'\n<nav class="ops-segments section-switch" aria-label="{vendor["title"]} dashboards">{links}</nav>'


def _read(name: str) -> str:
    with open(os.path.join(TEMPLATES_DIR, name), encoding="utf-8") as f:
        return f.read()


# ─── COAP shell (UI Kit v1.4): app rail + mini-app menu + header ────
# <head> bits shared by every page. The theme is set before paint.
HEAD = """<meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <script>
        document.documentElement.dataset.theme = localStorage.getItem('coap-theme') || 'dark';
        if (localStorage.getItem('coap-nav') === 'collapsed') document.documentElement.classList.add('nav-collapsed');
    </script>
    <link rel="stylesheet" href="/static/coap-theme.css">
    <link rel="stylesheet" href="/static/style.css">
    <script src="/static/shell.js"></script>"""

RAIL = """<aside aria-label="Application launcher" class="rail">
    <a class="rail-app active" href="/" aria-current="page" title="TSS Audit">
        <span class="app-icon" style="--app-color:#e8b65d"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" viewBox="0 0 24 24"><path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z M8 12l3 3 5-5"></path></svg></span>
        <span>TSS Audit</span>
    </a>
</aside>"""


def _sidebar(active: str) -> str:
    def link(href, icon, label, is_active):
        cur = ' aria-current="page"' if is_active else ""
        cls = "navlink active" if is_active else "navlink"
        return f'<a class="{cls}" href="{href}"{cur}><span aria-hidden="true">{icon}</span>{label}</a>'

    dashboards = "".join(
        link(f"/{v['sections'][0]}", v["icon"], v["title"], active in v["sections"])
        for v in VENDORS
    )
    return f"""<aside class="sidebar" id="sidebar">
    <div class="brand"><img src="/static/coap1.png" alt="" class="logo-img">
        <div>TSS Audit<small>Findings tracker</small></div></div>
    <nav aria-label="Mini app navigation">
        <div class="navlabel">Overview</div>
        {link("/", "▦", "Home", active == "")}
        <div class="navlabel">Dashboards</div>
        {dashboards}
    </nav>
    <div class="push"></div>
    <small style="color:#9caac8;padding:12px">● COAP platform</small>
</aside>"""


def _shell_open(active: str, crumbs: list, wide: bool = False) -> str:
    """Rail + menu + header with breadcrumb. `crumbs` = [(label, href or None)];
    the last crumb has id="crumb" so pages can rename it."""
    parts = ['<span class="muted">COAP</span>']
    for i, (label, href) in enumerate(crumbs):
        parts.append('<span class="muted" aria-hidden="true">/</span>')
        if i == len(crumbs) - 1:
            parts.append(f'<strong id="crumb" aria-current="page">{label}</strong>')
        else:
            parts.append(f'<a href="{href}">{label}</a>')
    main_cls = "main main-wide" if wide else "main"
    # The host app rail (RAIL) is not shown: only the mini-app menu.
    return f"""{_sidebar(active)}
<button aria-controls="sidebar" aria-expanded="true" aria-label="Hide menu" class="nav-edge" id="menu-toggle" type="button">‹</button>
<div class="shell">
<header class="topbar">
    <div class="row">
        <nav aria-label="Breadcrumb" class="crumbs">{"".join(parts)}</nav>
    </div>
    <div class="row"><button class="btn sm" id="theme-toggle" type="button">☾ Dark</button></div>
</header>
<main class="{main_cls}" id="main">"""


SHELL_CLOSE = "</main>\n</div>"

PAGES = {
    # template: (last crumb label, wide workspace?)
    "index.html": (None, False),
    "edit.html": ("Finding details", False),
    "nodes.html": ("Nodes", True),
}


def _no_cache(html: str) -> HTMLResponse:
    resp = HTMLResponse(html)
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return resp


def _render(template: str, section: str) -> HTMLResponse:
    meta = SECTIONS[section]
    last, wide = PAGES[template]
    vendor = _vendor_of(section)
    crumbs = [(vendor["title"], f"/{vendor['sections'][0]}"), (meta["title"], f"/{section}")]
    if last:
        crumbs.append((last, None))
    switch = _section_switch(section) if template == "index.html" else ""
    source = _read(meta.get("index", template) if template == "index.html" else template)
    for old, new in meta.get("labels", {}).items():
        source = source.replace(old, new)
    html = (
        source
        .replace("__HEAD__", HEAD)
        .replace("__SHELL_OPEN__", _shell_open(section, crumbs, wide) + switch)
        .replace("__SHELL_CLOSE__", SHELL_CLOSE)
        .replace("__SECTION__", section)
        .replace("__API_BASE__", f"/api/{section}")
        .replace("__SECTION_BASE__", f"/{section}")
        .replace("__TITLE__", meta["title"])
        .replace("__SUBTITLE__", meta["subtitle"])
    )
    return _no_cache(html)


# ─── Landing ─────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def landing():
    cards = "".join(
        f'''<section class="card span6">
                <div class="eyebrow">{" · ".join(SECTIONS[key]["title"] for key in v["sections"])}</div>
                <h2 style="margin-top:8px">{v["title"]}</h2>
                <p class="muted">{v["blurb"]}</p>
                <a class="btn primary" href="/{v["sections"][0]}">Open {v["title"]}</a>
            </section>'''
        for v in VENDORS
    )
    html = (
        _read("landing.html")
        .replace("__HEAD__", HEAD)
        .replace("__SHELL_OPEN__", _shell_open("", [("Home", None)]))
        .replace("__SHELL_CLOSE__", SHELL_CLOSE)
        .replace("__CARDS__", cards)
    )
    return _no_cache(html)


# ─── Section pages ───────────────────────────────────────────────────
@app.get("/{section}", response_class=HTMLResponse)
async def dashboard_page(section: str):
    if section not in SECTIONS:
        raise HTTPException(status_code=404)
    return _render("index.html", section)


@app.get("/{section}/edit/{finding_id}", response_class=HTMLResponse)
async def edit_page(section: str, finding_id: int):
    if section not in SECTIONS:
        raise HTTPException(status_code=404)
    return _render("edit.html", section)


@app.get("/{section}/nodes/{finding_id}", response_class=HTMLResponse)
async def nodes_page(section: str, finding_id: int):
    if section not in SECTIONS:
        raise HTTPException(status_code=404)
    return _render("nodes.html", section)
