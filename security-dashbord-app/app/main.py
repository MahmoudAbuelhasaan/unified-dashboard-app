"""
FastAPI application — PDF Security Audit Dashboard.
Upload PDF reports, parse findings, view/edit in a dashboard.
"""

import os
import tempfile
from typing import List, Optional

from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, delete

from .database import get_db, Finding, Upload
from .schemas import FindingResponse, FindingUpdate, UploadResponse
from .parser import extract_audit_findings

app = FastAPI(title="PDF Security Audit Dashboard", version="1.0.0")

# Serve static files
static_dir = os.path.join(os.path.dirname(__file__), "static")
app.mount("/static", StaticFiles(directory=static_dir), name="static")



@app.get("/")
async def root():
    response = FileResponse(os.path.join(static_dir, "index.html"))
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


@app.get("/edit/{finding_id}")
async def edit_page(finding_id: int):
    response = FileResponse(os.path.join(static_dir, "edit.html"))
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


# ─── Upload & Parse ──────────────────────────────────────────────────────────

@app.post("/api/upload", response_model=UploadResponse)
async def upload_pdf(file: UploadFile = File(...), db: AsyncSession = Depends(get_db)):
    """Upload a PDF, parse security audit findings, store in DB."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    # Save to temp file for parsing
    content = await file.read()
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(content)
        tmp_path = tmp.name

    try:
        # Parse PDF
        parsed = extract_audit_findings(tmp_path)
        if not parsed:
            raise HTTPException(
                status_code=422,
                detail="No findings found in this PDF. Make sure it's a Security Audit report."
            )

        # Create upload record
        upload = Upload(filename=file.filename)
        db.add(upload)
        await db.flush()  # get upload.id

        # Create findings
        for item in parsed:
            finding = Finding(
                upload_id=upload.id,
                vendor=item["vendor"],
                domain=item["domain"],
                category=item.get("category", ""),
                lcs_recommendation=item["lcs_recommendation"],
                severity=item.get("severity", ""),
                action_required=item.get("action_required", ""),
                total_nodes_impacted=item.get("total_nodes_impacted", ""),
                percentage_progress="",
                percent_complete="",
                delivered_on="",
                completion_date="",
                pending_with="",
                comment="",
            )
            db.add(finding)

        await db.commit()
        await db.refresh(upload)

        return UploadResponse(
            id=upload.id,
            filename=upload.filename,
            uploaded_at=upload.uploaded_at,
            finding_count=len(parsed),
        )
    finally:
        os.unlink(tmp_path)


# ─── Uploads ─────────────────────────────────────────────────────────────────

@app.get("/api/uploads", response_model=List[UploadResponse])
async def list_uploads(db: AsyncSession = Depends(get_db)):
    """List all uploads with finding counts."""
    stmt = (
        select(
            Upload,
            func.count(Finding.id).label("finding_count")
        )
        .outerjoin(Finding)
        .group_by(Upload.id)
        .order_by(Upload.uploaded_at.desc())
    )
    result = await db.execute(stmt)
    rows = result.all()

    return [
        UploadResponse(
            id=upload.id,
            filename=upload.filename,
            uploaded_at=upload.uploaded_at,
            finding_count=count,
        )
        for upload, count in rows
    ]


@app.delete("/api/uploads/{upload_id}")
async def delete_upload(upload_id: int, db: AsyncSession = Depends(get_db)):
    """Delete an upload and all its findings."""
    upload = await db.get(Upload, upload_id)
    if not upload:
        raise HTTPException(status_code=404, detail="Upload not found.")
    await db.delete(upload)
    await db.commit()
    return {"detail": "Deleted."}


# ─── Findings ────────────────────────────────────────────────────────────────

@app.get("/api/findings", response_model=List[FindingResponse])
async def list_findings(
    upload_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """List findings, optionally filtered by upload_id."""
    stmt = select(Finding).order_by(Finding.id)
    if upload_id is not None:
        stmt = stmt.where(Finding.upload_id == upload_id)
    result = await db.execute(stmt)
    return result.scalars().all()


@app.get("/api/findings/{finding_id}", response_model=FindingResponse)
async def get_finding(finding_id: int, db: AsyncSession = Depends(get_db)):
    finding = await db.get(Finding, finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found.")
    return finding


@app.put("/api/findings/{finding_id}", response_model=FindingResponse)
async def update_finding(
    finding_id: int,
    data: FindingUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update a finding (partial update)."""
    finding = await db.get(Finding, finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found.")

    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(finding, key, value)

    await db.commit()
    await db.refresh(finding)
    return finding


@app.delete("/api/findings/{finding_id}")
async def delete_finding(finding_id: int, db: AsyncSession = Depends(get_db)):
    """Delete a single finding."""
    finding = await db.get(Finding, finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found.")
    await db.delete(finding)
    await db.commit()
    return {"detail": "Deleted."}
