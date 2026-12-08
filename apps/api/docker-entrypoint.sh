#!/bin/sh
# Bring the schema to the code's Alembic head, seed the synthetic demo tenant if asked, then run the command.
set -e

alembic upgrade head

if [ "${SEED_DEMO:-false}" = "true" ]; then
  # Seeds an empty database only; on an existing tenant it prints "already seeded". It never resets.
  python -m app.seed.seed
fi

exec "$@"
