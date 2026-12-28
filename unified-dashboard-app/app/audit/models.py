"""
Routing Audit models — tables `uploads` / `findings`.
"""

from datetime import datetime

from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, LargeBinary
from sqlalchemy.orm import relationship, deferred

from ..database import Base, SCHEMA, fk_target


class Upload(Base):
    __tablename__ = "uploads"
    __table_args__ = {"schema": SCHEMA}

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(500), nullable=False)
    uploaded_at = Column(DateTime, default=datetime.utcnow)
    # Original PDF bytes; deferred so listing uploads doesn't load them.
    file_data = deferred(Column(LargeBinary, nullable=True))

    findings = relationship("Finding", back_populates="upload", cascade="all, delete-orphan")


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = {"schema": SCHEMA}

    id = Column(Integer, primary_key=True, index=True)
    upload_id = Column(Integer, ForeignKey(fk_target("uploads"), ondelete="CASCADE"), nullable=False)

    # Parsed from PDF
    vendor = Column(String(100), default="")
    domain = Column(String(100), default="")
    category = Column(String(200), default="")
    lcs_recommendation = Column(Text, default="")
    severity = Column(String(50), default="")
    action_required = Column(String(100), default="")

    # Editable (empty on upload)
    total_nodes_impacted = Column(String(100), default="")
    percentage_progress = Column(String(100), default="")
    percent_complete = Column(String(100), default="")
    delivered_on = Column(String(100), default="")
    completion_date = Column(String(100), default="")
    pending_with = Column(String(100), default="")
    comment = Column(Text, default="")
    owner = Column(String(100), default="")

    # Parsed from the PDF: section number (e.g. "4.1.2") and the finding's body text.
    finding_ref = Column(String(30), default="")
    finding_text = Column(Text, default="")

    # Filled by the finding-details API (pending).
    task_description = Column(Text, default="")
    vendor_recommendation = Column(Text, default="")
    verification_cli = Column(Text, default="")
    proposed_cli = Column(Text, default="")

    # Derived from the finding's nodes (see crud._refresh_finding).
    status = Column(String(30), default="Pending")
    last_modified = Column(DateTime, nullable=True)

    # JSON list of the finding's PDF tables; deferred so list views skip it.
    node_tables = deferred(Column(Text, default=""))

    upload = relationship("Upload", back_populates="findings")
    nodes = relationship("FindingNode", back_populates="finding", order_by="FindingNode.id",
                         cascade="all, delete-orphan", passive_deletes=True)


class FindingNode(Base):
    """One impacted node of a finding, with its own tracking status."""
    __tablename__ = "finding_nodes"
    __table_args__ = {"schema": SCHEMA}

    id = Column(Integer, primary_key=True, index=True)
    finding_id = Column(Integer, ForeignKey(fk_target("findings"), ondelete="CASCADE"), nullable=False, index=True)
    node_name = Column(String(200), nullable=False)
    ip = Column(String(100), default="")
    status = Column(String(30), default="Pending")
    modified_at = Column(DateTime, nullable=True)
    last_command = Column(Text, default="")
    last_output = Column(Text, default="")
    last_run_at = Column(DateTime, nullable=True)

    finding = relationship("Finding", back_populates="nodes")
