#!/bin/sh
set -eu

alembic upgrade head

if [ "${SEED_DEMO_ON_START:-false}" = "true" ]; then
  python -m app.cli seed-demo
  python -m app.cli ingest-all-synthetic-observations
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
