from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.errors import DatabaseBusy
from app.domain.errors import Conflict

settings = get_settings()

engine = create_engine(
    settings.database_url,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,
)


def _timeout_sql(name: str, value: str) -> str:
    if not value or any(character.isspace() for character in value):
        raise RuntimeError(f"invalid {name}")
    allowed = set("0123456789abcdefghijklmnopqrstuvwxyz")
    if any(character not in allowed for character in value):
        raise RuntimeError(f"invalid {name}")
    return f"SET LOCAL {name} = '{value}'"


@contextmanager
def session_scope(isolation: str | None = None) -> Iterator[Session]:
    session = Session(engine)
    try:
        if isolation is not None:
            session.execute(text(f"SET TRANSACTION ISOLATION LEVEL {isolation}"))
        session.execute(text(_timeout_sql("lock_timeout", settings.lock_timeout)))
        session.execute(text(_timeout_sql("statement_timeout", settings.statement_timeout)))
        yield session
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("building data conflicts with an existing row") from exc
    except OperationalError as exc:
        session.rollback()
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate in {"55P03", "57014"}:
            raise DatabaseBusy("database is busy") from exc
        raise
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
