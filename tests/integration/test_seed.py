import pytest
from sqlalchemy import func, select

from app.db.session import session_scope
from app.db.tables import BuildingRow, UserRow
from app.seed.run import seed_if_empty
from app.seed.users import seed_admin_user

pytestmark = pytest.mark.integration


def _count(table) -> int:
    with session_scope() as session:
        count = session.scalar(select(func.count()).select_from(table))
        assert count is not None
        return count


def test_fixture_loads_once(client):
    assert _count(BuildingRow) == 0
    seed_if_empty()
    seed_if_empty()
    assert _count(BuildingRow) == 1


def test_fixture_is_not_loaded_over_existing_buildings(client):
    client.post("/api/buildings", json={"name": "Mine", "floors": []})
    before = _count(BuildingRow)
    seed_if_empty()
    assert _count(BuildingRow) == before


def test_fixture_path_comes_from_settings(client, monkeypatch, tmp_path):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "building_data_path", str(tmp_path / "missing.json"))
    with pytest.raises(FileNotFoundError):
        seed_if_empty()


def test_admin_seed_keeps_the_existing_user(client):
    before = _count(UserRow)
    seed_admin_user()
    assert _count(UserRow) == before == 1


@pytest.fixture
def no_admin(client):
    """Start the test from a database with no admin user, and put the admin back after."""
    from sqlalchemy import delete

    from tests.integration.conftest import TEST_ADMIN_PASSWORD, set_admin_password

    with session_scope() as session:
        session.execute(delete(UserRow))
    yield
    with session_scope() as session:
        session.execute(delete(UserRow))
    set_admin_password(TEST_ADMIN_PASSWORD)


def _admin_hash() -> str:
    with session_scope() as session:
        value = session.scalar(select(UserRow.password_hash).where(UserRow.username == "admin"))
    assert value is not None
    return value


def test_admin_without_a_configured_password_gets_a_generated_one(no_admin, caplog, monkeypatch):
    from app.auth.passwords import verify_password
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "admin_password", "")
    with caplog.at_level("WARNING"):
        seed_admin_user()

    (record,) = [r for r in caplog.records if "generated admin password" in r.getMessage()]
    generated = record.getMessage().split(": ", 1)[1].split(" ", 1)[0]
    assert verify_password(generated, _admin_hash())
    assert generated not in _admin_hash()


def test_admin_with_a_configured_password_uses_it_and_logs_no_password(
    no_admin, caplog, monkeypatch
):
    from app.auth.passwords import verify_password
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "admin_password", "chosen-by-the-operator")
    with caplog.at_level("INFO"):
        seed_admin_user()

    assert verify_password("chosen-by-the-operator", _admin_hash())
    assert "chosen-by-the-operator" not in caplog.text
    assert "generated admin password" not in caplog.text


def test_a_second_run_keeps_the_first_password(no_admin, monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "admin_password", "first-password")
    seed_admin_user()
    first = _admin_hash()
    monkeypatch.setattr(settings, "admin_password", "second-password")
    seed_admin_user()
    assert _admin_hash() == first


def test_a_blank_admin_username_is_refused(no_admin, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "admin_username", "   ")
    with pytest.raises(RuntimeError, match="ADMIN_USERNAME"):
        seed_admin_user()
