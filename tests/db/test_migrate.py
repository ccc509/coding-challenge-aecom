import pytest
from sqlalchemy.exc import OperationalError

from app.db import migrate


class _Engine:
    """Fails `failures` times, then answers."""

    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.attempts = 0

    def connect(self):
        self.attempts += 1
        if self.attempts <= self.failures:
            raise OperationalError("SELECT 1", {}, Exception("not ready"))
        return _Connection()


class _Connection:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, _statement):
        return None


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr(migrate.time, "sleep", lambda _seconds: None)


def test_returns_at_once_when_the_database_answers(monkeypatch, no_sleep):
    engine = _Engine(failures=0)
    monkeypatch.setattr(migrate, "engine", engine)
    migrate.wait_for_database()
    assert engine.attempts == 1


def test_retries_until_the_database_comes_up(monkeypatch, no_sleep):
    engine = _Engine(failures=3)
    monkeypatch.setattr(migrate, "engine", engine)
    migrate.wait_for_database()
    assert engine.attempts == 4


def test_gives_up_with_the_last_error(monkeypatch, no_sleep):
    engine = _Engine(failures=100)
    monkeypatch.setattr(migrate, "engine", engine)
    with pytest.raises(OperationalError):
        migrate.wait_for_database(attempts=5)
    assert engine.attempts == 5
