import re
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# A Postgres duration such as `2s`, `500ms`, or `1min`. It goes into the connection
# options, so nothing else (spaces, quotes, other settings) may be smuggled in.
_DURATION = re.compile(r"^[0-9]+(ms|s|min)?$")


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://buildings:buildings@localhost:5432/buildings"
    # Both paths are used as given: absolute, or relative to the working directory the
    # process starts in. The image sets them to absolute paths under /app.
    building_data_path: str = "building_data(1).json"
    alembic_config: str = "alembic.ini"
    lock_timeout: str = "2s"
    statement_timeout: str = "10s"
    # At most `db_pool_size + db_max_overflow` requests use the database at once. Others
    # wait up to `db_pool_timeout` seconds for a connection, then get a 503.
    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    db_pool_timeout: float = Field(default=5.0, gt=0)
    max_body_bytes: int = Field(default=10_000_000, ge=1)
    # Requests handled at once, per process. The next one gets 503 at once instead of
    # queueing. The default equals the database pool (`db_pool_size + db_max_overflow`):
    # past that, a request would wait for a connection anyway. A higher limit only lengthens
    # the queue. In the README's performance section, 100 clients saw a median of 220 ms at 40 and
    # 69 ms at 15, for the same throughput. Raise it together with the pool.
    max_in_flight_requests: int = Field(default=15, ge=1)
    admin_username: str = "admin"
    admin_password: str = ""
    jwt_secret: str = ""
    access_token_ttl_seconds: int = 900

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("lock_timeout", "statement_timeout")
    @classmethod
    def duration(cls, value: str) -> str:
        if not _DURATION.fullmatch(value):
            raise ValueError("must be a number with an optional ms, s, or min suffix")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
