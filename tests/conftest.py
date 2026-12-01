"""Configuration pytest : base SQLite temporaire, isolée des données réelles."""

from __future__ import annotations

import os
import pathlib
import tempfile

_TMP = pathlib.Path(tempfile.mkdtemp(prefix="carbonledger_tests_"))
os.environ["CARBONLEDGER_DATA_DIR"] = str(_TMP)
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'tests.db').as_posix()}"

import pytest  # noqa: E402

from carbonledger.database.connection import (  # noqa: E402
    get_engine,
    init_db,
    session_scope,
)
from carbonledger.database.models import Base  # noqa: E402
from carbonledger.database.seed_factors import seed_emission_factors  # noqa: E402


@pytest.fixture(autouse=True)
def clean_database():
    init_db()
    Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
    with session_scope() as session:
        seed_emission_factors(session)
    yield
