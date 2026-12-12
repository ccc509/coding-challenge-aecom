from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.auth.tokens import create_access_token
from tests.integration.conftest import (
    TEST_ADMIN_PASSWORD,
    TEST_ADMIN_USERNAME,
    TEST_JWT_SECRET,
    set_admin_password,
)

pytestmark = pytest.mark.integration


def test_token_rejects_unknown_user_and_wrong_password_the_same_way(client):
    wrong_password = client.post(
        "/api/token",
        json={"username": TEST_ADMIN_USERNAME, "password": "not-the-password"},
    )
    unknown_user = client.post(
        "/api/token",
        json={"username": "nobody", "password": "not-the-password"},
    )
    assert wrong_password.status_code == 401
    assert unknown_user.status_code == 401
    assert wrong_password.json() == {"detail": "Invalid username or password"}
    assert unknown_user.json() == wrong_password.json()


def test_token_returns_bearer_token(client):
    response = client.post(
        "/api/token",
        json={"username": TEST_ADMIN_USERNAME, "password": TEST_ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    assert body["access_token"]


def test_buildings_and_doors_require_a_token(client):
    missing = {"Authorization": ""}
    buildings = client.get("/api/buildings", headers=missing)
    doors = client.post(
        f"/api/buildings/{uuid4()}/doors",
        json={"id": 1, "room_ids": [1, 2], "version": 1},
        headers=missing,
    )
    assert buildings.status_code == 401
    assert doors.status_code == 401
    assert buildings.json() == {"detail": "Not authenticated"}
    assert doors.json() == buildings.json()
    assert buildings.headers["www-authenticate"] == "Bearer"


def test_invalid_and_expired_tokens_are_rejected(client):
    expired = create_access_token(
        TEST_ADMIN_USERNAME,
        secret=TEST_JWT_SECRET,
        ttl_seconds=60,
        now=datetime(2020, 1, 1, tzinfo=timezone.utc),
    )
    for header in ("Bearer not-a-token", f"Bearer {expired}"):
        response = client.get("/api/buildings", headers={"Authorization": header})
        assert response.status_code == 401
        assert response.json() == {"detail": "Not authenticated"}


def test_health_and_token_stay_open(client):
    health = client.get("/health", headers={"Authorization": ""})
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}


def test_existing_admin_password_is_left_in_place(client):
    from app.seed.users import seed_admin_user

    other = "a-different-password"
    set_admin_password(other)
    try:
        seed_admin_user()
        kept = client.post(
            "/api/token",
            json={"username": TEST_ADMIN_USERNAME, "password": other},
        )
        previous = client.post(
            "/api/token",
            json={"username": TEST_ADMIN_USERNAME, "password": TEST_ADMIN_PASSWORD},
        )
        assert kept.status_code == 200
        assert previous.status_code == 401
    finally:
        set_admin_password(TEST_ADMIN_PASSWORD)


def test_openapi_marks_protected_routes(client):
    schema = client.get("/openapi.json").json()
    assert "bearer" in schema["components"]["securitySchemes"]
    assert schema["paths"]["/api/buildings"]["get"]["security"] == [{"bearer": []}]
    assert schema["paths"]["/api/buildings/{building_id}/doors"]["post"]["security"] == [
        {"bearer": []}
    ]
    assert "security" not in schema["paths"]["/health"]["get"]
    assert "security" not in schema["paths"]["/api/token"]["post"]
