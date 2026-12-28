"""
Security Audit API — mounted at /api/security.
"""

from ..crud import make_crud_router
from .models import SecurityUpload, SecurityFinding, SecurityFindingNode
from .parser import extract_audit_findings

router = make_crud_router(
    section="security",
    Upload=SecurityUpload,
    Finding=SecurityFinding,
    Node=SecurityFindingNode,
    parser=extract_audit_findings,
    no_findings_detail="No findings found in this PDF. Make sure it's a Security Audit report.",
)
