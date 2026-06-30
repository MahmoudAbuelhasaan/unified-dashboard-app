"""
Database models and async engine setup for the PDF Audit Dashboard.
"""

from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, ForeignKey, create_engine
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker as async_sessionmaker
import os
from dotenv import load_dotenv

load_dotenv()

_dev_mode = os.getenv("DEV_MODE", "false").strip().lower() == "true"

if _dev_mode:
    _host = os.getenv("DEV_DB_HOST", "localhost")
    _port = os.getenv("DEV_DB_PORT", "5432")
    _user = os.getenv("DEV_DB_USER", "postgres")
    _password = os.getenv("DEV_DB_PASSWORD", "")
    _name = os.getenv("DEV_DB_NAME", "postgres")
    DATABASE_URL = f"postgresql+asyncpg://{_user}:{_password}@{_host}:{_port}/{_name}"
else:
    DATABASE_URL = os.getenv("PROD_DB_URL", "postgresql+asyncpg://postgres:hpostG%40f54tN@10.23.90.148:5432/peshdb")

engine = create_async_engine(DATABASE_URL, echo=False)
async_session = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)

Base = declarative_base()

_schema = None if _dev_mode else "coap_raw_manualy_uploaded"
_fk_uploads = "security_uploads.id" if _dev_mode else "coap_raw_manualy_uploaded.security_uploads.id"


class Upload(Base):
    __tablename__ = "security_uploads"
    __table_args__ = {"schema": _schema}

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(500), nullable=False)
    uploaded_at = Column(DateTime, default=datetime.utcnow)

    findings = relationship(
        "Finding", back_populates="upload", cascade="all, delete-orphan"
    )


class Finding(Base):
    __tablename__ = "security_findings"
    __table_args__ = {"schema": _schema}

    id = Column(Integer, primary_key=True, index=True)
    upload_id = Column(Integer, ForeignKey(_fk_uploads, ondelete="CASCADE"), nullable=False)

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



async def get_db():
    """Dependency: yield an async session."""
    async with async_session() as session:
        yield session
