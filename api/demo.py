"""Deterministic synthetic windows (healthy -> fault -> recovery) for demos and tests.

Mirrors the shared fixture conventions: a dead link has empty (None) RTT, not zero.
Replace with live feature windows once telemetry/ publishes a collector.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from data.schema import LINKS, SCHEMA_VERSION, STRIDE_SECONDS

PHASES = ["healthy"] * 3 + ["fault"] * 4 + ["recovery"] * 3
T0 = datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)


def _healthy():
    f = {"e2e_loss_pct": 0.0, "e2e_rtt_ms": 1.2, "throughput_mbps": 94.0}
    for l in LINKS:
        f.update({f"{l}_loss_pct": 0.0, f"{l}_rtt_ms": 0.5, f"{l}_neighbor_up": 1.0})
    return f


def _fault(kind: str, link: str):
    f = _healthy()
    if kind == "packet_loss":
        f[f"{link}_loss_pct"] = 10.0
        f["e2e_loss_pct"] = 10.0 if link == "r1_r3" else 0.0
        f["throughput_mbps"] = 61.0
    else:
        f[f"{link}_loss_pct"] = 100.0
        f[f"{link}_rtt_ms"] = None
        f[f"{link}_neighbor_up"] = 0.0
        f["e2e_loss_pct"] = 5.0
        f["e2e_rtt_ms"] = 1.6  # detour via R2
    return f


def scenario(kind: str, link: str) -> dict:
    if kind not in ("packet_loss", "link_down"):
        raise ValueError("kind must be 'packet_loss' or 'link_down'")
    if link not in LINKS:
        raise ValueError(f"link must be one of {LINKS}")
    windows = []
    for i, phase in enumerate(PHASES):
        start = (T0 + timedelta(seconds=i * STRIDE_SECONDS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        windows.append({
            "schema_version": SCHEMA_VERSION,
            "window_start_utc": start,
            "run_id": f"demo_{kind}_{link}",
            "e2e_probes": 30.0,
            "features": _fault(kind, link) if phase == "fault" else _healthy(),
            "truth": {"phase": phase, "state": kind if phase == "fault" else "healthy",
                      "link_id": link if phase == "fault" else None},
        })
    return {"kind": kind, "link": link, "windows": windows}
