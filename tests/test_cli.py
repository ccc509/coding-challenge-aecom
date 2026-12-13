import pytest

from app import cli


@pytest.fixture
def calls(monkeypatch) -> list[str]:
    seen: list[str] = []
    monkeypatch.setattr(cli, "wait_for_database", lambda: seen.append("wait"))
    monkeypatch.setattr(cli, "upgrade_database", lambda: seen.append("upgrade"))
    monkeypatch.setattr(cli, "seed_if_empty", lambda: seen.append("fixture"))
    monkeypatch.setattr(cli, "seed_admin_user", lambda: seen.append("admin"))
    return seen


def test_init_waits_then_migrates_then_seeds(calls):
    assert cli.main(["init"]) == 0
    assert calls == ["wait", "upgrade", "fixture", "admin"]


def test_migrate_does_not_seed(calls):
    cli.main(["migrate"])
    assert calls == ["wait", "upgrade"]


def test_seed_does_not_migrate(calls):
    cli.main(["seed"])
    assert calls == ["fixture", "admin"]


def test_unknown_command_is_rejected(calls):
    with pytest.raises(SystemExit):
        cli.main(["drop"])
    assert calls == []


def test_api_startup_does_not_touch_the_database(monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.engine import Engine

    def fail(*_args, **_kwargs):
        raise AssertionError("startup used the database")

    monkeypatch.setattr(Engine, "connect", fail)
    monkeypatch.setattr(Engine, "begin", fail)

    from app.main import app

    with TestClient(app):
        pass
