from sqlalchemy import select

from app.auth.passwords import unknown_user_hash, verify_password
from app.db.session import session_scope
from app.db.tables import UserRow


def authenticate(username: str, password: str) -> bool:
    with session_scope() as session:
        stored_hash = session.scalar(
            select(UserRow.password_hash).where(UserRow.username == username)
        )
    if stored_hash is None:
        verify_password(password, unknown_user_hash())
        return False
    return verify_password(password, stored_hash)
