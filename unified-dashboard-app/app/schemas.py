"""
Shared Pydantic schemas. Both dashboards expose identical finding fields.
"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel

NODE_STATUSES = ("Pending", "In Progress", "Completed")


class ExportRequest(BaseModel):
    """Body for POST /api/<section>/export.
    `ids` (optional) = the finding ids currently visible in the table, in
    display order; `upload_id` (optional) scopes the export to one upload."""
    ids: Optional[List[int]] = None
    upload_id: Optional[int] = None


class FindingBase(BaseModel):
    finding_ref: str = ""
    finding_text: str = ""
    vendor: str = ""
    domain: str = ""
    category: str = ""
    lcs_recommendation: str = ""
    severity: str = ""
    action_required: str = ""
    task_description: str = ""
    vendor_recommendation: str = ""
    verification_cli: str = ""
    proposed_cli: str = ""
    total_nodes_impacted: str = ""
    percentage_progress: str = ""
    percent_complete: str = ""
    status: str = "Pending"
    delivered_on: str = ""
    completion_date: str = ""
    pending_with: str = ""
    comment: str = ""
    owner: str = ""


class FindingUpdate(BaseModel):
    """Partial update — all fields optional. `status` is only taken when the
    finding has no nodes; otherwise it is derived from its nodes."""
    status: Optional[str] = None
    finding_ref: Optional[str] = None
    finding_text: Optional[str] = None
    vendor: Optional[str] = None
    domain: Optional[str] = None
    category: Optional[str] = None
    lcs_recommendation: Optional[str] = None
    severity: Optional[str] = None
    action_required: Optional[str] = None
    task_description: Optional[str] = None
    vendor_recommendation: Optional[str] = None
    verification_cli: Optional[str] = None
    proposed_cli: Optional[str] = None
    total_nodes_impacted: Optional[str] = None
    percentage_progress: Optional[str] = None
    percent_complete: Optional[str] = None
    delivered_on: Optional[str] = None
    completion_date: Optional[str] = None
    pending_with: Optional[str] = None
    comment: Optional[str] = None
    owner: Optional[str] = None


class FindingResponse(FindingBase):
    id: int
    upload_id: int
    last_modified: Optional[datetime] = None
    uploaded_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class UploadResponse(BaseModel):
    id: int
    filename: str
    uploaded_at: datetime
    finding_count: int = 0
    has_file: bool = False

    class Config:
        from_attributes = True


# ─── Nodes ───────────────────────────────────────────────────────────
class NodeResponse(BaseModel):
    id: int
    finding_id: int
    node_name: str
    ip: str = ""
    status: str = "Pending"
    modified_at: Optional[datetime] = None
    last_command: str = ""
    last_output: str = ""
    last_run_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class NodeUpdate(BaseModel):
    status: Optional[str] = None
    ip: Optional[str] = None


class NodeRunRequest(BaseModel):
    command: str
