#!/bin/sh
set -e
# Apply migrations and refresh reference data (roles/permissions/default settings) on start.
# Set RUN_MIGRATIONS=false when migrations are run as a separate release step.
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  alembic upgrade head
  python -m app.cli sync-reference-data
fi
exec "$@"
