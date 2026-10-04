import json
import logging
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.http import HttpResponse
from django.test import Client, RequestFactory, SimpleTestCase, override_settings
from django.urls import path
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.trace.sampling import ALWAYS_OFF
from opentelemetry.trace import StatusCode

from config.logging import JSONLogFormatter
from config.telemetry import (
    OTLPLogHandler,
    TelemetryMiddleware,
    database_wrapper,
    get_telemetry,
)
from tools.run_with_logs import capture_record


def broken_view(request, token):
    raise RuntimeError("private-password player@example.com")


urlpatterns = [path("failure/<str:token>/", broken_view)]


class TelemetryTests(SimpleTestCase):
    def setUp(self):
        self.span_exporter = InMemorySpanExporter()
        self.traces = TracerProvider()
        self.traces.add_span_processor(SimpleSpanProcessor(self.span_exporter))
        self.reader = InMemoryMetricReader()
        self.metrics = MeterProvider(metric_readers=[self.reader])
        meter = self.metrics.get_meter("test")
        self.runtime = SimpleNamespace(
            tracer=self.traces.get_tracer("test"),
            requests=meter.create_counter("http.server.requests"),
            duration=meter.create_histogram("http.server.request.duration"),
        )
        self.log_exporter = InMemoryLogRecordExporter()
        self.logs = LoggerProvider()
        self.logs.add_log_record_processor(SimpleLogRecordProcessor(self.log_exporter))
        self.handler = OTLPLogHandler(self.logs)
        root = logging.getLogger()
        root.addHandler(self.handler)
        logging.getLogger("django").addHandler(self.handler)
        self.addCleanup(root.removeHandler, self.handler)
        self.addCleanup(logging.getLogger("django").removeHandler, self.handler)
        self.addCleanup(self.traces.shutdown)
        self.addCleanup(self.metrics.shutdown)
        self.addCleanup(self.logs.shutdown)
        self.factory = RequestFactory()

    def middleware(self, response=None):
        with patch("config.telemetry.get_telemetry", return_value=self.runtime):
            return TelemetryMiddleware(response or (lambda request: HttpResponse()))

    def test_route_templates_and_correlation_exclude_private_request_data(self):
        request = self.factory.post(
            "/compte/verifier/private-token/?password=private-query",
            {"email": "player@example.com", "password": "private-form"},
            HTTP_COOKIE="private-cookie",
            HTTP_TRACEPARENT="00-" + "a" * 32 + "-" + "b" * 16 + "-01",
            HTTP_BAGGAGE="email=player@example.com",
        )
        response = self.middleware()(request)
        span = self.span_exporter.get_finished_spans()[0]
        self.assertEqual(span.name, "POST /compte/verifier/<str:token>/")
        self.assertIsNone(span.parent)
        self.assertNotEqual(span.context.trace_id, int("a" * 32, 16))
        self.assertEqual(response["X-Trace-ID"], f"{span.context.trace_id:032x}")
        self.assertEqual(span.attributes["http.response.status_code"], 200)
        metrics = self.reader.get_metrics_data().resource_metrics[0].scope_metrics[0].metrics
        self.assertEqual(len(metrics), 2)
        self.assertEqual(metrics[0].data.data_points[0].value, 1)
        self.assertEqual(metrics[1].data.data_points[0].count, 1)
        log = self.log_exporter.get_finished_logs()[0].log_record
        self.assertEqual(log.trace_id, span.context.trace_id)
        self.assertEqual(log.span_id, span.context.span_id)
        self.assertEqual(log.body, "HTTP request completed")
        exported = str((dict(span.attributes), metrics, log.attributes, log.body))
        for private in (
            "private-token",
            "private-query",
            "private-form",
            "private-cookie",
            "player@",
        ):
            self.assertNotIn(private, exported)

    def test_unknown_paths_and_methods_have_bounded_cardinality(self):
        request = self.factory.generic("PRIVATE-METHOD", "/raw-private-path/")
        self.middleware()(request)
        span = self.span_exporter.get_finished_spans()[0]
        self.assertEqual(span.name, "_OTHER [unresolved]")
        self.assertNotIn("raw-private-path", str(span.attributes))

    def test_health_checks_emit_no_signals(self):
        self.middleware()(self.factory.get("/health/"))
        self.middleware()(self.factory.get("/static/game/app.css"))
        self.assertEqual(self.span_exporter.get_finished_spans(), ())
        self.assertIsNone(self.reader.get_metrics_data())
        self.assertEqual(self.log_exporter.get_finished_logs(), ())

    @override_settings(OTEL_ENABLED=False)
    def test_disabled_telemetry_creates_no_exporters(self):
        with patch("config.telemetry.Telemetry") as initialize:
            response = TelemetryMiddleware(lambda request: HttpResponse())(
                self.factory.get("/regles/")
            )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("X-Trace-ID", response)
        initialize.assert_not_called()

    @override_settings(
        ROOT_URLCONF=__name__,
        MIDDLEWARE=["config.telemetry.TelemetryMiddleware"],
        ALLOWED_HOSTS=["testserver"],
    )
    def test_django_500_preserves_full_error_log_but_keeps_trace_attributes_minimal(self):
        with patch("config.telemetry.get_telemetry", return_value=self.runtime):
            response = Client(raise_request_exception=False).get("/failure/private-token/")
        self.assertEqual(response.status_code, 500)
        spans = self.span_exporter.get_finished_spans()
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].status.status_code, StatusCode.ERROR)
        self.assertEqual(spans[0].events, ())
        logs = self.log_exporter.get_finished_logs()
        self.assertEqual(sum(item.log_record.body == "HTTP request completed" for item in logs), 1)
        exported = str([(item.log_record.body, item.log_record.attributes) for item in logs])
        self.assertIn("private-password", exported)
        self.assertIn("private-token", exported)
        self.assertIn("player@example.com", exported)
        self.assertNotIn("private-password", str(spans[0].attributes))
        self.assertNotIn("private-token", str(spans[0].attributes))

    def test_logs_preserve_formatted_messages_and_exception_text(self):
        record = logging.LogRecord(
            "game.views",
            logging.ERROR,
            "views.py",
            1,
            "private %s",
            ("player@example.com",),
            (RuntimeError, RuntimeError("private-password"), None),
        )
        record.password = "private-extra"
        self.handler.emit(record)
        log = self.log_exporter.get_finished_logs()[0].log_record
        self.assertEqual(log.attributes["error.type"], "RuntimeError")
        self.assertIn("private player@example.com", log.body)
        self.assertIn("RuntimeError: private-password", log.body)
        # An arbitrary extra object isn't implicitly a log message.
        self.assertNotIn("private-extra", str(log.attributes))

    def test_debug_and_critical_log_levels_are_preserved(self):
        for level in (logging.DEBUG, logging.CRITICAL):
            self.handler.emit(logging.LogRecord("game.views", level, "", 1, "details", (), None))
        logs = self.log_exporter.get_finished_logs()
        self.assertEqual(logs[0].log_record.severity_text, "DEBUG")
        self.assertEqual(logs[1].log_record.severity_text, "CRITICAL")

    def test_console_json_keeps_multiline_exception_as_one_record(self):
        try:
            raise RuntimeError("Complete exception detail")
        except RuntimeError:
            import sys

            record = logging.LogRecord(
                "game.views",
                logging.ERROR,
                "views.py",
                10,
                "Action %s failed",
                ("draw",),
                sys.exc_info(),
            )
        formatted = JSONLogFormatter().format(record)
        self.assertNotIn("\n", formatted)
        body = json.loads(formatted)["body"]
        self.assertIn("Action draw failed", body)
        self.assertIn("Traceback (most recent call last)", body)
        self.assertIn("RuntimeError: Complete exception detail", body)
        captured = capture_record(formatted, "stderr")
        self.assertEqual(captured["body"], body)
        self.assertEqual(captured["code.namespace"], "game.views")

    def test_console_capture_preserves_email_and_raw_output(self):
        line = "Verify player@example.com: http://localhost/compte/verifier/token/"
        record = capture_record(line, "stdout")
        self.assertEqual(record["body"], line)
        self.assertEqual(record["stream"], "stdout")
        self.assertEqual(record["severity"], "INFO")
        arbitrary_json = '{"result": "complete raw JSON"}'
        self.assertEqual(capture_record(arbitrary_json, "stdout")["body"], arbitrary_json)

    def test_gunicorn_info_on_stderr_is_not_classified_as_error(self):
        record = capture_record("[2026-10-04] [1] [INFO] Booting worker", "stderr")
        self.assertEqual(record["severity"], "INFO")
        self.assertEqual(record["code.namespace"], "gunicorn")

    def test_exporter_logs_do_not_feed_back_into_the_exporter(self):
        for name in ("opentelemetry.exporter", "urllib3.connectionpool", "requests"):
            self.handler.emit(logging.LogRecord(name, logging.ERROR, "", 1, "error", (), None))
        self.assertEqual(self.log_exporter.get_finished_logs(), ())

    def test_database_span_keeps_timing_and_operation_without_sql_or_parameters(self):
        execute = Mock(return_value="result")
        context = {"connection": SimpleNamespace(vendor="postgresql")}
        with self.runtime.tracer.start_as_current_span("request"):
            result = database_wrapper(self.runtime.tracer)(
                execute,
                "SELECT * FROM game_user WHERE email=%s",
                ["player@example.com"],
                False,
                context,
            )
        spans = self.span_exporter.get_finished_spans()
        self.assertEqual(result, "result")
        self.assertEqual(spans[0].name, "DB SELECT")
        self.assertEqual(spans[0].parent.span_id, spans[1].context.span_id)
        self.assertEqual(
            dict(spans[0].attributes),
            {
                "db.system.name": "postgresql",
                "db.operation.name": "SELECT",
            },
        )
        self.assertNotIn("game_user", str(spans[0].attributes))
        execute.assert_called_once()

    def test_database_error_is_rethrown_without_recording_sensitive_text(self):
        execute = Mock(side_effect=RuntimeError("private SQL params"))
        with self.assertRaisesMessage(RuntimeError, "private SQL params"):
            database_wrapper(self.runtime.tracer)(
                execute,
                "SELECT 1",
                [],
                False,
                {"connection": SimpleNamespace(vendor="postgresql")},
            )
        span = self.span_exporter.get_finished_spans()[0]
        self.assertEqual(span.status.status_code, StatusCode.ERROR)
        self.assertEqual(span.events, ())
        self.assertNotIn("private", str(span.attributes))

    def test_unsampled_traces_still_emit_metrics_and_logs(self):
        provider = TracerProvider(sampler=ALWAYS_OFF)
        self.addCleanup(provider.shutdown)
        self.runtime.tracer = provider.get_tracer("test")
        self.middleware()(self.factory.get("/regles/"))
        self.assertEqual(self.span_exporter.get_finished_spans(), ())
        self.assertIsNotNone(self.reader.get_metrics_data())
        self.assertEqual(len(self.log_exporter.get_finished_logs()), 1)

    @override_settings(OTEL_ENABLED=True)
    def test_initialization_is_reused_per_worker_and_recreated_after_fork(self):
        with (
            patch("config.telemetry._runtime", None),
            patch("config.telemetry.Telemetry") as initialize,
        ):
            initialize.return_value.pid = os.getpid()
            first = get_telemetry()
            self.assertIs(get_telemetry(), first)
            initialize.assert_called_once()
            with patch("config.telemetry.os.getpid", return_value=os.getpid() + 1):
                get_telemetry()
            self.assertEqual(initialize.call_count, 2)
