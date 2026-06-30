"""
Routing Audit models — tables `uploads` / `findings`.
"""

from datetime import datetime

from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship

from ..database import Base, SCHEMA, fk_target


class Upload(Base):
    __tablename__ = "uploads"
    __table_args__ = {"schema": SCHEMA}

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(500), nullable=False)
    uploaded_at = Column(DateTime, default=datetime.utcnow)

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

    upload = relationship("Upload", back_populates="findings")
