"""Veritabanı bağlantısı ve oturum yönetimi.

SQLite WAL (write-ahead log) kipinde açılır: tarama arka planda yazarken API
okumaya devam edebilir.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import AppState, Base
from app.utils.dates import utcnow

_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def _make_engine(url: str) -> Engine:
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_pre_ping=True,
    )

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - sürücü düzeyi
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    return engine


def configure_engine(url: str | None = None, path: Path | None = None) -> Engine:
    """Motoru (yeniden) yapılandırır. Testlerde geçici veritabanı için kullanılır."""
    global _engine, _SessionLocal
    if url is None:
        if path is None:
            from app.config import get_settings

            path = get_settings().sqlite_path
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{path.as_posix()}"
    if _engine is not None:
        _engine.dispose()
    _engine = _make_engine(url)
    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def get_engine() -> Engine:
    if _engine is None:
        configure_engine()
    assert _engine is not None
    return _engine


def get_sessionmaker() -> sessionmaker[Session]:
    if _SessionLocal is None:
        configure_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def init_db() -> None:
    """Tabloları (yoksa) oluşturur."""
    Base.metadata.create_all(get_engine())


@contextmanager
def session_scope() -> Iterator[Session]:
    """`with session_scope() as db:` — hata olursa geri alır, yoksa commit eder."""
    session = get_sessionmaker()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI bağımlılığı."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


def get_state(db: Session, key: str, default: Any = None) -> Any:
    row = db.get(AppState, key)
    return row.value if row is not None else default


def set_state(db: Session, key: str, value: Any) -> None:
    row = db.get(AppState, key)
    if row is None:
        db.add(AppState(key=key, value=value, updated_at=utcnow()))
    else:
        row.value = value
        row.updated_at = utcnow()


def bump_index_version(db: Session) -> int:
    """İndeks her değiştiğinde artan sayaç; başka süreçteki API'nin BM25'i yeniden yüklemesini sağlar."""
    version = int(get_state(db, "index_version", 0) or 0) + 1
    set_state(db, "index_version", version)
    return version


def current_index_version(db: Session) -> int:
    return int(get_state(db, "index_version", 0) or 0)


__all__ = [
    "configure_engine", "get_engine", "get_sessionmaker", "init_db", "session_scope", "get_db",
    "get_state", "set_state", "bump_index_version", "current_index_version", "select",
]
