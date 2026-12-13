"""Operational commands, run before the API starts and never by the API itself.

    python -m app.cli init      wait for Postgres, migrate, load the fixture, create the admin
    python -m app.cli migrate   wait for Postgres and apply Alembic migrations
    python -m app.cli seed      load the fixture when `buildings` is empty, create the admin

Keeping these out of the web process means a rolling restart or a second replica never
runs a migration, and a failed migration stops the deploy instead of the app at boot.
Every step is safe to repeat.
"""

import argparse
import logging
import sys
from collections.abc import Callable, Sequence

from app.db.migrate import upgrade_database, wait_for_database
from app.seed.run import seed_if_empty
from app.seed.users import seed_admin_user


def migrate() -> None:
    wait_for_database()
    upgrade_database()


def seed() -> None:
    seed_if_empty()
    seed_admin_user()


def init() -> None:
    migrate()
    seed()


COMMANDS: dict[str, Callable[[], None]] = {"init": init, "migrate": migrate, "seed": seed}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=sorted(COMMANDS))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    COMMANDS[args.command]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
