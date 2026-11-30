"""30-second feature windows with a 10-second stride (schema 0.2)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from statistics import mean, median
from typing import Any

from data.schema import FEATURE_COLUMNS, LINKS, SCHEMA_VERSION, STRIDE_SECONDS, WINDOW_SECONDS


def parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def utc_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _known_probe_rows(rows: list[dict[str, Any]], start: datetime, end: datetime, stream: str):
    return [
        row for row in rows
        if row.get("kind") == "probe"
        and row.get("stream") == stream
        and row.get("outcome_known") is True
        and start <= parse_timestamp(row["timestamp_utc"]) < end
    ]


def _probe_features(rows: list[dict[str, Any]]) -> tuple[float | None, float | None, int]:
    if not rows:
        return None, None, 0
    sent = len(rows)
    received = sum(row.get("success") is True for row in rows)
    loss = 100.0 * (sent - received) / sent
    samples = [float(row["rtt_ms"]) for row in rows if row.get("success") is True and row.get("rtt_ms") is not None]
    return round(loss, 4), round(mean(samples), 4) if samples else None, sent


def build_window(rows: list[dict[str, Any]], start: datetime, run_id: str) -> dict[str, Any]:
    """Build one complete inference window; command failures are excluded from packet-loss math."""
    end = start + timedelta(seconds=WINDOW_SECONDS)
    e2e = _known_probe_rows(rows, start, end, "e2e")
    e2e_loss, e2e_rtt, e2e_count = _probe_features(e2e)
    rates = [
        float(row["throughput_mbps"]) for row in rows
        if row.get("kind") == "throughput"
        and row.get("status") == "completed"
        and row.get("throughput_mbps") is not None
        and start <= parse_timestamp(row["timestamp_utc"]) < end
    ]
    features: dict[str, float | int | None] = {
        "e2e_loss_pct": e2e_loss,
        "e2e_rtt_ms": e2e_rtt,
        "throughput_mbps": round(median(rates), 4) if rates else None,
    }
    for link in LINKS:
        link_rows = _known_probe_rows(rows, start, end, link)
        loss, rtt, count = _probe_features(link_rows)
        # The guide requires enough observations before publishing a per-link loss rate.
        features[f"{link}_loss_pct"] = loss if count >= 20 else None
        features[f"{link}_rtt_ms"] = rtt
        neighbor_rows = [
            row for row in rows
            if row.get("kind") == "neighbor" and row.get("link_id") == link
            and start <= parse_timestamp(row["timestamp_utc"]) < end
        ]
        latest = max(neighbor_rows, key=lambda row: row["timestamp_utc"], default=None)
        fresh = latest and (end - parse_timestamp(latest["timestamp_utc"])).total_seconds() <= 10
        features[f"{link}_neighbor_up"] = latest["neighbor_up"] if fresh else None
    # Keep exactly the canonical feature set; never add labels or experiment metadata.
    assert set(features) == set(FEATURE_COLUMNS)
    return {
        "schema_version": SCHEMA_VERSION,
        "window_start_utc": utc_z(start),
        "run_id": run_id,
        "e2e_probes": e2e_count,
        "features": features,
    }


def completed_window_starts(now: datetime, first_start: datetime):
    """Yield epoch-aligned 10 s starts whose full 30 s interval has elapsed."""
    now = now.astimezone(timezone.utc)
    first = first_start.astimezone(timezone.utc)
    epoch = int(first.timestamp())
    aligned = epoch - (epoch % STRIDE_SECONDS)
    cursor = datetime.fromtimestamp(aligned, timezone.utc)
    while cursor + timedelta(seconds=WINDOW_SECONDS) <= now:
        if cursor >= first - timedelta(seconds=STRIDE_SECONDS):
            yield cursor
        cursor += timedelta(seconds=STRIDE_SECONDS)
