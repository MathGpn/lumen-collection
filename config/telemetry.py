"""Opt-in OTLP telemetry. Initialize inside each serving process, never at import time."""

import logging
import os
import threading
import time
import uuid
from contextlib import ExitStack

from django.conf import settings
from django.db import connections
from django.urls import Resolver404, resolve
from opentelemetry import trace
from opentelemetry._logs import LogRecord, SeverityNumber
from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import TraceIdRatioBased
from opentelemetry.trace import SpanKind, StatusCode

from .logging import log_attributes

_runtime = None
_lock = threading.Lock()
_methods = frozenset(
    {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS", "CONNECT", "TRACE"}
)
_request_logger = logging.getLogger("lumen.http")
_operations = frozenset({"SELECT", "INSERT", "UPDATE", "DELETE", "BEGIN", "COMMIT", "ROLLBACK"})


def database_wrapper(tracer):
    def instrument(execute, sql, params, many, context):
        operation = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else "_OTHER"
        if operation not in _operations:
            operation = "_OTHER"
        with tracer.start_as_current_span(
            f"DB {operation}",
            kind=SpanKind.CLIENT,
            attributes={
                "db.system.name": context["connection"].vendor,
                "db.operation.name": operation,
            },
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                return execute(sql, params, many, context)
            except Exception as error:
                span.set_attribute("error.type", type(error).__name__)
                span.set_status(StatusCode.ERROR)
                raise

    return instrument


class OTLPLogHandler(logging.Handler):
    """Forward complete formatted messages and tracebacks with trace correlation."""

    def __init__(self, logger_provider):
        super().__init__(level=logging.NOTSET)
        self.otel_logger = logger_provider.get_logger("lumen.logs")

    def emit(self, record):
        # Exporter diagnostics must not enter their own export queue.
        if record.name.startswith(("opentelemetry", "urllib3", "requests")):
            return
        try:
            attributes = {**log_attributes(record), "stream": "otel"}
            body = self.format(record)
            severity = (
                SeverityNumber.FATAL
                if record.levelno >= logging.CRITICAL
                else SeverityNumber.ERROR
                if record.levelno >= logging.ERROR
                else SeverityNumber.WARN
                if record.levelno >= logging.WARNING
                else SeverityNumber.INFO
                if record.levelno >= logging.INFO
                else SeverityNumber.DEBUG
            )
            self.otel_logger.emit(
                LogRecord(
                    timestamp=int(record.created * 1_000_000_000),
                    observed_timestamp=time.time_ns(),
                    severity_number=severity,
                    severity_text=record.levelname,
                    body=body,
                    attributes=attributes,
                )
            )
        except Exception:
            # Observability must not turn a successful game action into an error.
            self.handleError(record)


class Telemetry:
    def __init__(self):
        self.pid = os.getpid()
        resource = Resource.create(
            {
                "service.name": settings.OTEL_SERVICE_NAME,
                "service.version": os.getenv("RENDER_GIT_COMMIT", "local"),
                "deployment.environment.name": settings.OTEL_ENVIRONMENT,
                # Distinct cumulative metric streams for Gunicorn workers and restarts.
                "service.instance.id": f"{self.pid}-{uuid.uuid4().hex}",
            }
        )
        self.traces = TracerProvider(
            resource=resource, sampler=TraceIdRatioBased(settings.OTEL_TRACES_SAMPLE_RATIO)
        )
        self.traces.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        self.tracer = self.traces.get_tracer("lumen.http")
        self.metrics = MeterProvider(
            resource=resource,
            metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())],
        )
        meter = self.metrics.get_meter("lumen.http")
        self.requests = meter.create_counter("http.server.requests", unit="{request}")
        self.duration = meter.create_histogram(
            "http.server.request.duration",
            unit="s",
            explicit_bucket_boundaries_advisory=(
                0.005,
                0.01,
                0.025,
                0.05,
                0.075,
                0.1,
                0.25,
                0.5,
                0.75,
                1,
                2.5,
                5,
                7.5,
                10,
            ),
        )
        self.handler = None
        if not settings.LUMEN_LOG_FILE:
            # File collection already captures the console, so don't export it twice.
            self.logs = LoggerProvider(resource=resource)
            self.logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
            self.handler = OTLPLogHandler(self.logs)
            # Django doesn't propagate to root; attach once to each independent path.
            logging.getLogger().addHandler(self.handler)
            logging.getLogger("django").addHandler(self.handler)


def get_telemetry():
    global _runtime
    if not settings.OTEL_ENABLED:
        return None
    with _lock:
        if _runtime is None or _runtime.pid != os.getpid():
            if _runtime is not None and _runtime.handler is not None:
                logging.getLogger().removeHandler(_runtime.handler)
                logging.getLogger("django").removeHandler(_runtime.handler)
            _runtime = Telemetry()
    return _runtime


class TelemetryMiddleware:
    """One server span, counter, latency histogram and correlated log per Django request."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.telemetry = get_telemetry()

    def __call__(self, request):
        telemetry = self.telemetry
        static_prefix = "/" + settings.STATIC_URL.lstrip("/")
        if (
            telemetry is None
            or request.path_info == "/health/"
            or request.path_info.startswith(static_prefix)
        ):
            return self.get_response(request)
        # Resolve before Django runs so logs generated by the view share this span.
        # Only route templates are exported: tokens, querystrings, IPs and users stay local.
        try:
            route = "/" + resolve(request.path_info).route
        except Resolver404:
            route = "[unresolved]"
        method = request.method if request.method in _methods else "_OTHER"
        attributes = {"http.request.method": method, "http.route": route}
        started = time.perf_counter()
        # Start a root trace: public clients cannot force sampling or inject baggage.
        with telemetry.tracer.start_as_current_span(
            f"{method} {route}",
            context=Context(),
            kind=SpanKind.SERVER,
            attributes=attributes,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            status = 500
            try:
                with ExitStack() as stack:
                    for connection in connections.all():
                        stack.enter_context(
                            connection.execute_wrapper(database_wrapper(telemetry.tracer))
                        )
                    response = self.get_response(request)
                response["X-Trace-ID"] = f"{span.get_span_context().trace_id:032x}"
                status = response.status_code
                return response
            finally:
                elapsed = time.perf_counter() - started
                attributes["http.response.status_code"] = status
                span.set_attribute("http.response.status_code", status)
                if status >= 500:
                    span.set_status(StatusCode.ERROR)
                telemetry.requests.add(1, attributes)
                telemetry.duration.record(elapsed, attributes)
                context = trace.get_current_span().get_span_context()
                _request_logger.log(
                    logging.ERROR if status >= 500 else logging.INFO,
                    "HTTP request completed",
                    extra={
                        "telemetry_attributes": {
                            **attributes,
                            "http.server.request.duration": elapsed,
                            "trace_id": f"{context.trace_id:032x}",
                        }
                    },
                )
