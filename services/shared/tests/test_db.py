"""Database errors never carry the values bound to the statement (plumbing for db.py's engines).

Task 4 binds role passwords and Task 8 binds untrusted text; SQLAlchemy prints bound values in its
error messages unless the engine says hide_parameters.
"""

from __future__ import annotations

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from thalam_shared.db import engine


def test_an_error_does_not_print_the_bound_values(db: Session) -> None:
    with pytest.raises(DBAPIError) as excinfo:
        db.execute(text("SELECT CAST(:v AS text), 1/0"), {"v": "bound-value-xyz"})
    assert "bound-value-xyz" not in str(excinfo.value)
    assert "division by zero" in str(excinfo.value)


def test_every_connection_runs_in_utc(migrated_engine: Engine,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """The engine's own startup option beats PGOPTIONS and the server's and the role's setting, so
    a stored time reads back in one zone. (PGTZ is applied by the server after the options and
    still wins; the loader's history check does not depend on this: it compares UTC instants.)"""
    monkeypatch.setenv("PGOPTIONS", "-c TimeZone=America/New_York")
    engine.cache_clear()
    fresh = engine("owner")
    try:
        with fresh.connect() as connection:
            assert connection.execute(text("SHOW TimeZone")).scalar() == "UTC"
    finally:
        fresh.dispose()
        engine.cache_clear()
