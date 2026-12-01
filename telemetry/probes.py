"""Safe subprocess wrappers and parsers for real network measurements."""
from __future__ import annotations

import json
import re
import subprocess
import time
from datetime import datetime, timezone
from typing import Any

PING_LOSS = re.compile(r"(\d+(?:\.\d+)?)% packet loss")
# iputils: "rtt min/avg/max/mdev = a/b/c/d ms". BusyBox (the FRR router containers): "round-trip min/avg/max = a/b/c ms",
# with no deviation. macOS: "round-trip min/avg/max/stddev = a/b/c/d ms". The deviation is optional.
PING_RTT = re.compile(r"=\s*([\d.]+)/([\d.]+)/([\d.]+)(?:/([\d.]+))?\s*ms")
PING_COUNTS = re.compile(r"(\d+)\s+packets transmitted,\s*(\d+)\s+(?:packets )?received")
DIG_TIME = re.compile(r"Query time:\s*(\d+)\s*msec")


def parse_ping(text: str) -> dict:
    loss = PING_LOSS.search(text)
    rtt = PING_RTT.search(text)
    counts = PING_COUNTS.search(text)
    return {
        "packet_loss_pct": float(loss.group(1)) if loss else None,
        "rtt_mean_ms": float(rtt.group(2)) if rtt else None,
        "rtt_max_ms": float(rtt.group(3)) if rtt else None,
        "rtt_std_ms": float(rtt.group(4)) if rtt and rtt.group(4) else None,
        "packets_sent": int(counts.group(1)) if counts else None,
        "packets_received": int(counts.group(2)) if counts else None,
    }


def parse_iperf(text: str) -> dict:
    try:
        bps = json.loads(text)["end"]["sum_received"]["bits_per_second"]
        value = float(bps) / 1e6
        if value < 0:
            raise ValueError("negative throughput")
    except (ValueError, KeyError, TypeError):
        return {"throughput_mbps": None}
    return {"throughput_mbps": value}


def parse_dig(text: str) -> dict:
    match = DIG_TIME.search(text)
    return {"dns_response_ms": float(match.group(1)) if match else None}


def run_detailed(cmd: list[str], timeout: float = 5.0) -> dict[str, Any]:
    """Return process outcome and both output streams; never disguise failures as packet loss."""
    started = datetime.now(timezone.utc)
    clock = time.monotonic()
    result: dict[str, Any] = {
        "argv": list(cmd),
        "started_at_utc": started.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "returncode": None,
        "stdout": "",
        "stderr": "",
        "status": "completed",
        "error": None,
    }
    try:
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        result.update(returncode=completed.returncode, stdout=completed.stdout, stderr=completed.stderr)
    except subprocess.TimeoutExpired as exc:
        result.update(
            status="timeout",
            stdout=exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
            stderr=exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""),
            error=f"command timed out after {timeout:g}s",
        )
    except OSError as exc:
        result.update(status="error", error=f"{type(exc).__name__}: {exc}")
    result["duration_ms"] = round((time.monotonic() - clock) * 1000, 3)
    result["finished_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return result


def run(cmd: list[str], timeout: int) -> str:
    """Backward-compatible stdout-only helper used by older scripts."""
    return run_detailed(cmd, timeout).get("stdout", "")
