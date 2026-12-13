import logging

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.pool import QueuePool

from app.config import Settings
from app.db import session as session_module
from app.db.errors import DatabaseBusy
from app.db.session import session_scope
from app.domain.errors import Conflict


class _DriverError(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


def _integrity(sqlstate: str) -> IntegrityError:
    return IntegrityError("INSERT ...", {}, _DriverError(sqlstate))


def _operational(sqlstate: str) -> OperationalError:
    return OperationalError("SELECT ...", {}, _DriverError(sqlstate))


class TestIntegrityErrors:
    def test_a_unique_violation_is_a_conflict(self):
        with pytest.raises(Conflict, match="already exists"):
            with session_scope():
                raise _integrity("23505")

    @pytest.mark.parametrize("sqlstate", ["23503", "23514", "23502"])
    def test_any_other_violation_is_a_server_error_and_is_logged(self, sqlstate, caplog):
        with caplog.at_level(logging.ERROR, logger=session_module.logger.name):
            with pytest.raises(IntegrityError):
                with session_scope():
                    raise _integrity(sqlstate)
        assert "unexpected integrity error" in caplog.text


class TestBusyDatabase:
    @pytest.mark.parametrize("sqlstate", ["55P03", "57014"])
    def test_lock_and_statement_timeouts_are_busy(self, sqlstate):
        with pytest.raises(DatabaseBusy):
            with session_scope():
                raise _operational(sqlstate)

    def test_other_operational_errors_are_not_hidden(self):
        with pytest.raises(OperationalError):
            with session_scope():
                raise _operational("08006")

    def test_an_exhausted_pool_is_busy(self, monkeypatch):
        small = create_engine(
            "sqlite://", poolclass=QueuePool, pool_size=1, max_overflow=0, pool_timeout=0.05
        )
        monkeypatch.setattr(session_module, "engine", small)
        with small.connect():
            with pytest.raises(DatabaseBusy):
                with session_scope() as session:
                    session.execute(text("SELECT 1"))


class TestSettings:
    @pytest.mark.parametrize("value", ["2s", "500ms", "1min", "30"])
    def test_accepts_postgres_durations(self, value):
        assert Settings(lock_timeout=value, statement_timeout=value).lock_timeout == value

    @pytest.mark.parametrize("value", ["", "2 s", "2s -c search_path=x", "'2s'", "-1", "fast"])
    def test_rejects_anything_else_because_it_goes_into_connection_options(self, value):
        with pytest.raises(ValueError):
            Settings(lock_timeout=value)

    def test_pool_settings_have_floors(self):
        with pytest.raises(ValueError):
            Settings(db_pool_size=0)
        with pytest.raises(ValueError):
            Settings(db_pool_timeout=0)
