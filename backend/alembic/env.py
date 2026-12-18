"""Alembic migration environment.

Uses the application's own settings and models, so migrations always target
the same database the app uses.
"""

from logging.config import fileConfig

from alembic import context

import app.models  # noqa: F401  (registers all models on Base.metadata)
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import create_db_engine
from app.db.types import UTCDateTime

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# Tests (or advanced users) may set sqlalchemy.url explicitly; otherwise use
# the configured application database.
database_url = config.get_main_option("sqlalchemy.url") or get_settings().resolved_database_url


def render_item(type_: str, obj: object, autogen_context: object) -> str | bool:
    """Write app-specific column types as plain SQLAlchemy types in migrations.

    Migrations should not import application code that may change later.
    UTCDateTime is stored exactly like a normal DateTime column.
    """
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime()"
    return False


def run_migrations_offline() -> None:
    """Generate SQL without connecting (``alembic upgrade head --sql``)."""
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
        render_item=render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_db_engine(database_url)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # SQLite cannot ALTER most things in place; batch mode rebuilds
            # tables safely when a migration changes them.
            render_as_batch=True,
            render_item=render_item,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
