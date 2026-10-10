#!/usr/bin/env bash
set -euo pipefail
python -m pip install "uv==${UV_VERSION:-0.12.21}"
uv sync --frozen --no-dev
uv run --no-sync python manage.py check_releases
uv run --no-sync python manage.py collectstatic --noinput
uv run --no-sync python manage.py check --deploy --fail-level WARNING
