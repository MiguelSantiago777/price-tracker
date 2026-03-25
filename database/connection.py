"""
database/connection.py
──────────────────────
Gerencia a engine SQLAlchemy, criação de tabelas e sessões.
Suporta SQLite (dev) e PostgreSQL (prod) via DATABASE_URL.
"""

from contextlib import asynccontextmanager, contextmanager
from typing import AsyncGenerator, Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker
from loguru import logger

from config.settings import settings
from database.models import Base


# ── Engine síncrona (para scheduler e scripts) ────────────────────────────
def _get_sync_url(url: str) -> str:
    """Adapta a URL para uso síncrono."""
    return url.replace("postgresql+asyncpg://", "postgresql://")


sync_engine = create_engine(
    _get_sync_url(settings.database_url),
    echo=settings.environment == "development",
    pool_pre_ping=True,
    connect_args={"check_same_thread": False} if settings.is_sqlite else {},
)

# Otimizações para SQLite
if settings.is_sqlite:
    @event.listens_for(sync_engine, "connect")
    def set_sqlite_pragmas(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA cache_size=-32000")  # 32MB cache
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SyncSession = sessionmaker(bind=sync_engine, expire_on_commit=False)


# ── Engine assíncrona (para API FastAPI) ──────────────────────────────────
def _get_async_url(url: str) -> str:
    """Adapta a URL para uso assíncrono."""
    if url.startswith("sqlite:"):
        return url.replace("sqlite:///", "sqlite+aiosqlite:///")
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://")
    return url


async_engine = create_async_engine(
    _get_async_url(settings.database_url),
    echo=settings.environment == "development",
    pool_pre_ping=True,
)

AsyncSessionFactory = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


# ── Inicialização ─────────────────────────────────────────────────────────
def init_db() -> None:
    """Cria todas as tabelas se não existirem."""
    logger.info("Inicializando banco de dados...")
    Base.metadata.create_all(bind=sync_engine)
    logger.info("Banco de dados pronto.")


# ── Context managers ──────────────────────────────────────────────────────
@contextmanager
def get_session() -> Generator[Session, None, None]:
    """Sessão síncrona com commit automático e rollback em erro."""
    session = SyncSession()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@asynccontextmanager
async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """Sessão assíncrona com commit automático e rollback em erro."""
    async with AsyncSessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# Dependência para FastAPI
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
