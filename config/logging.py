"""Full Python log messages with structured metadata for OTLP and console collection."""

import json
import logging
from datetime import UTC, datetime

from opentelemetry import trace


def log_attributes(record):
    attributes = {
        "code.namespace": record.name,
        "code.file.path": record.pathname,
        "code.line.number": record.lineno,
        "severity": record.levelname,
    }
    attributes.update(getattr(record, "telemetry_attributes", {}))
    if record.exc_info and record.exc_info[0]:
        attributes["error.type"] = record.exc_info[0].__name__
    context = trace.get_current_span().get_span_context()
    if context.is_valid:
        attributes["trace_id"] = f"{context.trace_id:032x}"
        attributes["span_id"] = f"{context.span_id:016x}"
    return attributes


class JSONLogFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps(
            {
                **log_attributes(record),
                "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
                # Formatter includes interpolated arguments, traceback and stack_info.
                "body": super().format(record),
            },
            ensure_ascii=False,
        )
