"""
Shared CRUD router factory.

Both dashboards have identical upload/findings APIs; only the models, the parser
and the "no findings" message differ. `make_crud_router` builds an APIRouter
mounted under /api/<section> so the two dashboards never collide.
"""

import io
import json
import logging
import os
import re
import tempfile
from datetime import datetime
from typing import List, Optional, Callable, Type
from urllib.parse import quote

from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse, Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

import asyncio

from .database import get_db, async_session
from .enrichment import analyze_findings, ENRICH_FIELDS
from .nodes import lookup_ips, run_on_node
from .pdf_tables import node_names_from_tables
from .schemas import (
    FindingResponse, FindingUpdate, UploadResponse, ExportRequest,
    NodeResponse, NodeUpdate, NodeRunRequest, NODE_STATUSES,
)

# Column order + Excel header labels (mirrors the dashboard table).
EXPORT_COLUMNS = [
    ("finding_ref", "ID"),
    ("vendor", "Vendor"),
    ("domain", "Domain"),
    ("category", "Category"),
    ("lcs_recommendation", "Subject"),
    ("severity", "Severity"),
    ("task_description", "Description of the Task"),
    ("vendor_recommendation", "Vendor Recommendation"),
    ("verification_cli", "Suggested Verification CLI"),
    ("total_nodes_impacted", "Total Nodes / Components Impacted"),
    ("percentage_progress", "Percentage / Progress"),
    ("percent_complete", "% Complete"),
    ("status", "Status"),
    ("delivered_on", "Delivered On"),
    ("completion_date", "Completetion Date"),
    ("pending_with", "Pending with"),
    ("comment", "Comment"),
    ("uploaded_at", "Upload Date"),
    ("last_modified", "Last Modified"),
    ("owner", "Owner"),
]

log = logging.getLogger("uvicorn.error")


def _overall_status(statuses: List[str]) -> str:
    """All nodes Completed → Completed; any In Progress → In Progress; else Pending."""
    if statuses and all(s == "Completed" for s in statuses):
        return "Completed"
    if any(s == "In Progress" for s in statuses):
        return "In Progress"
    return "Pending"


def _to_number(value: Optional[str]) -> Optional[float]:
    """First number in a free-text cell ("12 nodes" → 12.0), or None."""
    if value is None:
        return None
    m = re.search(r'-?\d+(?:\.\d+)?', str(value).replace(",", ""))
    return float(m.group()) if m else None


def compute_percent_complete(progress: Optional[str], total_nodes: Optional[str]) -> str:
    """
    % Complete derived from "Percentage / Progress" and "Total Nodes".

    A progress value already written as a percentage ("40%") is kept as-is;
    otherwise it is treated as a node count → progress / total nodes.
    """
    raw = (progress or "").strip()
    if not raw:
        return ""

    value = _to_number(raw)
    if value is None:
        return ""

    if "%" not in raw:
        total = _to_number(total_nodes)
        if not total:
            return ""
        value = value / total * 100

    value = max(0.0, min(100.0, value))
    return f"{value:.0f}%"


def make_crud_router(
    section: str,
    Upload: Type,
    Finding: Type,
    Node: Type,
    parser: Optional[Callable[[str], list]],
    no_findings_detail: str = "",
) -> APIRouter:
    """`parser=None` leaves out the PDF upload route; the section adds its own."""
    router = APIRouter(prefix=f"/api/{section}", tags=[section])

    # ─── Node helpers ────────────────────────────────────────────────
    async def _refresh_finding(db: AsyncSession, finding) -> None:
        """Recompute a finding's status, progress, % complete and last
        modified date from its nodes. Completed nodes count as progress."""
        rows = (await db.execute(
            select(Node.status, Node.modified_at).where(Node.finding_id == finding.id)
        )).all()
        if not rows:
            return
        statuses = [r.status for r in rows]
        done = sum(1 for s in statuses if s == "Completed")
        finding.status = _overall_status(statuses)
        finding.percentage_progress = str(done)
        finding.percent_complete = compute_percent_complete(str(done), str(len(rows)))
        dates = [r.modified_at for r in rows if r.modified_at]
        finding.last_modified = max(dates) if dates else None
        # Completion date = when the last node was completed; cleared if reopened.
        if finding.status == "Completed":
            finding.completion_date = (finding.last_modified or datetime.utcnow()).strftime("%d %b %Y")
        else:
            finding.completion_date = ""

    async def _fill_missing_ips(db: AsyncSession, nodes: list) -> None:
        missing = [n for n in nodes if not n.ip]
        if not missing:
            return
        ips = await lookup_ips([n.node_name for n in missing])
        for n in missing:
            if ips.get(n.node_name):
                n.ip = ips[n.node_name]

    async def _seed_nodes(db: AsyncSession, finding_id: int) -> None:
        """Create node rows from the PDF tables for findings uploaded before nodes existed."""
        tables_json = (await db.execute(
            select(Finding.node_tables).where(Finding.id == finding_id)
        )).scalar()
        names = node_names_from_tables(tables_json or "")
        new_nodes = [Node(finding_id=finding_id, node_name=n, ip="", status="Pending") for n in names]
        await _fill_missing_ips(db, new_nodes)
        db.add_all(new_nodes)
        await db.flush()

    # ─── AI details (background) ─────────────────────────────────────
    running: set = set()   # keep task refs alive + one job at a time per section

    async def _enrich(upload_id: Optional[int]) -> None:
        """Send findings with no task description to the AI API, saving each batch."""
        try:
            async with async_session() as db:
                stmt = select(Finding.id, Finding.finding_ref, Finding.vendor, Finding.lcs_recommendation,
                              Finding.finding_text).where(
                    (Finding.task_description.is_(None)) | (Finding.task_description == "")
                ).order_by(Finding.id)
                if upload_id is not None:
                    stmt = stmt.where(Finding.upload_id == upload_id)
                rows = [dict(r._mapping) for r in (await db.execute(stmt)).all()]
                if not rows:
                    return
                log.info("[%s] AI analysis started for %d findings", section, len(rows))

                async def save(results):
                    for fid, fields in results.items():
                        if not fid.isdigit():
                            continue
                        f = await db.get(Finding, int(fid))
                        if f:
                            for k in ENRICH_FIELDS:
                                setattr(f, k, fields.get(k, ""))
                    await db.commit()

                done = await analyze_findings(rows, on_batch=save)
                log.info("[%s] AI analysis finished: %d/%d findings", section, done, len(rows))
        except Exception:
            log.exception("[%s] AI analysis crashed", section)

    queued: list = []      # upload ids requested while a job was running

    async def _enrich_loop(upload_id: Optional[int]) -> None:
        await _enrich(upload_id)
        while queued:
            await _enrich(queued.pop(0))

    def _start_enrich(upload_id: Optional[int]) -> bool:
        if running:
            if upload_id not in queued:
                queued.append(upload_id)
            return False
        task = asyncio.create_task(_enrich_loop(upload_id))
        running.add(task)
        task.add_done_callback(running.discard)
        return True

    @router.post("/enrich")
    async def enrich(upload_id: Optional[int] = Query(None)):
        """Fill AI details for findings that don't have them yet."""
        if not _start_enrich(upload_id):
            return {"started": False, "detail": "AI analysis is running. This request is queued."}
        return {"started": True, "detail": "AI analysis started. Details will appear as they arrive."}

    # ─── Upload & Parse ──────────────────────────────────────────────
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

            upload = Upload(filename=file.filename, file_data=content)
            db.add(upload)
            await db.flush()

            # Nodes per finding (from its PDF tables), with IPs in one batch lookup.
            node_names = [node_names_from_tables(item.get("node_tables", "")) for item in parsed]
            ips = await lookup_ips([n for names in node_names for n in names])

            for item, names in zip(parsed, node_names):
                db.add(Finding(
                    status="Pending",
                    finding_ref=item.get("finding_ref", ""),
                    finding_text=item.get("finding_text", ""),
                    nodes=[Node(node_name=n, ip=ips.get(n, ""), status="Pending") for n in names],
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
                    # Report generation date, read from the PDF by the parser.
                    delivered_on=item.get("delivered_on", ""),
                    completion_date="",
                    pending_with="",
                    comment="",
                    owner="",
                    node_tables=item.get("node_tables", ""),
                ))

            await db.commit()
            await db.refresh(upload)

            # AI details are slow (rate-limited API), so fill them in the background.
            _start_enrich(upload.id)

            return UploadResponse(
                id=upload.id,
                filename=upload.filename,
                uploaded_at=upload.uploaded_at,
                finding_count=len(parsed),
                has_file=True,
            )
        finally:
            os.unlink(tmp_path)

    if parser is not None:
        router.add_api_route("/upload", upload_pdf, methods=["POST"], response_model=UploadResponse)

    # ─── Uploads ─────────────────────────────────────────────────────
    @router.get("/uploads", response_model=List[UploadResponse])
    async def list_uploads(db: AsyncSession = Depends(get_db)):
        stmt = (
            select(
                Upload,
                func.count(Finding.id).label("finding_count"),
                Upload.file_data.isnot(None).label("has_file"),
            )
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
                has_file=has_file,
            )
            for upload, count, has_file in result.all()
        ]

    @router.get("/uploads/{upload_id}/file")
    async def download_upload_file(upload_id: int, db: AsyncSession = Depends(get_db)):
        row = (await db.execute(
            select(Upload.filename, Upload.file_data).where(Upload.id == upload_id)
        )).first()
        if not row:
            raise HTTPException(status_code=404, detail="Upload not found.")
        if row.file_data is None:
            raise HTTPException(status_code=404, detail="Original file was not stored for this upload.")
        is_pdf = row.filename.lower().endswith(".pdf")
        return Response(
            content=row.file_data,
            media_type="application/pdf" if is_pdf else "application/octet-stream",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(row.filename)}"},
        )

    @router.delete("/uploads/{upload_id}")
    async def delete_upload(upload_id: int, db: AsyncSession = Depends(get_db)):
        upload = await db.get(Upload, upload_id)
        if not upload:
            raise HTTPException(status_code=404, detail="Upload not found.")
        await db.delete(upload)
        await db.commit()
        return {"detail": "Deleted."}

    # ─── Findings ────────────────────────────────────────────────────
    async def _with_upload_date(db: AsyncSession, stmt) -> List[FindingResponse]:
        rows = (await db.execute(
            stmt.add_columns(Upload.uploaded_at).join(Upload, Finding.upload_id == Upload.id)
        )).all()
        out = []
        for finding, uploaded_at in rows:
            item = FindingResponse.model_validate(finding)
            item.uploaded_at = uploaded_at
            out.append(item)
        return out

    @router.get("/findings", response_model=List[FindingResponse])
    async def list_findings(upload_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db)):
        stmt = select(Finding).order_by(Finding.id)
        if upload_id is not None:
            stmt = stmt.where(Finding.upload_id == upload_id)
        return await _with_upload_date(db, stmt)

    @router.get("/findings/{finding_id}", response_model=FindingResponse)
    async def get_finding(finding_id: int, db: AsyncSession = Depends(get_db)):
        found = await _with_upload_date(db, select(Finding).where(Finding.id == finding_id))
        if not found:
            raise HTTPException(status_code=404, detail="Finding not found.")
        return found[0]

    # ─── Nodes of a finding ──────────────────────────────────────────
    @router.get("/findings/{finding_id}/nodes", response_model=List[NodeResponse])
    async def list_nodes(finding_id: int, db: AsyncSession = Depends(get_db)):
        finding = await db.get(Finding, finding_id)
        if not finding:
            raise HTTPException(status_code=404, detail="Finding not found.")
        stmt = select(Node).where(Node.finding_id == finding_id).order_by(Node.id)
        nodes = (await db.execute(stmt)).scalars().all()
        if not nodes:
            await _seed_nodes(db, finding_id)
            nodes = (await db.execute(stmt)).scalars().all()
        else:
            await _fill_missing_ips(db, nodes)
        await db.commit()
        return nodes

    @router.put("/nodes/{node_id}", response_model=NodeResponse)
    async def update_node(node_id: int, data: NodeUpdate, db: AsyncSession = Depends(get_db)):
        node = await db.get(Node, node_id)
        if not node:
            raise HTTPException(status_code=404, detail="Node not found.")
        changes = data.model_dump(exclude_unset=True)
        if "status" in changes and changes["status"] not in NODE_STATUSES:
            raise HTTPException(status_code=400, detail=f"Status must be one of {NODE_STATUSES}.")
        for key, value in changes.items():
            setattr(node, key, (value or "").strip())
        node.modified_at = datetime.utcnow()
        await db.flush()

        finding = await db.get(Finding, node.finding_id)
        await _refresh_finding(db, finding)
        await db.commit()
        await db.refresh(node)
        return node

    @router.post("/nodes/{node_id}/run", response_model=NodeResponse)
    async def run_node_command(node_id: int, req: NodeRunRequest, db: AsyncSession = Depends(get_db)):
        node = await db.get(Node, node_id)
        if not node:
            raise HTTPException(status_code=404, detail="Node not found.")
        command = req.command.strip()
        if not command:
            raise HTTPException(status_code=400, detail="Command is required.")
        if not node.ip:
            raise HTTPException(status_code=400, detail="Node has no IP.")

        log.info("node-cmd section=%s node=%s ip=%s cmd=%r", section, node.node_name, node.ip, command)

        ok, output = await run_on_node(node.ip, command)
        node.last_command = command
        node.last_output = output if ok else f"ERROR: {output}"
        node.last_run_at = datetime.utcnow()
        await db.commit()
        await db.refresh(node)
        if not ok:
            raise HTTPException(status_code=502, detail=output)
        return node

    @router.get("/findings/{finding_id}/tables")
    async def get_finding_tables(finding_id: int, db: AsyncSession = Depends(get_db)):
        """The PDF tables found under this finding: [{caption, rows}, ...]."""
        row = (await db.execute(
            select(Finding.lcs_recommendation, Finding.node_tables).where(Finding.id == finding_id)
        )).first()
        if not row:
            raise HTTPException(status_code=404, detail="Finding not found.")
        try:
            tables = json.loads(row.node_tables) if row.node_tables else []
        except ValueError:
            tables = []
        return {"id": finding_id, "lcs_recommendation": row.lcs_recommendation, "tables": tables}

    @router.put("/findings/{finding_id}", response_model=FindingResponse)
    async def update_finding(finding_id: int, data: FindingUpdate, db: AsyncSession = Depends(get_db)):
        finding = await db.get(Finding, finding_id)
        if not finding:
            raise HTTPException(status_code=404, detail="Finding not found.")
        changes = data.model_dump(exclude_unset=True)
        # % Complete is derived, never taken from the client.
        changes.pop("percent_complete", None)

        # Status is set by hand only when the finding has no nodes.
        new_status = changes.pop("status", None)
        if new_status is not None:
            if new_status not in NODE_STATUSES:
                raise HTTPException(status_code=400, detail=f"Status must be one of {NODE_STATUSES}.")
            node_count = (await db.execute(
                select(func.count(Node.id)).where(Node.finding_id == finding_id)
            )).scalar()
            if not node_count and new_status != finding.status:
                finding.status = new_status
                finding.last_modified = datetime.utcnow()
                if new_status == "Completed":
                    changes.setdefault("completion_date", "")
                    if not changes["completion_date"]:
                        changes["completion_date"] = finding.last_modified.strftime("%d %b %Y")
                    finding.percent_complete = "100%"
                else:
                    changes["completion_date"] = ""
                    finding.percent_complete = ""

        for key, value in changes.items():
            setattr(finding, key, value)

        # A node-less finding marked Completed stays at 100%.
        manual_done = new_status is not None and finding.status == "Completed" and finding.percent_complete == "100%"
        if ("percentage_progress" in changes or "total_nodes_impacted" in changes) and not manual_done:
            finding.percent_complete = compute_percent_complete(
                finding.percentage_progress, finding.total_nodes_impacted
            )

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
        rows = await _with_upload_date(db, stmt)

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

        def _cell(value):
            if isinstance(value, datetime):
                return value.strftime("%Y-%m-%d %H:%M")
            return value or ""

        for i, r in enumerate(rows, start=1):
            ws.append([i] + [_cell(getattr(r, key, "")) for key, _ in EXPORT_COLUMNS])

        # Reasonable column widths
        widths = [5, 10, 12, 16, 16, 40, 12, 40, 40, 30, 14, 12, 10, 12, 14, 14, 16, 40, 16, 16]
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
