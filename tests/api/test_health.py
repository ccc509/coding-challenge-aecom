from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import OperationalError

from app.api.routes import health as health_route


def test_health_ok_when_select_succeeds(monkeypatch):
    engine = MagicMock()
    monkeypatch.setattr(health_route, "engine", engine)

    assert health_route.health() == {"status": "ok"}
    engine.connect.return_value.__enter__.return_value.execute.assert_called_once()


def test_health_returns_503_when_the_database_does_not_answer(monkeypatch):
    connection = MagicMock()
    connection.__enter__.return_value.execute.side_effect = OperationalError(
        "SELECT 1",
        {},
        Exception("down"),
    )
    engine = MagicMock()
    engine.connect.return_value = connection
    monkeypatch.setattr(health_route, "engine", engine)

    response = health_route.health()

    assert response.status_code == 503
    assert response.body == b'{"status":"unavailable"}'


def test_health_does_not_hide_non_database_errors(monkeypatch):
    engine = MagicMock()
    engine.connect.side_effect = RuntimeError("bug")
    monkeypatch.setattr(health_route, "engine", engine)

    with pytest.raises(RuntimeError, match="bug"):
        health_route.health()
