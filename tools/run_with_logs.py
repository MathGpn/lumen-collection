"""Tee a Linux container command's stdout/stderr to bounded JSONL files.

With no LUMEN_LOG_FILE, exec the original command directly. Otherwise supervise the
process group, forward container signals and drain both pipes before returning its exit code.
"""

import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

_gunicorn_level = re.compile(r"\[(DEBUG|INFO|WARNING|ERROR|CRITICAL)\]")


def capture_record(line, stream):
    try:
        record = json.loads(line)
    except ValueError:
        record = None
    # Only structured application records use this envelope; arbitrary JSON output stays raw.
    if not isinstance(record, dict) or not {"timestamp", "body", "severity"} <= record.keys():
        match = _gunicorn_level.search(line)
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "body": line,
            "severity": match[1] if match else "ERROR" if stream == "stderr" else "INFO",
            "code.namespace": "gunicorn" if match else f"console.{stream}",
        }
    return {**record, "stream": stream}


def run(command, log_file):
    if not log_file:
        os.execvp(command[0], command)
    path = Path(log_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    sink = RotatingFileHandler(path, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
    sink.setFormatter(logging.Formatter("%(message)s"))
    child = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )

    def forward(signum, frame):
        try:
            os.killpg(child.pid, signum)
        except ProcessLookupError:
            pass

    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGQUIT):
        signal.signal(signum, forward)

    def drain(pipe, stream, console):
        for raw in iter(pipe.readline, b""):
            # Keep the original Docker console output byte for byte.
            try:
                console.buffer.write(raw)
                console.buffer.flush()
            except (BrokenPipeError, OSError):
                pass
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            serialized = json.dumps(capture_record(line, stream), ensure_ascii=False)
            sink.handle(logging.LogRecord("capture", logging.INFO, "", 0, serialized, (), None))
        pipe.close()

    readers = [
        threading.Thread(target=drain, args=(child.stdout, "stdout", sys.stdout)),
        threading.Thread(target=drain, args=(child.stderr, "stderr", sys.stderr)),
    ]
    for reader in readers:
        reader.start()
    result = child.wait()
    for reader in readers:
        reader.join()
    sink.close()
    return result if result >= 0 else 128 - result


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: run_with_logs.py COMMAND [ARG ...]")
    raise SystemExit(run(sys.argv[1:], os.getenv("LUMEN_LOG_FILE", "")))
