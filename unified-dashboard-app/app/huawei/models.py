"""
Huawei TSS models — tables `huawei_uploads` / `huawei_findings` /
`huawei_finding_nodes`, separate from the Juniper dashboards' tables.
Finding and node columns match the other dashboards so the shared API works.
"""

from datetime import datetime

from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, LargeBinary
from sqlalchemy.orm import relationship, deferred

from ..database import Base, SCHEMA, fk_target


class HuaweiUpload(Base):
    __tablename__ = "huawei_uploads"
    __table_args__ = {"schema": SCHEMA}

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(500), nullable=False)          # risk details Excel
    archive_name = Column(String(500), default="")          # engineering reports archive
    uploaded_at = Column(DateTime, default=datetime.utcnow)
    # Risk details Excel bytes. The archive itself is not stored.
    file_data = deferred(Column(LargeBinary, nullable=True))

    findings = relationship("HuaweiFinding", back_populates="upload", cascade="all, delete-orphan")


class HuaweiFinding(Base):
    __tablename__ = "huawei_findings"
    __table_args__ = {"schema": SCHEMA}

    id = Column(Integer, primary_key=True, index=True)
    upload_id = Column(Integer, ForeignKey(fk_target("huawei_uploads"), ondelete="CASCADE"), nullable=False)

    # From the risk details Excel
    finding_ref = Column(String(30), default="")            # Risk ID
    domain = Column(String(100), default="")
    lcs_recommendation = Column(Text, default="")           # Risk Description

    # From the matching rows of the engineer reports
    vendor = Column(String(100), default="")
    category = Column(String(200), default="")
    severity = Column(String(50), default="")
    task_description = Column(Text, default="")
    vendor_recommendation = Column(Text, default="")
    verification_cli = Column(Text, default="")
    total_nodes_impacted = Column(String(100), default="")
    node_tables = deferred(Column(Text, default=""))        # JSON, matching rows per node

    # Filled in by users
    finding_text = Column(Text, default="")
    proposed_cli = Column(Text, default="")
    action_required = Column(String(100), default="")
    delivered_on = Column(String(100), default="")
    pending_with = Column(String(100), default="")
    comment = Column(Text, default="")
    owner = Column(String(100), default="")

    # Derived from the finding's nodes (see crud._refresh_finding)
    status = Column(String(30), default="Pending")
    percentage_progress = Column(String(100), default="")
    percent_complete = Column(String(100), default="")
    completion_date = Column(String(100), default="")
    last_modified = Column(DateTime, nullable=True)

    upload = relationship("HuaweiUpload", back_populates="findings")
    nodes = relationship("HuaweiFindingNode", back_populates="finding", order_by="HuaweiFindingNode.id",
                         cascade="all, delete-orphan", passive_deletes=True)


class HuaweiFindingNode(Base):
    """One impacted node of a finding, with its own tracking status."""
    __tablename__ = "huawei_finding_nodes"
    __table_args__ = {"schema": SCHEMA}

    id = Column(Integer, primary_key=True, index=True)
    finding_id = Column(Integer, ForeignKey(fk_target("huawei_findings"), ondelete="CASCADE"), nullable=False, index=True)
    node_name = Column(String(200), nullable=False)
    ip = Column(String(100), default="")
    status = Column(String(30), default="Pending")
    modified_at = Column(DateTime, nullable=True)
    last_command = Column(Text, default="")
    last_output = Column(Text, default="")
    last_run_at = Column(DateTime, nullable=True)

    finding = relationship("HuaweiFinding", back_populates="nodes")
