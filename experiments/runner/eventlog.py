import json
from datetime import datetime, timezone
from pathlib import Path


def utc_timestamp():
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def log_event(event_log, event_type, run_id, details=None):
    if not isinstance(event_log, list):
        raise TypeError("event_log must be a list")

    if not isinstance(event_type, str) or not event_type:
        raise ValueError("event_type must be a non-empty string")

    if not isinstance(run_id, str) or not run_id:
        raise ValueError("run_id must be a non-empty string")

    if details is None:
        details = {}

    if not isinstance(details, dict):
        raise TypeError("details must be a dictionary")

    event = {
        "event_type": event_type,
        "run_id": run_id,
        "timestamp_utc": utc_timestamp(),
        "details": details.copy(),
    }

    event_log.append(event)
    return event


def append_event_jsonl(event, output_path):
    """Append one complete event as one JSONL line."""

    if not isinstance(event, dict):
        raise TypeError("event must be a dictionary")

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as file:
        file.write(
            json.dumps(event, ensure_ascii=False, separators=(",", ":"))
            + "\n"
        )