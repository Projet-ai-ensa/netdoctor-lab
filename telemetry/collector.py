"""Opt-in real telemetry collector for the NetDoctor Containerlab VM.

Run from the repository root on the Linux lab host. It only observes the lab; it
never injects faults or changes routes/interfaces.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from telemetry.probes import parse_iperf, parse_ping, run_detailed
from telemetry.windows import build_window, completed_window_starts, utc_z

CONTAINERS = {
    "r1": "clab-netdoctor-r1",
    "r2": "clab-netdoctor-r2",
    "r3": "clab-netdoctor-r3",
    "client": "clab-netdoctor-client",
}
LINK_PROBES = {
    "r1_r2": ("r1", "eth1", "10.0.12.2"),
    "r1_r3": ("r1", "eth2", "10.0.13.2"),
    "r2_r3": ("r2", "eth2", "10.0.23.2"),
}
NEIGHBORS = {
    "r1_r2": (("r1", "2.2.2.2"), ("r2", "1.1.1.1")),
    "r1_r3": (("r1", "3.3.3.3"), ("r3", "1.1.1.1")),
    "r2_r3": (("r2", "3.3.3.3"), ("r3", "2.2.2.2")),
}


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n")


def docker_exec(node: str, command: list[str], timeout: float) -> dict:
    return run_detailed(["docker", "exec", CONTAINERS[node], *command], timeout)


def ping_job(stream: str, node: str, interface: str, target: str) -> dict:
    result = docker_exec(node, ["ping", "-n", "-I", interface, "-c", "1", "-W", "1", target], 3)
    parsed = parse_ping(result["stdout"] + "\n" + result["stderr"])
    sent, received = parsed["packets_sent"], parsed["packets_received"]
    known = result["status"] == "completed" and sent is not None and sent > 0 and received is not None
    return {
        "kind": "probe", "stream": stream, "timestamp_utc": result["finished_at_utc"],
        "command": result, "outcome_known": known,
        "success": bool(known and received > 0),
        "rtt_ms": parsed["rtt_mean_ms"] if known and received else None,
        "packet_loss_pct": parsed["packet_loss_pct"] if known else None,
    }


def _frr_table_state(value, router_id: str) -> str | None:
    """State of one neighbor in FRR's `show ip ospf neighbor json` table.

    The table is {"neighbors": {"<neighbor router id>": [{"nbrState": "Full/DR", ...}]}}. A neighbor
    missing from the table, even an empty one, is not adjacent, so it is DOWN, not unknown: otherwise
    the live windows would carry null exactly when a link fails and the API would abstain. Output
    without a "neighbors" table stays unknown (None). This matches scripts/build_real_dataset.py,
    which recomputes neighbor_up offline for training, so the live feed and the dataset agree.
    """
    table = value.get("neighbors") if isinstance(value, dict) else None
    if not isinstance(table, dict):
        return None
    entries = table.get(router_id)
    if not entries:
        return "DOWN"
    entry = entries[0] if isinstance(entries, list) else entries
    state = entry.get("nbrState") or entry.get("state") or entry.get("converged") if isinstance(entry, dict) else None
    return str(state).upper() if state else None


def _find_neighbor_state(value, router_id: str) -> str | None:
    table_state = _frr_table_state(value, router_id)
    if table_state is not None:
        return table_state
    if isinstance(value, dict):
        rid = str(value.get("neighborId") or value.get("neighbor_id") or value.get("routerId") or value.get("router_id") or "")
        state = value.get("state") or value.get("neighborState") or value.get("neighbor_state")
        if rid == router_id and state is not None:
            return str(state).upper()
        for child in value.values():
            found = _find_neighbor_state(child, router_id)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_neighbor_state(child, router_id)
            if found:
                return found
    return None


def neighbor_job(link_id: str) -> dict:
    observations = []
    for node, expected_id in NEIGHBORS[link_id]:
        result = docker_exec(node, ["vtysh", "-c", "show ip ospf neighbor json"], 4)
        state = None
        if result["status"] == "completed" and result["returncode"] == 0:
            try:
                state = _find_neighbor_state(json.loads(result["stdout"]), expected_id)
            except json.JSONDecodeError:
                pass
        observations.append({"node": node, "expected_router_id": expected_id, "state": state, "command": result})
    known = all(item["state"] is not None for item in observations)
    up = int(known and all(item["state"].startswith("FULL") for item in observations))
    return {"kind": "neighbor", "link_id": link_id, "timestamp_utc": stamp(),
            "neighbor_up": up if known else None, "observations": observations}


def throughput_job() -> dict:
    result = docker_exec("client", ["iperf3", "-c", "10.10.3.10", "-t", "3", "-J"], 8)
    parsed = parse_iperf(result["stdout"])
    status = result["status"] if result["status"] != "completed" else (
        "completed" if result["returncode"] == 0 and parsed["throughput_mbps"] is not None else "error"
    )
    return {"kind": "throughput", "timestamp_utc": result["finished_at_utc"],
            "status": status, "throughput_mbps": parsed["throughput_mbps"], "command": result}


def _write_raw(path: Path, record: dict, rows: list[dict]) -> None:
    rows.append(record)
    append_jsonl(path, record)


def collect(args) -> int:
    run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid4().hex[:8]}"
    run_dir = args.output / args.session_id / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    raw_path = run_dir / "raw.jsonl"
    run_recording = args.recordings / f"{run_id}.jsonl"
    rows: list[dict] = []
    stop = False

    def request_stop(_signum, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    start = datetime.now(timezone.utc)
    epoch = int(start.timestamp())
    first_start = datetime.fromtimestamp(((epoch + 9) // 10) * 10, timezone.utc)
    pending: list[Future] = []
    executor = ThreadPoolExecutor(max_workers=12)
    emitted: set[str] = set()
    next_probe = time.monotonic()
    next_neighbor = next_probe
    next_iperf = next_probe
    print(f"run_id={run_id}\nraw={raw_path}\nlive={args.live_path}\nrecording={run_recording}", flush=True)
    try:
        while not stop and (args.duration <= 0 or (datetime.now(timezone.utc) - start).total_seconds() < args.duration):
            now_mono = time.monotonic()
            if now_mono >= next_probe:
                pending.append(executor.submit(ping_job, "e2e", "client", "eth1", "10.10.3.10"))
                for link, (node, iface, target) in LINK_PROBES.items():
                    pending.append(executor.submit(ping_job, link, node, iface, target))
                next_probe += 1.0
            if now_mono >= next_neighbor:
                for link in LINK_PROBES:
                    pending.append(executor.submit(neighbor_job, link))
                next_neighbor += 5.0
            if now_mono >= next_iperf:
                pending.append(executor.submit(throughput_job))
                next_iperf += 10.0
            remaining = []
            for future in pending:
                if future.done():
                    try:
                        _write_raw(raw_path, future.result(), rows)
                    except Exception as error:
                        _write_raw(raw_path, {"kind": "collector_error", "timestamp_utc": stamp(),
                                              "error": f"{type(error).__name__}: {error}"}, rows)
                else:
                    remaining.append(future)
            pending = remaining
            now = datetime.now(timezone.utc)
            for window_start in completed_window_starts(now - timedelta(seconds=8), first_start):
                key = utc_z(window_start)
                if key in emitted:
                    continue
                window = build_window(rows, window_start, run_id)
                append_jsonl(args.live_path, window)
                append_jsonl(run_recording, window)
                emitted.add(key)
            time.sleep(0.05)
    finally:
        executor.shutdown(wait=True, cancel_futures=True)
        for future in pending:
            if future.done():
                try:
                    _write_raw(raw_path, future.result(), rows)
                except Exception as error:
                    _write_raw(raw_path, {"kind": "collector_error", "timestamp_utc": stamp(),
                                          "error": str(error)}, rows)
        append_jsonl(run_dir / "events.jsonl", {
            "event_type": "collector_stopped", "run_id": run_id, "timestamp_utc": stamp(),
            "details": {"windows_emitted": len(emitted), "duration_seconds": (datetime.now(timezone.utc)-start).total_seconds()},
        })
        (run_dir / "manifest.json").write_text(json.dumps({
            "run_id": run_id, "session_id": args.session_id, "mode": "real_telemetry",
            "status": "captured", "started_at": start.isoformat().replace("+00:00", "Z"),
            "stopped_at": stamp(), "windows_emitted": len(emitted),
            "raw_file": "raw.jsonl", "recording_file": str(run_recording),
        }, indent=2) + "\n", encoding="utf-8")
    print(f"Stopped. Complete windows emitted: {len(emitted)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-id", required=True, help="stable ID for this independent lab session")
    parser.add_argument("--duration", type=int, default=0, help="seconds; 0 runs until Ctrl+C")
    parser.add_argument("--output", type=Path, default=Path("runs"))
    parser.add_argument("--recordings", type=Path, default=Path("recordings"))
    parser.add_argument("--live-path", type=Path, required=True)
    args = parser.parse_args()
    if not args.session_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-" for ch in args.session_id):
        parser.error("--session-id may contain only letters, digits, '.', '_' and '-'")
    if args.duration < 0:
        parser.error("--duration must be >= 0")
    if not Path("/var/run/docker.sock").exists():
        parser.error("Docker socket not found; run on the Linux Containerlab host")
    args.recordings.mkdir(parents=True, exist_ok=True)
    args.live_path.parent.mkdir(parents=True, exist_ok=True)
    return collect(args)


if __name__ == "__main__":
    raise SystemExit(main())
