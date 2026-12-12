import logging
from uuid import uuid4

from sqlalchemy import select, text

from app.auth.passwords import bootstrap_password, hash_password
from app.config import get_settings
from app.db.session import session_scope
from app.db.tables import UserRow
from app.domain.errors import Conflict

logger = logging.getLogger(__name__)

SEED_USER_LOCK_KEY = 8_342_759_100_2


def seed_admin_user() -> None:
    settings = get_settings()
    password, generated = bootstrap_password(settings.admin_password)
    username = settings.admin_username.strip()
    if not username:
        raise RuntimeError("ADMIN_USERNAME must not be blank")
    try:
        created = _insert_admin_if_missing(username, password)
    except Conflict:
        logger.info("admin user %s already present; password unchanged", username)
        return
    if not created:
        logger.info("admin user %s already present; password unchanged", username)
        return
    if generated:
        logger.warning(
            "generated admin password for %s: %s (shown once; stored only as a hash)",
            username,
            password,
        )
        return
    logger.info("created admin user %s from ADMIN_PASSWORD", username)


def _insert_admin_if_missing(username: str, password: str) -> bool:
    with session_scope() as session:
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": SEED_USER_LOCK_KEY})
        existing = session.scalar(select(UserRow.id).where(UserRow.username == username))
        if existing is not None:
            return False
        session.add(
            UserRow(
                id=uuid4(),
                username=username,
                password_hash=hash_password(password),
            )
        )
        return True
