"""
Shared Pydantic schemas. Both dashboards expose identical finding fields.
"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class ExportRequest(BaseModel):
    """Body for POST /api/<section>/export.
    `ids` (optional) = the finding ids currently visible in the table, in
    display order; `upload_id` (optional) scopes the export to one upload."""
    ids: Optional[List[int]] = None
    upload_id: Optional[int] = None


class FindingBase(BaseModel):
    vendor: str = ""
    domain: str = ""
    category: str = ""
    lcs_recommendation: str = ""
    severity: str = ""
    action_required: str = ""
    total_nodes_impacted: str = ""
    percentage_progress: str = ""
    percent_complete: str = ""
    delivered_on: str = ""
    completion_date: str = ""
    pending_with: str = ""
    comment: str = ""


class FindingUpdate(BaseModel):
    """Partial update — all fields optional."""
    vendor: Optional[str] = None
    domain: Optional[str] = None
    category: Optional[str] = None
    lcs_recommendation: Optional[str] = None
    severity: Optional[str] = None
    action_required: Optional[str] = None
    total_nodes_impacted: Optional[str] = None
    percentage_progress: Optional[str] = None
    percent_complete: Optional[str] = None
    delivered_on: Optional[str] = None
    completion_date: Optional[str] = None
    pending_with: Optional[str] = None
    comment: Optional[str] = None


class FindingResponse(FindingBase):
    id: int
    upload_id: int

    class Config:
        from_attributes = True


class UploadResponse(BaseModel):
    id: int
    filename: str
    uploaded_at: datetime
    finding_count: int = 0

    class Config:
        from_attributes = True
