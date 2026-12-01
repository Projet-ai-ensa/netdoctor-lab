"""Build the training CSV from raw captures, fault manifests and healthy periods.

    sudo .venv/bin/python scripts/build_real_dataset.py --data /var/tmp/netdoctor \
        --output /var/tmp/netdoctor/windows_0.2.csv

Offline only; input files are never modified. Differences from export_dataset.py:
* captures and fault manifests are joined by session_id and UTC time, because the
  collector and the fault runner create different run_id values;
* neighbor_up is recomputed from the vtysh output stored in raw.jsonl, and each probe's RTT from the stored ping text;
* healthy labels come from healthy.csv (periods with a passing baseline before and after).
Only steady windows are written. Windows use the same code and labeling rule as telemetry/.
"""
import argparse
import csv
import json
import sys
from collections import Counter
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from data.schema import ALL_COLUMNS  # noqa: E402
from telemetry.dataset import _label_window  # noqa: E402
from telemetry.probes import parse_ping  # noqa: E402
from telemetry.windows import build_window, parse_timestamp  # noqa: E402

MIN_FAULT_SECONDS = 90
RECOVERY_MARGIN = timedelta(seconds=40)


def neighbor_state(command, router_id):
    """State of one neighbor in FRR's JSON, 'DOWN' if absent, None if unknown."""
    if command.get("status") != "completed" or command.get("returncode") != 0:
        return None
    try:
        table = json.loads(command.get("stdout", "")).get("neighbors")
    except (ValueError, AttributeError):
        return None
    if not isinstance(table, dict):
        return None
    entries = table.get(router_id)
    if not entries:
        return "DOWN"
    state = entries[0].get("nbrState") or entries[0].get("converged")
    return str(state).upper() if state else None


def read_raw(path):
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("kind") == "neighbor":
            states = [neighbor_state(o["command"], o["expected_router_id"])
                      for o in row["observations"]]
            known = all(s is not None for s in states)
            row["neighbor_up"] = int(all(s.startswith("FULL") for s in states)) if known else None
        elif row.get("kind") == "probe":
            fill_rtt_from_output(row)
        rows.append(row)
    return rows


def fill_rtt_from_output(row):
    """Recompute a probe's RTT from the ping text stored in the capture.

    rtt_ms in a probe row was parsed when it was captured. Captures made before the parser read
    BusyBox ping ("round-trip min/avg/max = a/b/c ms", used by the FRR router containers) have it
    empty on every per-link probe, although the ping text is stored. Only a probe that completed
    and received a reply gets an RTT, and an RTT already stored is never replaced by a missing one.
    """
    command = row.get("command")
    if not isinstance(command, dict) or command.get("status") != "completed":
        return
    parsed = parse_ping(f"{command.get('stdout') or ''}\n{command.get('stderr') or ''}")
    sent, received = parsed["packets_sent"], parsed["packets_received"]
    if sent and received and parsed["rtt_mean_ms"] is not None:
        row["rtt_ms"] = parsed["rtt_mean_ms"]


def capture_windows(capture):
    """All complete 30 s windows (10 s stride) of one collector capture."""
    info = json.loads((capture / "manifest.json").read_text(encoding="utf-8"))
    rows = read_raw(capture / "raw.jsonl")
    first = int(parse_timestamp(info["started_at"]).timestamp())
    start = parse_timestamp(info["started_at"]).replace(microsecond=0)
    start += timedelta(seconds=(-first) % 10 or 10)
    stop = parse_timestamp(info["stopped_at"])
    windows = []
    while start + timedelta(seconds=30) <= stop:
        windows.append(build_window(rows, start, info["run_id"]))
        start += timedelta(seconds=10)
    return info["session_id"], windows


def build(data):
    faults = [json.loads(p.read_text(encoding="utf-8"))
              for p in sorted((data / "faults").rglob("manifest.json"))]
    healthy = []
    if (data / "healthy.csv").exists():
        with (data / "healthy.csv").open(newline="") as handle:
            healthy = list(csv.DictReader(handle))

    runs = []                      # label descriptions in the manifest format
    for m in faults:
        reason = None
        if m.get("mode") != "real" or m.get("status") != "accepted":
            reason = f"status {m.get('status')}"
        elif (m.get("observed_duration_seconds") or 0) < MIN_FAULT_SECONDS:
            reason = "fault shorter than 90 s"
        if reason:
            print(f"Skipped fault run {m.get('run_id')}: {reason}")
        else:
            runs.append(m)

    for number, period in enumerate(healthy, 1):
        start, end = parse_timestamp(period["start_utc"]), parse_timestamp(period["end_utc"])
        overlap = False
        for m in faults:
            begin = parse_timestamp(m["started_at"])
            finish = m.get("restored_at") or m.get("fault_restore_utc")
            finish = parse_timestamp(finish) + RECOVERY_MARGIN if finish else None
            # a fault run without a known end blocks every later period of its session
            if m["session_id"] == period["session_id"] and begin < end and (finish is None or finish > start):
                overlap = True
        if overlap:
            print(f"Skipped healthy period {number}: it overlaps a fault run")
            continue
        runs.append({"run_id": f"healthy_{period['session_id']}_{number}",
                     "session_id": period["session_id"], "fault_type": "healthy",
                     "steady_start_utc": period["start_utc"], "steady_end_utc": period["end_utc"]})

    captures = [capture_windows(p.parent) for p in sorted((data / "captures").rglob("manifest.json"))]
    output = {}
    for run in runs:
        found = 0
        for session, windows in captures:
            if session != run["session_id"]:
                continue
            for window in windows:
                row = _label_window(window, run)
                if row["phase"] == "steady":
                    output[(session, row["window_start_utc"])] = row
                    found += 1
        if not found:
            print(f"No telemetry for {run['fault_type']} run {run['run_id']} (session {run['session_id']})")
    return [output[key] for key in sorted(output)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = build(args.data)
    if not rows:
        sys.exit("No labelled windows. Check the messages above.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ALL_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nWrote {len(rows)} steady windows to {args.output}\nWindows per session / state / link:")
    for key, count in sorted(Counter((r["session_id"], r["state"], r["link_id"]) for r in rows).items()):
        print("  ", *key, count)
    print("Windows below 20 probes:", sum((r["e2e_probes"] or 0) < 20 for r in rows))
    print("Empty cells per state:")
    for state in sorted({r["state"] for r in rows}):
        group = [r for r in rows if r["state"] == state]
        empty = Counter(k for r in group for k, v in r.items() if v is None)
        print("  ", state, dict(empty) or "none")


if __name__ == "__main__":
    main()