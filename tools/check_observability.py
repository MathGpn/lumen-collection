"""Read-only Compose smoke check: app -> OTLP -> all three backends + Grafana.

Run inside the web container: python tools/check_observability.py
No accounts, emails or game mutations are created.
"""

import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def fetch(url, headers=None):
    with urlopen(Request(url, headers=headers or {}), timeout=5) as response:
        return response.read(), response.headers


def fetch_json(url):
    return json.loads(fetch(url)[0])


def eventually(label, check, timeout=90):
    deadline = time.monotonic() + timeout
    last_error = "no data yet"
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                print(f"OK {label}", flush=True)
                return result
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, KeyError) as error:
            last_error = type(error).__name__
        time.sleep(2)
    raise SystemExit(f"FAIL {label}: {last_error}")


def main():
    if os.getenv("OTEL_ENABLED", "false").lower() != "true":
        raise SystemExit("Enable compose.observability.yaml first (OTEL_ENABLED=true).")
    if float(os.getenv("OTEL_TRACES_SAMPLE_RATIO", "1")) != 1:
        raise SystemExit("This smoke check requires OTEL_TRACES_SAMPLE_RATIO=1.")
    for label, url in (
        ("Collector", "http://otel-collector:13133/"),
        ("Prometheus", "http://prometheus:9090/-/ready"),
        ("Tempo", "http://tempo:3200/ready"),
        ("Loki", "http://loki:3100/ready"),
        ("Grafana", "http://grafana:3000/api/health"),
    ):
        eventually(label, lambda url=url: fetch(url)[0])

    _, headers = fetch("http://127.0.0.1:8000/regles/?token=synthetic-private-query")
    trace_id = headers.get("X-Trace-ID")
    if not trace_id:
        raise SystemExit("FAIL Django did not return X-Trace-ID; rebuild the web image.")
    # Exercise both Gunicorn workers without changing game state.
    for _ in range(16):
        fetch("http://127.0.0.1:8000/regles/")
    try:
        fetch("http://127.0.0.1:8000/synthetic-private-path/?token=synthetic-private-query")
    except HTTPError as error:
        if error.code != 404:
            raise

    query = urlencode({"query": 'http_server_requests_total{service_name="lumen-web"}'})
    metrics = eventually(
        "HTTP metrics in Prometheus",
        lambda: fetch_json(f"http://prometheus:9090/api/v1/query?{query}")["data"]["result"],
    )
    if not any(float(series["value"][1]) > 0 for series in metrics):
        raise SystemExit("FAIL HTTP counters are empty.")
    if any("synthetic-private" in json.dumps(series["metric"]) for series in metrics):
        raise SystemExit("FAIL raw request data found in metric labels.")

    query = urlencode(
        {"query": f'{{service_name="lumen-web"}} | trace_id="{trace_id}"', "limit": "10"}
    )
    logs = eventually(
        "Correlated HTTP log in Loki",
        lambda: fetch_json(f"http://loki:3100/loki/api/v1/query_range?{query}")["data"]["result"],
    )
    trace = eventually(
        "Same request trace in Tempo",
        lambda: fetch_json(f"http://tempo:3200/api/traces/{trace_id}"),
    )
    spans = [
        span
        for batch in trace.get("batches", [])
        for scope in batch.get("scopeSpans", [])
        for span in scope.get("spans", [])
    ]
    if not any(span.get("name") == "DB SELECT" for span in spans):
        raise SystemExit("FAIL SQL child span missing from request trace.")
    print("OK SQL child span in Tempo", flush=True)
    for signal in (logs, trace):
        if "synthetic-private" in json.dumps(signal):
            raise SystemExit("FAIL raw request data found in telemetry.")

    print(f"Trace ID: {trace_id}")
    instances = {series["metric"].get("service_instance_id") for series in metrics}
    print(f"Metric streams: {len(instances)} worker instance(s)")
    print("Grafana dashboard: http://localhost:3000/d/lumen-overview/lumen-observabilite")


if __name__ == "__main__":
    main()
