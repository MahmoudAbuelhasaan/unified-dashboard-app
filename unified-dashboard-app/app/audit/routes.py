"""
Routing Audit API — mounted at /api/audit.
"""

from ..crud import make_crud_router
from .models import Upload, Finding, FindingNode
from .parser import extract_audit_findings

router = make_crud_router(
    section="audit",
    Upload=Upload,
    Finding=Finding,
    Node=FindingNode,
    parser=extract_audit_findings,
    no_findings_detail="No findings found in this PDF. Make sure it's a Routing Audit report.",
)
