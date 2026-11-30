"""Read-only access to captured feature windows (JSONL, one request-shaped window per line).

Live collector  -> appends completed lines to the file named by NETDOCTOR_LIVE_PATH.
Recordings      -> *.jsonl files in the directory named by NETDOCTOR_RECORDINGS_DIR.

Both locations come from the environment at server startup only. No caller-supplied path
ever reaches the filesystem: recordings are selected by name from a fixed listing.
Nothing here writes to the file system or controls the lab.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import ValidationError

from data.schema import WINDOW_SECONDS

from .contract import FeatureWindow, parse_utc

STALE_AFTER_SECONDS = 20  # since the end of the latest window
MAX_CLOCK_SKEW_SECONDS = 5  # tolerated difference between collector and server clocks
TAIL_BYTES = 512 * 1024


class LiveError(Exception):
    pass


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def configured_live_path() -> Path | None:
    p = os.environ.get("NETDOCTOR_LIVE_PATH")
    return Path(p) if p else None


def configured_recordings_dir() -> Path | None:
    p = os.environ.get("NETDOCTOR_RECORDINGS_DIR")
    return Path(p) if p else None


def parse_lines(text: str) -> list[FeatureWindow]:
    """Validate completed lines. A trailing line without newline is a partial write: ignored."""
    lines = text.split("\n")
    complete = lines[:-1]  # last element is "" for a complete file, or a partial line
    out = []
    for n, line in enumerate(complete, 1):
        if not line.strip():
            continue
        try:
            out.append(FeatureWindow.model_validate(json.loads(line)))
        except (ValueError, ValidationError) as e:
            raise LiveError(f"line {n}: invalid window ({str(e).splitlines()[0]})") from e
    return out


def _check_single_run_increasing(windows: list[FeatureWindow]) -> None:
    runs = {w.run_id for w in windows}
    if len(runs) > 1 or None in runs:
        raise LiveError("windows must come from exactly one run_id")
    times = [parse_utc(w.window_start_utc) for w in windows]
    if any(b <= a for a, b in zip(times, times[1:])):
        raise LiveError("window_start_utc must be strictly increasing")


def _read_tail(path: Path) -> str:
    size = path.stat().st_size
    with path.open("rb") as f:
        if size > TAIL_BYTES:
            f.seek(size - TAIL_BYTES)
            f.readline()  # drop the cut first line
        return f.read().decode("utf-8", errors="strict")


def latest(path: Path | None, now: datetime | None = None) -> dict:
    """Status of the live source: waiting | ok | stale | unavailable, plus the newest window."""
    now = now or now_utc()
    base = {"mode": "live", "status": "unavailable", "window": None,
            "last_window_utc": None, "age_s": None, "reasons": []}
    if path is None:
        return {**base, "reasons": ["live source not configured"]}
    try:
        if not path.exists():
            return {**base, "status": "waiting", "reasons": ["no live file yet"]}
        windows = parse_lines(_read_tail(path))
    except (OSError, UnicodeDecodeError, LiveError) as e:
        return {**base, "reasons": [f"live source error: {e}"]}
    if not windows:
        return {**base, "status": "waiting", "reasons": ["no completed window yet"]}
    last_run = windows[-1].run_id
    run = []
    for w in reversed(windows):  # newest contiguous block of the same run
        if w.run_id != last_run:
            break
        run.append(w)
    run.reverse()
    try:
        _check_single_run_increasing(run)
    except LiveError as e:
        return {**base, "reasons": [f"live source error: {e}"]}
    newest = run[-1]
    end = parse_utc(newest.window_start_utc) + timedelta(seconds=WINDOW_SECONDS)
    age = (now - end).total_seconds()
    if age < -MAX_CLOCK_SKEW_SECONDS:
        # Windows are reported once complete, so one ending in the future means clock skew or a bad timestamp.
        return {**base, "last_window_utc": newest.window_start_utc,
                "reasons": [f"live source error: newest window ends {-age:.0f} s in the future (clock skew?)"]}
    status = "stale" if age > STALE_AFTER_SECONDS else "ok"
    return {**base, "status": status, "window": newest.model_dump(), "run_id": last_run,
            "last_window_utc": newest.window_start_utc, "age_s": round(age, 1),
            "reasons": ["newest window ended more than 20 s ago"] if status == "stale" else []}


def list_recordings(directory: Path | None) -> list[str]:
    if directory is None or not directory.is_dir():
        return []
    return sorted(p.name for p in directory.glob("*.jsonl") if p.is_file())


def load_recording(directory: Path | None, name: str) -> list[dict]:
    """Return a recording's windows. `name` must match a listed file; it is never used as a path."""
    if name not in list_recordings(directory):
        raise KeyError(name)
    windows = parse_lines((directory / name).read_text(encoding="utf-8"))
    _check_single_run_increasing(windows)
    return [w.model_dump() for w in windows]
