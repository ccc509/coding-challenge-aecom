from pathlib import Path

from app.api.schemas.fixture import FixtureBuildingIn
from app.domain.drafts import BuildingDraft


def load_draft(path: Path) -> BuildingDraft:
    """Read the fixture file through the same model a client request uses."""
    return FixtureBuildingIn.model_validate_json(path.read_text()).to_draft()
