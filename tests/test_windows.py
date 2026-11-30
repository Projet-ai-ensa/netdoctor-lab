from datetime import datetime, timezone

from data.schema import FEATURE_COLUMNS
from telemetry.windows import build_window, completed_window_starts


def ts(second):
    return f"2026-11-30T12:00:{second:02d}Z"


def test_window_uses_known_outcomes_only_and_exact_api_shape():
    rows = []
    for second in range(30):
        for stream in ("e2e", "r1_r2", "r1_r3", "r2_r3"):
            rows.append({"kind": "probe", "stream": stream, "timestamp_utc": ts(second),
                         "outcome_known": True, "success": not (stream == "e2e" and second == 3),
                         "rtt_ms": 1.0 if second != 3 else None})
    rows.append({"kind": "probe", "stream": "e2e", "timestamp_utc": ts(4),
                 "outcome_known": False, "success": False, "rtt_ms": None})
    rows.append({"kind": "neighbor", "link_id": "r1_r2", "timestamp_utc": ts(25), "neighbor_up": 1})
    rows.append({"kind": "throughput", "timestamp_utc": ts(5), "status": "completed", "throughput_mbps": 12.0})
    window = build_window(rows, datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc), "run_test")
    assert set(window) == {"schema_version", "window_start_utc", "run_id", "e2e_probes", "features"}
    assert set(window["features"]) == set(FEATURE_COLUMNS)
    assert window["e2e_probes"] == 30
    assert window["features"]["e2e_loss_pct"] == 3.3333
    assert window["features"]["e2e_rtt_ms"] == 1.0
    assert window["features"]["r1_r2_loss_pct"] == 0.0
    assert window["features"]["r1_r2_neighbor_up"] == 1
    assert window["features"]["r1_r3_neighbor_up"] is None


def test_command_failures_do_not_become_100_percent_loss():
    window = build_window([], datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc), "run_test")
    assert window["e2e_probes"] == 0
    assert window["features"]["e2e_loss_pct"] is None
    assert window["features"]["e2e_rtt_ms"] is None


def test_only_completed_epoch_aligned_windows_are_yielded():
    first = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    now = datetime(2026, 11, 30, 12, 0, 41, tzinfo=timezone.utc)
    starts = list(completed_window_starts(now, first))
    assert [item.second for item in starts] == [0, 10]
