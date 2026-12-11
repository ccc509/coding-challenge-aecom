import logging
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import func, select, text

from app.config import get_settings
from app.db.mappers import insert_building
from app.db.session import session_scope
from app.db.tables import BuildingRow
from app.domain.graph import building_from_draft
from app.seed.loader import load_draft

logger = logging.getLogger(__name__)

SEED_LOCK_KEY = 8_342_759_100_1


def fixture_path() -> Path:
    configured = Path(get_settings().building_data_path)
    if configured.is_absolute():
        return configured
    project_root = Path(__file__).resolve().parents[2]
    return project_root / configured


def seed_if_empty() -> None:
    path = fixture_path()
    draft = load_draft(path)
    building = building_from_draft(
        draft,
        building_id=uuid4(),
        version=1,
        archived_at=None,
        created_at=datetime.now(timezone.utc),
    )
    with session_scope() as session:
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": SEED_LOCK_KEY})
        count = session.scalar(select(func.count()).select_from(BuildingRow))
        if count:
            logger.info("database already has buildings; seed skipped")
            return
        insert_building(session, building)
        logger.info("seeded building %s from %s", building.id, path)
