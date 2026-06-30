"""
Shared CRUD router factory.

Both dashboards have identical upload/findings APIs; only the models, the parser
and the "no findings" message differ. `make_crud_router` builds an APIRouter
mounted under /api/<section> so the two dashboards never collide.
"""

import io
import os
import tempfile
from typing import List, Optional, Callable, Type

from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from .database import get_db
from .schemas import FindingResponse, FindingUpdate, UploadResponse, ExportRequest

# Column order + Excel header labels (mirrors the dashboard table).
EXPORT_COLUMNS = [
    ("vendor", "Vendor"),
    ("domain", "Domain"),
    ("category", "Category"),
    ("lcs_recommendation", "LCS Recommendation Provided"),
    ("severity", "Severity"),
    ("action_required", "Action Required"),
    ("total_nodes_impacted", "Total Nodes / Components Impacted"),
    ("percentage_progress", "Percentage / Progress"),
    ("percent_complete", "% Complete"),
    ("delivered_on", "Delivered On"),
    ("completion_date", "Completetion Date"),
    ("pending_with", "Pending with"),
    ("comment", "Comment"),
]


def make_crud_router(
    section: str,
    Upload: Type,
    Finding: Type,
    parser: Callable[[str], list],
    no_findings_detail: str,
) -> APIRouter:
    router = APIRouter(prefix=f"/api/{section}", tags=[section])

    # ─── Upload & Parse ──────────────────────────────────────────────
    @router.post("/upload", response_model=UploadResponse)
    async def upload_pdf(file: UploadFile = File(...), db: AsyncSession = Depends(get_db)):
        if not file.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

        content = await file.read()
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        try:
            parsed = parser(tmp_path)
            if not parsed:
                raise HTTPException(status_code=422, detail=no_findings_detail)

            upload = Upload(filename=file.filename)
            db.add(upload)
            await db.flush()

            for item in parsed:
                db.add(Finding(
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
                ))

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

    # ─── Uploads ─────────────────────────────────────────────────────
    @router.get("/uploads", response_model=List[UploadResponse])
    async def list_uploads(db: AsyncSession = Depends(get_db)):
        stmt = (
            select(Upload, func.count(Finding.id).label("finding_count"))
            .outerjoin(Finding)
            .group_by(Upload.id)
            .order_by(Upload.uploaded_at.desc())
        )
        result = await db.execute(stmt)
        return [
            UploadResponse(
                id=upload.id,
                filename=upload.filename,
                uploaded_at=upload.uploaded_at,
                finding_count=count,
            )
            for upload, count in result.all()
        ]

    @router.delete("/uploads/{upload_id}")
    async def delete_upload(upload_id: int, db: AsyncSession = Depends(get_db)):
        upload = await db.get(Upload, upload_id)
        if not upload:
            raise HTTPException(status_code=404, detail="Upload not found.")
        await db.delete(upload)
        await db.commit()
        return {"detail": "Deleted."}

    # ─── Findings ────────────────────────────────────────────────────
    @router.get("/findings", response_model=List[FindingResponse])
    async def list_findings(upload_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db)):
        stmt = select(Finding).order_by(Finding.id)
        if upload_id is not None:
            stmt = stmt.where(Finding.upload_id == upload_id)
        result = await db.execute(stmt)
        return result.scalars().all()

    @router.get("/findings/{finding_id}", response_model=FindingResponse)
    async def get_finding(finding_id: int, db: AsyncSession = Depends(get_db)):
        finding = await db.get(Finding, finding_id)
        if not finding:
            raise HTTPException(status_code=404, detail="Finding not found.")
        return finding

    @router.put("/findings/{finding_id}", response_model=FindingResponse)
    async def update_finding(finding_id: int, data: FindingUpdate, db: AsyncSession = Depends(get_db)):
        finding = await db.get(Finding, finding_id)
        if not finding:
            raise HTTPException(status_code=404, detail="Finding not found.")
        for key, value in data.model_dump(exclude_unset=True).items():
            setattr(finding, key, value)
        await db.commit()
        await db.refresh(finding)
        return finding

    @router.delete("/findings/{finding_id}")
    async def delete_finding(finding_id: int, db: AsyncSession = Depends(get_db)):
        finding = await db.get(Finding, finding_id)
        if not finding:
            raise HTTPException(status_code=404, detail="Finding not found.")
        await db.delete(finding)
        await db.commit()
        return {"detail": "Deleted."}

    # ─── Excel export ────────────────────────────────────────────────
    @router.post("/export")
    async def export_xlsx(payload: ExportRequest = ExportRequest(), db: AsyncSession = Depends(get_db)):
        """Export findings to .xlsx. If `ids` are given, only those rows are
        exported, in the given order (so the file matches the filtered table)."""
        stmt = select(Finding).order_by(Finding.id)
        if payload.upload_id is not None:
            stmt = stmt.where(Finding.upload_id == payload.upload_id)
        if payload.ids:
            stmt = stmt.where(Finding.id.in_(payload.ids))
        rows = (await db.execute(stmt)).scalars().all()

        if payload.ids:
            order = {fid: i for i, fid in enumerate(payload.ids)}
            rows.sort(key=lambda r: order.get(r.id, len(order)))

        wb = Workbook()
        ws = wb.active
        ws.title = f"{section.capitalize()} Findings"

        header = ["#"] + [label for _, label in EXPORT_COLUMNS]
        ws.append(header)
        head_font = Font(bold=True, color="FFFFFF")
        head_fill = PatternFill("solid", fgColor="7C5BE6")
        for cell in ws[1]:
            cell.font = head_font
            cell.fill = head_fill

        for i, r in enumerate(rows, start=1):
            ws.append([i] + [(getattr(r, key, "") or "") for key, _ in EXPORT_COLUMNS])

        # Reasonable column widths
        widths = [5, 12, 16, 16, 40, 12, 14, 16, 14, 12, 14, 14, 16, 40]
        for idx, w in enumerate(widths, start=1):
            ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = w
        ws.freeze_panes = "A2"

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        filename = f"{section}_findings.xlsx"
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    return router
