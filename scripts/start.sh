#!/usr/bin/env bash
set -euo pipefail
printf 'Starting Lumen commit=%s\n' "${RENDER_GIT_COMMIT:-local}"
# Free Render services do not support pre-deploy commands. One beta instance only.
uv run --no-sync python manage.py migrate --noinput
uv run --no-sync python manage.py cleanup_rates
uv run --no-sync python manage.py clearsessions
exec uv run --no-sync gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers 2 --threads 2 --timeout 45 --access-logfile /dev/null --error-logfile -
