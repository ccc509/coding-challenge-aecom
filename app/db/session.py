import logging
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.errors import DatabaseBusy
from app.domain.errors import Conflict

logger = logging.getLogger(__name__)

settings = get_settings()

UNIQUE_VIOLATION = "23505"
LOCK_NOT_AVAILABLE = "55P03"
QUERY_CANCELED = "57014"

# The timeouts are set once per connection, so a request pays no extra round trip for them.
engine = create_engine(
    settings.database_url,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_timeout=settings.db_pool_timeout,
    pool_pre_ping=True,
    connect_args={
        "options": (
            f"-c lock_timeout={settings.lock_timeout} "
            f"-c statement_timeout={settings.statement_timeout}"
        )
    },
)


def _sqlstate(exc: IntegrityError | OperationalError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


@contextmanager
def session_scope(*, read_only: bool = False) -> Iterator[Session]:
    """One transaction. It commits on a clean exit and rolls back otherwise.

    A read-only scope is a read-only transaction at repeatable read, so every query in it
    sees one snapshot. Anything else runs at read committed.
    """
    session = Session(engine)
    try:
        if read_only:
            session.connection(
                execution_options={
                    "isolation_level": "REPEATABLE READ",
                    "postgresql_readonly": True,
                }
            )
        yield session
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if _sqlstate(exc) == UNIQUE_VIOLATION:
            raise Conflict("a row with that key already exists") from exc
        # The domain checks every rule the database enforces, so any other violation is a
        # bug. Report it as a server error instead of blaming the client.
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        logger.error("unexpected integrity error on constraint %s: %s", constraint, exc.orig)
        raise
    except OperationalError as exc:
        session.rollback()
        if _sqlstate(exc) in {LOCK_NOT_AVAILABLE, QUERY_CANCELED}:
            raise DatabaseBusy("database is busy") from exc
        raise
    except PoolTimeout as exc:
        session.rollback()
        raise DatabaseBusy("database is busy") from exc
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
