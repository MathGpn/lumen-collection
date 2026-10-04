import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase


@skipUnless(os.name == "posix", "Container process supervision is Linux-only.")
class ConsoleSupervisorTests(SimpleTestCase):
    def command(self, source):
        wrapper = Path(__file__).resolve().parents[2] / "tools" / "run_with_logs.py"
        return [sys.executable, str(wrapper), sys.executable, "-c", source]

    def test_both_streams_and_nonzero_exit_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            log_file = Path(directory) / "web.jsonl"
            result = subprocess.run(
                self.command(
                    "import sys; print('Full stdout détail'); "
                    "print('Full stderr detail', file=sys.stderr); sys.exit(7)"
                ),
                env={**os.environ, "LUMEN_LOG_FILE": str(log_file)},
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(result.returncode, 7)
            self.assertIn("Full stdout détail", result.stdout.decode())
            self.assertIn("Full stderr detail", result.stderr.decode())
            records = [json.loads(line) for line in log_file.read_text().splitlines()]
            self.assertEqual(len(records), 2)
            self.assertEqual({record["stream"] for record in records}, {"stdout", "stderr"})
            self.assertEqual(
                {record["body"] for record in records},
                {"Full stdout détail", "Full stderr detail"},
            )

    def test_sigterm_reaches_child_and_final_log_is_drained(self):
        import select

        with tempfile.TemporaryDirectory() as directory:
            log_file = Path(directory) / "web.jsonl"
            process = subprocess.Popen(
                self.command(
                    "import signal, sys; "
                    "signal.signal(signal.SIGTERM, "
                    "lambda *args: (print('graceful shutdown', flush=True), sys.exit(0))); "
                    "print('ready', flush=True); signal.pause()"
                ),
                env={**os.environ, "LUMEN_LOG_FILE": str(log_file)},
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                readable, _, _ = select.select([process.stdout], [], [], 5)
                self.assertTrue(readable, "Child did not start within 5 seconds")
                self.assertEqual(process.stdout.readline().strip(), b"ready")
                process.send_signal(signal.SIGTERM)
                stdout, stderr = process.communicate(timeout=5)
                self.assertEqual(process.returncode, 0, stderr)
                self.assertIn(b"graceful shutdown", stdout)
                self.assertIn("graceful shutdown", log_file.read_text())
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.communicate(timeout=5)

    def test_without_log_file_original_command_replaces_wrapper_process(self):
        process = subprocess.Popen(
            self.command("import os; print(os.getpid())"),
            env={**os.environ, "LUMEN_LOG_FILE": ""},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout, stderr = process.communicate(timeout=5)
        self.assertEqual(process.returncode, 0, stderr)
        self.assertEqual(int(stdout.strip()), process.pid)
