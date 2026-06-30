"""
Unified Dashboard service.

One FastAPI app serving two dashboards behind a shared nav:
  - Routing Audit   → pages under /audit,   API under /api/audit
  - Security Audit  → pages under /security, API under /api/security

The two dashboards reuse the same frontend (rendered from templates with the
section injected) and the same DB engine, but keep separate tables.
"""

import os

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, RedirectResponse

from .audit.routes import router as audit_router
from .security.routes import router as security_router

app = FastAPI(title="STC Unified Dashboards", version="1.0.0")

BASE_DIR = os.path.dirname(__file__)
STATIC_DIR = os.path.join(BASE_DIR, "static")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# ─── API routers ─────────────────────────────────────────────────────
app.include_router(audit_router)
app.include_router(security_router)

# ─── Section registry ────────────────────────────────────────────────
SECTIONS = {
    "audit":    {"title": "Routing Audit",  "subtitle": "Routing Devices Audit"},
    "security": {"title": "Security Audit", "subtitle": "Security & Switching Audit"},
}


def _read(name: str) -> str:
    with open(os.path.join(TEMPLATES_DIR, name), encoding="utf-8") as f:
        return f.read()


def _nav(active: str) -> str:
    """Build the nav bar links, marking the active section."""
    links = []
    for key, meta in SECTIONS.items():
        cls = "nav-link active" if key == active else "nav-link"
        links.append(f'<a class="{cls}" href="/{key}">{meta["title"]}</a>')
    return "".join(links)


def _render(template: str, section: str) -> HTMLResponse:
    meta = SECTIONS[section]
    html = (
        _read(template)
        .replace("__SECTION__", section)
        .replace("__API_BASE__", f"/api/{section}")
        .replace("__SECTION_BASE__", f"/{section}")
        .replace("__TITLE__", meta["title"])
        .replace("__NAV__", _nav(section))
    )
    resp = HTMLResponse(html)
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return resp


# ─── Landing ─────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def landing():
    cards = "".join(
        f'''<a class="landing-card" href="/{key}">
                <div class="landing-card-title">{meta["title"]}</div>
                <div class="landing-card-sub">{meta["subtitle"]}</div>
            </a>'''
        for key, meta in SECTIONS.items()
    )
    resp = HTMLResponse(_read("landing.html").replace("__CARDS__", cards).replace("__NAV__", _nav("")))
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return resp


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
