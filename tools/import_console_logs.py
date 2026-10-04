"""Import saved `docker compose logs --timestamps --no-log-prefix` from stdin.

Run once inside the web container as a module. A separate file avoids concurrent
rotation with the live supervisor. No log bodies are printed back to the terminal.
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

from tools.run_with_logs import capture_record


def main():
    directory = Path(os.environ["LUMEN_LOG_FILE"]).parent
    count = 0
    with (directory / "history.jsonl").open("w", encoding="utf-8") as output:
        for line in sys.stdin:
            line = line.lstrip("\ufeff").rstrip("\r\n")
            timestamp, separator, body = line.partition(" ")
            try:
                datetime.fromisoformat(timestamp)
            except ValueError:
                timestamp, body = None, line
            record = capture_record(body if separator else line, "history")
            if timestamp:
                record["timestamp"] = timestamp
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    print(f"Imported {count} historical console lines.")


if __name__ == "__main__":
    main()
