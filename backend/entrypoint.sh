#!/bin/sh
set -eu

ENV_LOWER=$(printf '%s' "${ENVIRONMENT:-${APP_ENV:-development}}" | tr '[:upper:]' '[:lower:]')
SEED_LOWER=$(printf '%s' "${SEED_DEMO_DATA:-false}" | tr '[:upper:]' '[:lower:]')
SKIP_MIGRATE=$(printf '%s' "${SKIP_MIGRATIONS:-false}" | tr '[:upper:]' '[:lower:]')

if [ "$SEED_LOWER" = "true" ] && { [ "$ENV_LOWER" = "production" ] || [ "$ENV_LOWER" = "prod" ]; }; then
  echo "ERROR: SEED_DEMO_DATA=true is forbidden when ENVIRONMENT=production." >&2
  exit 1
fi

if [ "$SKIP_MIGRATE" != "true" ]; then
  echo "Running Alembic migrations..."
  python -m alembic upgrade head
fi

# Seed default config_settings rows idempotently without mutating schema on PostgreSQL.
python -c "from app.core.database import engine, ensure_default_config; from sqlalchemy.orm import Session; s=Session(bind=engine); ensure_default_config(s); s.close()"

if [ "$SEED_LOWER" = "true" ]; then
  echo "SEED_DEMO_DATA=true (non-production): running idempotent demo seed..."
  python seed/seed_demo.py
fi

exec "$@"
