"""Read-only check of real web stdout/stderr, Gunicorn and full Django exceptions in Loki."""

import os
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from tools.check_observability import eventually, fetch_json


def logs(expression):
    query = urlencode({"query": expression, "limit": "500"})
    return fetch_json(f"http://loki:3100/loki/api/v1/query_range?{query}")["data"]["result"]


def main():
    if not os.getenv("LUMEN_LOG_FILE"):
        raise SystemExit("This check requires the Compose full-console collection.")
    # Rejected by Django before any account/game mutation; generates a real traceback.
    request = Request(
        "http://127.0.0.1:8000/regles/", headers={"Host": "synthetic-full-logs.invalid"}
    )
    try:
        urlopen(request, timeout=5).close()
        raise SystemExit("Expected Django to reject the synthetic Host header.")
    except HTTPError as error:
        if error.code != 400:
            raise

    selector = '{service_name="lumen-web"}'
    errors = eventually(
        "Full Django error and traceback",
        lambda: logs(
            selector + ' | code_namespace="django.security.DisallowedHost"'
            ' |= "synthetic-full-logs.invalid"'
        ),
    )
    bodies = [value[1] for stream in errors for value in stream["values"]]
    if not any("Traceback (most recent call last):" in body for body in bodies):
        raise SystemExit("FAIL full traceback not found in the error log.")
    eventually(
        "Startup/migration stdout",
        lambda: logs(selector + ' | stream="stdout" |= "Operations to perform:"'),
    )
    eventually(
        "Gunicorn startup stderr",
        lambda: logs(
            selector + ' | stream="stderr" | code_namespace="gunicorn" |= "Booting worker"'
        ),
    )
    # Check actual messages, not their potentially sensitive bodies in terminal output.
    print(f"Full exception records found: {len(bodies)}")
    print("Dashboard: http://localhost:3000/d/lumen-logs")


if __name__ == "__main__":
    main()
