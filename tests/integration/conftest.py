import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

ADMIN_URL = "postgresql+psycopg://buildings:buildings@localhost:5432/buildings"
TEST_URL = "postgresql+psycopg://buildings:buildings@localhost:5432/buildings_test"
TEST_DB_NAME = "buildings_test"

TEST_ADMIN_USERNAME = "admin"
TEST_ADMIN_PASSWORD = "test-admin-password"
TEST_JWT_SECRET = "test-jwt-secret-at-least-32-bytes-long"

os.environ["DATABASE_URL"] = TEST_URL
os.environ["ADMIN_USERNAME"] = TEST_ADMIN_USERNAME
os.environ["ADMIN_PASSWORD"] = TEST_ADMIN_PASSWORD
os.environ["JWT_SECRET"] = TEST_JWT_SECRET
os.environ["ACCESS_TOKEN_TTL_SECONDS"] = "900"


def _ensure_test_database() -> None:
    engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            exists = connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": TEST_DB_NAME},
            ).scalar()
            if not exists:
                connection.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    finally:
        engine.dispose()


def pytest_collection_modifyitems(config, items) -> None:
    selected = [item for item in items if item.get_closest_marker("integration")]
    if not selected:
        return
    try:
        _ensure_test_database()
        probe = create_engine(TEST_URL)
        with probe.connect() as connection:
            connection.execute(text("SELECT 1"))
        probe.dispose()
    except OperationalError as exc:
        if os.environ.get("CI"):
            raise RuntimeError("Postgres is required for API tests in CI") from exc
        skip = pytest.mark.skip(reason=f"Postgres unavailable for API tests: {exc}")
        for item in selected:
            item.add_marker(skip)


def migrate_test_database() -> None:
    """Bring `buildings_test` to the current schema. The API no longer does this at start."""
    from app.db.migrate import upgrade_database

    upgrade_database()


def set_admin_password(password: str) -> None:
    from uuid import uuid4

    from sqlalchemy import select

    from app.auth.passwords import hash_password
    from app.db.session import session_scope
    from app.db.tables import UserRow

    with session_scope() as session:
        user = session.scalar(select(UserRow).where(UserRow.username == TEST_ADMIN_USERNAME))
        password_hash = hash_password(password)
        if user is None:
            session.add(
                UserRow(
                    id=uuid4(),
                    username=TEST_ADMIN_USERNAME,
                    password_hash=password_hash,
                )
            )
        else:
            user.password_hash = password_hash


@pytest.fixture(scope="session")
def client():
    _ensure_test_database()
    migrate_test_database()

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        set_admin_password(TEST_ADMIN_PASSWORD)
        issued = test_client.post(
            "/api/token",
            json={"username": TEST_ADMIN_USERNAME, "password": TEST_ADMIN_PASSWORD},
        )
        assert issued.status_code == 200, issued.text
        test_client.headers["Authorization"] = f"Bearer {issued.json()['access_token']}"
        yield test_client


@pytest.fixture(autouse=True)
def clean_database(client):
    from app.db.session import engine

    with engine.begin() as connection:
        connection.execute(text("TRUNCATE buildings RESTART IDENTITY CASCADE"))
    yield
