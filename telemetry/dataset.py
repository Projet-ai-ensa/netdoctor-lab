"""Offline telemetry/event join. Only accepted real manifests can produce labels."""
from __future__ import annotations
import csv
import json
from datetime import timedelta
from pathlib import Path
from typing import Any
from data.schema import ALL_COLUMNS, SCHEMA_VERSION
from experiments.runner.dataset import is_eligible_for_dataset
from telemetry.windows import parse_timestamp

def _read_manifest(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not is_eligible_for_dataset(value):
        raise ValueError(f"{path}: only mode=real, status=accepted manifests are eligible")
    if not value.get("run_id") or not value.get("session_id"):
        raise ValueError(f"{path}: run_id and session_id are required")
    return value

def _label_window(window: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    start = parse_timestamp(window["window_start_utc"])
    end = start + timedelta(seconds=30)
    fault = manifest["fault_type"]
    steady_start = steady_end = None
    state = link_id = None
    if fault == "healthy":
        if manifest.get("steady_start_utc") and manifest.get("steady_end_utc"):
            steady_start = parse_timestamp(manifest["steady_start_utc"])
            steady_end = parse_timestamp(manifest["steady_end_utc"])
            state, link_id = "healthy", "none"
    else:
        if not manifest.get("recovery_verified") or not manifest.get("injection_ok"):
            raise ValueError("accepted fault manifest must have verified injection and recovery")
        effect = manifest.get("fault_start_utc") or manifest.get("effect_verified_utc")
        restore = manifest.get("fault_restore_utc") or manifest.get("restore_started_utc")
        if not effect or not restore:
            raise ValueError("fault manifest is missing observed effect/restore interval")
        steady_start = parse_timestamp(effect) + timedelta(seconds=10)
        steady_end = parse_timestamp(restore) - timedelta(seconds=10)
        state, link_id = fault, manifest["target_link_id"]
    phase = "steady" if steady_start and steady_end and start >= steady_start and end <= steady_end else "transition"
    row = {column: None for column in ALL_COLUMNS}
    row.update({"schema_version": SCHEMA_VERSION, "run_id": manifest["run_id"],
                "session_id": manifest["session_id"], "window_start_utc": window["window_start_utc"],
                "phase": phase, **window["features"], "e2e_probes": window.get("e2e_probes"),
                "state": state if phase == "steady" else None,
                "link_id": link_id if phase == "steady" else None})
    return row

def export_dataset(recordings_dir: Path, manifests_dir: Path, output_csv: Path) -> int:
    """Join real feature windows to verified manifests and write ALL_COLUMNS CSV."""
    manifests: dict[str, dict[str, Any]] = {}
    for path in sorted(manifests_dir.rglob("manifest.json")):
        manifest = _read_manifest(path)
        if manifest["run_id"] in manifests:
            raise ValueError(f"duplicate manifest run_id: {manifest['run_id']}")
        manifests[manifest["run_id"]] = manifest
    output_rows = []
    for path in sorted(recordings_dir.glob("*.jsonl")):
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            window = json.loads(line)
            run_id = window.get("run_id")
            if run_id not in manifests:
                raise ValueError(f"{path}:{line_no}: no verified manifest for run_id {run_id!r}")
            output_rows.append(_label_window(window, manifests[run_id]))
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ALL_COLUMNS)
        writer.writeheader()
        writer.writerows(output_rows)
    return len(output_rows)
