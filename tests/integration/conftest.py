import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

ADMIN_URL = "postgresql+psycopg://buildings:buildings@localhost:5432/buildings"
TEST_URL = "postgresql+psycopg://buildings:buildings@localhost:5432/buildings_test"
TEST_DB_NAME = "buildings_test"

os.environ["DATABASE_URL"] = TEST_URL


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
        skip = pytest.mark.skip(reason=f"Postgres unavailable for API tests: {exc}")
        for item in selected:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def client():
    _ensure_test_database()

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clean_database(client):
    from app.db.session import engine

    with engine.begin() as connection:
        connection.execute(text("TRUNCATE buildings RESTART IDENTITY CASCADE"))
    yield
