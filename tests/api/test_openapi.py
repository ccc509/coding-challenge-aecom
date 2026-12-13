"""The API document: every route lists what it can return, and the examples are valid."""

import pytest
from pydantic import TypeAdapter

from app.api import openapi
from app.api.schemas.bodies import CreateBody, ReplaceBody
from app.api.schemas.building import DoorCreate
from app.domain.drafts import floors_from_draft
from app.main import app

SPEC = app.openapi()
PROTECTED = [
    (path, method)
    for path, item in SPEC["paths"].items()
    for method in item
    if path.startswith("/api/buildings")
]


def _statuses(path: str, method: str) -> set[str]:
    return set(SPEC["paths"][path][method]["responses"])


def test_every_building_and_door_route_documents_401_and_503():
    assert PROTECTED
    for path, method in PROTECTED:
        statuses = _statuses(path, method)
        assert {"401", "503"} <= statuses, (method, path)
        if method != "get":
            assert {"413", "422"} <= statuses, (method, path)


@pytest.mark.parametrize(
    ("path", "method"),
    [
        ("/api/buildings/{building_id}", "get"),
        ("/api/buildings/{building_id}", "put"),
        ("/api/buildings/{building_id}", "patch"),
        ("/api/buildings/{building_id}", "delete"),
        ("/api/buildings/{building_id}/doors", "post"),
    ],
)
def test_routes_that_name_a_building_document_404(path, method):
    assert "404" in _statuses(path, method)


@pytest.mark.parametrize(
    ("path", "method"),
    [
        ("/api/buildings/{building_id}", "put"),
        ("/api/buildings/{building_id}", "patch"),
        ("/api/buildings/{building_id}", "delete"),
        ("/api/buildings/{building_id}/doors", "post"),
    ],
)
def test_routes_that_check_a_version_document_409(path, method):
    assert "409" in _statuses(path, method)


def test_creating_a_building_cannot_conflict_so_it_does_not_claim_to():
    assert "409" not in _statuses("/api/buildings", "post")


def test_add_door_documents_both_success_codes():
    assert {"200", "201"} <= _statuses("/api/buildings/{building_id}/doors", "post")


def test_service_unavailable_documents_retry_after():
    response = SPEC["paths"]["/api/buildings/{building_id}"]["patch"]["responses"]["503"]
    assert "Retry-After" in response["headers"]


def test_login_and_health_are_open_and_documented():
    assert {"200", "401"} <= _statuses("/api/token", "post")
    assert {"200", "503"} <= _statuses("/health", "get")
    assert "security" not in SPEC["paths"]["/health"]["get"]


def test_the_token_requirement_is_visible_on_protected_routes():
    for path, method in PROTECTED:
        assert SPEC["paths"][path][method].get("security"), (method, path)


def test_every_route_has_a_summary():
    for path, item in SPEC["paths"].items():
        for method, operation in item.items():
            assert operation.get("summary"), (method, path)


def test_create_and_replace_show_both_body_shapes():
    create = SPEC["paths"]["/api/buildings"]["post"]["requestBody"]["content"]["application/json"]
    replace = SPEC["paths"]["/api/buildings/{building_id}"]["put"]["requestBody"]["content"][
        "application/json"
    ]
    assert set(create["examples"]) == {"fixture", "api"}
    assert set(replace["examples"]) == {"fixture", "api"}


@pytest.mark.parametrize("name", ["fixture", "api"])
def test_building_examples_are_accepted_by_the_request_models(name):
    create = openapi.CREATE_EXAMPLES[name]["value"]
    replace = openapi.REPLACE_EXAMPLES[name]["value"]
    draft = TypeAdapter(CreateBody).validate_python(create).to_draft()
    floors_from_draft(draft)  # the rules, not only the shape
    assert TypeAdapter(ReplaceBody).validate_python(replace).version == 1


def test_door_example_is_accepted():
    DoorCreate.model_validate(openapi.DOOR_EXAMPLE)
