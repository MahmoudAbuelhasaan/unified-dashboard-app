"""
Shared async database engine + Base for the unified dashboard service.

Both dashboards (audit, security) share one engine/session and one declarative
Base, but keep their own tables — defined in `app/audit/models.py` and
`app/security/models.py`. Tables are NOT auto-created (see schema.sql).
"""

import os
from datetime import datetime

from dotenv import load_dotenv
from sqlalchemy.orm import declarative_base
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker as async_sessionmaker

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

engine = create_async_engine(DATABASE_URL, echo=False, pool_pre_ping=True, pool_recycle=300)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

Base = declarative_base()

# In prod everything lives in the coap_raw_manualy_uploaded schema; in dev the
# default schema is used. Models import these helpers to stay consistent.
SCHEMA = None if _dev_mode else "coap_raw_manualy_uploaded"


def fk_target(table_name: str) -> str:
    """Schema-qualified FK target string for the current mode."""
    return f"{table_name}.id" if _dev_mode else f"coap_raw_manualy_uploaded.{table_name}.id"


async def get_db():
    """Dependency: yield an async session."""
    async with async_session() as session:
        yield session
