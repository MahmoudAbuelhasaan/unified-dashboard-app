"""
Huawei TSS API — mounted at /api/huawei.

Same findings/nodes/export API as the other dashboards. Only the upload is
different: a risk details Excel plus the compressed engineering reports.
"""

import asyncio
import shutil
import tempfile
from pathlib import Path

from fastapi import Depends, File, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from ..crud import make_crud_router
from ..database import get_db
from ..schemas import UploadResponse
from .models import HuaweiUpload, HuaweiFinding, HuaweiFindingNode
from .parser import HuaweiInputError, build_findings

EXCEL_TYPES = (".xlsx", ".xlsm")
ARCHIVE_TYPES = (".rar", ".zip", ".7z", ".tar", ".tgz", ".tar.gz")

router = make_crud_router(
    section="huawei",
    Upload=HuaweiUpload,
    Finding=HuaweiFinding,
    Node=HuaweiFindingNode,
    parser=None,   # no PDF upload; see upload_reports below
)


def _save(upload: UploadFile, path: Path) -> None:
    with open(path, "wb") as f:
        shutil.copyfileobj(upload.file, f)


@router.post("/upload", response_model=UploadResponse)
async def upload_reports(
    risk_file: UploadFile = File(...),
    archive: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    risk_name, archive_name = risk_file.filename or "", archive.filename or ""
    if not risk_name.lower().endswith(EXCEL_TYPES):
        raise HTTPException(status_code=400, detail="The risk details file must be .xlsx.")
    if not archive_name.lower().endswith(ARCHIVE_TYPES):
        raise HTTPException(status_code=400, detail="The reports must be a .rar, .zip, .7z or .tar file.")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        risk_path = Path(tmp, "risks.xlsx")
        archive_path = Path(tmp, "reports" + Path(archive_name).suffix.lower())
        work_dir = Path(tmp, "extracted")
        work_dir.mkdir()
        await asyncio.to_thread(_save, risk_file, risk_path)
        await asyncio.to_thread(_save, archive, archive_path)
        try:
            findings = await asyncio.to_thread(build_findings, risk_path, archive_path, work_dir)
        except HuaweiInputError as e:
            raise HTTPException(status_code=422, detail=str(e))
        risk_bytes = await asyncio.to_thread(risk_path.read_bytes)

    upload = HuaweiUpload(filename=risk_name[:500], archive_name=archive_name[:500], file_data=risk_bytes)
    db.add(upload)
    await db.flush()
    for item in findings:
        nodes = item.pop("nodes")
        db.add(HuaweiFinding(
            upload_id=upload.id,
            status="Pending",
            nodes=[HuaweiFindingNode(node_name=n["name"][:200], ip=n["ip"][:100], status="Pending") for n in nodes],
            **item,
        ))
    await db.commit()
    await db.refresh(upload)

    return UploadResponse(
        id=upload.id,
        filename=upload.filename,
        uploaded_at=upload.uploaded_at,
        finding_count=len(findings),
        has_file=True,
    )
