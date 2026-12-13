"""Settings for every test, applied before any `app` module reads them.

`app.db.session` builds the engine from the settings when it is first imported, and the
settings are cached. A unit test that imports it early would otherwise freeze the real
environment for the integration tests that run later.
"""

import os

os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://buildings:buildings@localhost:5432/buildings_test"
)
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "test-admin-password"
os.environ["JWT_SECRET"] = "test-jwt-secret-at-least-32-bytes-long"
os.environ["ACCESS_TOKEN_TTL_SECONDS"] = "900"
os.environ["LOCK_TIMEOUT"] = "500ms"
