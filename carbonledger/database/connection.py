"""Connexion à la base de données et initialisation.

- SQLite par défaut (prototype local / Streamlit Cloud mono-instance).
- PostgreSQL possible via la variable d'environnement DATABASE_URL.
- Repli automatique vers un répertoire temporaire si le système de fichiers
  est en lecture seule (utile sur certaines plateformes d'hébergement).
"""

from __future__ import annotations

import logging
import tempfile
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from carbonledger.config import DATA_DIR, database_url
from carbonledger.database.models import Base

logger = logging.getLogger(__name__)


def _prepare_sqlite_path(url: str) -> str:
    if not url.startswith("sqlite:///"):
        return url
    raw_path = url.replace("sqlite:///", "", 1)
    path = Path(raw_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        probe = path.parent / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return url
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "carbonledger" / path.name
        fallback.parent.mkdir(parents=True, exist_ok=True)
        logger.warning("Répertoire de données non inscriptible, repli sur %s", fallback)
        return f"sqlite:///{fallback.as_posix()}"


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    url = _prepare_sqlite_path(database_url())
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, future=True, pool_pre_ping=True, connect_args=connect_args)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _record):  # pragma: no cover - dépend du driver
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False, future=True)


@contextmanager
def session_scope() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@lru_cache(maxsize=1)
def init_db() -> bool:
    """Crée les tables et la bibliothèque initiale de facteurs (idempotent)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(get_engine())
    from carbonledger.database.seed_factors import seed_emission_factors

    with session_scope() as session:
        seed_emission_factors(session)
    return True


def healthcheck() -> tuple[bool, str]:
    try:
        init_db()
        with session_scope() as session:
            session.execute(text("SELECT 1"))
        return True, "Base de données opérationnelle"
    except Exception as exc:  # pragma: no cover - dépend de l'environnement
        logger.exception("Échec du contrôle base de données")
        return False, f"Base de données indisponible : {exc}"


def reset_engine_cache() -> None:
    """Utilisé par les tests pour changer de base entre deux scénarios."""
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    init_db.cache_clear()
