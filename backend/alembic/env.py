from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import app.platform.models  # noqa: F401  (registers platform tables)
from app.agents.registry import import_agent_models
from app.core.config import get_settings
from app.db.base import Base
from app.db.url import engine_kwargs, normalise_database_url

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)
# An explicit sqlalchemy.url (tests) wins; otherwise MIGRATION_DATABASE_URL, then DATABASE_URL.
# '%' is doubled because alembic's config is a ConfigParser (URL-encoded passwords contain '%').
_url = config.get_main_option("sqlalchemy.url") or get_settings().alembic_database_url
config.set_main_option("sqlalchemy.url", normalise_database_url(_url).replace("%", "%%"))
import_agent_models()  # registers each agent's tables
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(url=config.get_main_option("sqlalchemy.url"), target_metadata=target_metadata,
                      literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    kw = engine_kwargs(config.get_main_option("sqlalchemy.url"))
    connectable = create_engine(kw["url"], connect_args=kw["connect_args"], poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
