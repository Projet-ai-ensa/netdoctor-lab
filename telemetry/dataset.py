"""Offline telemetry/event join. Only accepted real manifests can produce labels.

Labels attach by **session and time**, not by run id. The collector and the experiment runner
generate their own run ids (`run_<UTC>_<hex>` and a random hex) and cannot share one, but both
take the same `--session_id`. A capture can also span several faults. So each window is placed in
a session (from the collector's capture manifest, its folder, an explicit argument, or, for old
data, a manifest with the same run id) and labeled from that session's verified intervals:

* a fault manifest labels the windows wholly inside [effect + 10 s, restore - 10 s];
* a healthy interval declared by the operator labels the windows wholly inside it, and may not come
  within 10 s of any fault interval of the same session;
* everything else stays `transition`, is kept for replay and is excluded from training.

Labeled rows carry the labeling run's id (the experiment run, or the healthy interval's id).
Unlabeled rows keep the collector's run id. A dataset manifest with checksums is written next to
the CSV.
"""
from __future__ import annotations
import csv
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from data.schema import ALL_COLUMNS, LINKS, SCHEMA_VERSION, STRIDE_SECONDS, WINDOW_SECONDS
from experiments.runner.dataset import is_eligible_for_dataset
from telemetry.windows import parse_timestamp

GUARD_SECONDS = 10
EXPECTED_CLASSES = [("healthy", "none")] + [(s, link) for s in ("packet_loss", "link_down") for link in LINKS]
MIN_SESSIONS = 3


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


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _utc(value: str) -> datetime:
    return parse_timestamp(value)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_fault_manifests(manifests_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Return (eligible manifests, excluded files with reasons) for every manifest.json below the folder.

    Collector capture manifests (mode real_telemetry), simulated runs and rejected runs are
    excluded, not fatal: only accepted real runs may label data, and the folder may hold others.
    """
    eligible: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    seen: set[str] = set()
    for path in sorted(manifests_dir.rglob("manifest.json")):
        with path.open(encoding="utf-8") as handle:
            value = json.load(handle)
        if not isinstance(value, dict):
            excluded.append({"file": str(path), "reason": "not a JSON object"})
        elif value.get("mode") == "real_telemetry":
            excluded.append({"file": str(path), "reason": "collector capture manifest, never a source of labels"})
        elif not is_eligible_for_dataset(value):
            excluded.append({"file": str(path), "reason": f"mode={value.get('mode')}, status={value.get('status')}"})
        else:
            if not value.get("run_id") or not value.get("session_id"):
                raise ValueError(f"{path}: run_id and session_id are required")
            if value["run_id"] in seen:
                raise ValueError(f"duplicate manifest run_id: {value['run_id']}")
            seen.add(value["run_id"])
            eligible.append({**value, "_file": str(path), "_sha256": sha256_file(path)})
    return eligible, excluded


def load_healthy_intervals(path: Path) -> list[dict[str, Any]]:
    """Operator-declared healthy steady intervals, each with the evidence that the lab was healthy.

    JSON list of {"run_id", "session_id", "start_utc", "end_utc", "evidence"}. The interval is the
    steady interval itself (no extra margin is applied), so declare it conservatively.
    """
    with path.open(encoding="utf-8") as handle:
        items = json.load(handle)
    if not isinstance(items, list):
        raise ValueError(f"{path}: expected a JSON list of healthy intervals")
    out, ids = [], set()
    for n, item in enumerate(items, 1):
        where = f"{path} item {n}"
        for key in ("run_id", "session_id", "start_utc", "end_utc", "evidence"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                raise ValueError(f"{where}: '{key}' is required (evidence: what shows the lab was healthy, e.g. a baseline PASS)")
        if item["run_id"] in ids:
            raise ValueError(f"{where}: duplicate run_id {item['run_id']!r}")
        ids.add(item["run_id"])
        start, end = _utc(item["start_utc"]), _utc(item["end_utc"])
        if (end - start).total_seconds() < WINDOW_SECONDS:
            raise ValueError(f"{where}: interval must be at least {WINDOW_SECONDS} s long")
        out.append({"run_id": item["run_id"], "session_id": item["session_id"], "fault_type": "healthy",
                    "steady_start_utc": _iso(start), "steady_end_utc": _iso(end), "mode": "real",
                    "status": "accepted", "evidence": item["evidence"], "_file": str(path), "_sha256": sha256_file(path)})
    return out


def _fault_zone(manifest: dict[str, Any]) -> tuple[datetime, datetime]:
    effect = manifest.get("fault_start_utc") or manifest.get("effect_verified_utc")
    restore = manifest.get("fault_restore_utc") or manifest.get("restore_started_utc")
    if not effect or not restore:
        raise ValueError(f"manifest {manifest.get('run_id')}: missing observed effect/restore interval")
    return _utc(effect), _utc(restore)


def _check_session_intervals(by_session: dict[str, list[dict[str, Any]]]) -> None:
    """Healthy intervals must keep clear of faults; faults of one session cannot overlap."""
    guard = timedelta(seconds=GUARD_SECONDS)
    for session, items in by_session.items():
        faults = [m for m in items if m["fault_type"] != "healthy"]
        healthy = [m for m in items if m["fault_type"] == "healthy"]
        zones = [(m, *_fault_zone(m)) for m in faults]
        for i, (a, a0, a1) in enumerate(zones):
            for b, b0, b1 in zones[i + 1:]:
                if a0 < b1 and b0 < a1:
                    raise ValueError(f"session {session}: faults {a['run_id']} and {b['run_id']} overlap in time")
        for h in healthy:
            if "steady_start_utc" not in h:
                continue
            h0, h1 = _utc(h["steady_start_utc"]), _utc(h["steady_end_utc"])
            for m, f0, f1 in zones:
                if h0 < f1 + guard and f0 - guard < h1:
                    raise ValueError(f"session {session}: healthy interval {h['run_id']} comes within {GUARD_SECONDS} s of the fault {m['run_id']}")


def _find_capture_session(run_id: str, captures_dir: Path | None) -> str | None:
    """Session of a collector run: its capture manifest, else the runs/<session>/<run_id>/ folder."""
    if captures_dir is None:
        return None
    for folder in sorted(captures_dir.rglob(run_id)):
        if not folder.is_dir():
            continue
        manifest = folder / "manifest.json"
        if manifest.is_file():
            value = json.loads(manifest.read_text(encoding="utf-8"))
            if value.get("run_id") == run_id and value.get("mode") == "real_telemetry" and value.get("session_id"):
                return value["session_id"]
        return folder.parent.name
    return None


def _blank_row(window: dict[str, Any], session_id: str, run_id: str) -> dict[str, Any]:
    row = {column: None for column in ALL_COLUMNS}
    row.update({"schema_version": SCHEMA_VERSION, "run_id": run_id, "session_id": session_id,
                "window_start_utc": window["window_start_utc"], "phase": "transition",
                **window["features"], "e2e_probes": window.get("e2e_probes")})
    return row


def _label_in_session(window: dict[str, Any], labelers: list[dict[str, Any]], session_id: str, capture_run: str) -> dict[str, Any]:
    steady = []
    for manifest in labelers:
        row = _label_window(window, manifest)
        if row["phase"] == "steady":
            steady.append(row)
    if len(steady) > 1:
        raise ValueError(f"window {window['window_start_utc']} of session {session_id} is steady for several intervals: "
                         + ", ".join(r["run_id"] for r in steady))
    return steady[0] if steady else _blank_row(window, session_id, capture_run)


def _read_recording(path: Path) -> list[dict[str, Any]]:
    windows = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            window = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{line_no}: invalid JSON ({error})") from error
        windows.append(window)
    if not windows:
        raise ValueError(f"{path}: no windows")
    run_ids = {w.get("run_id") for w in windows}
    if len(run_ids) != 1 or None in run_ids:
        raise ValueError(f"{path}: a recording must hold exactly one run_id, found {sorted(map(str, run_ids))}")
    return windows


def _git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10,
                             cwd=Path(__file__).resolve().parent.parent)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def export_dataset_detailed(recordings_dir: Path, manifests_dir: Path, output_csv: Path, *,
                            captures_dir: Path | None = None, session_id: str | None = None,
                            healthy_intervals: Path | None = None) -> dict[str, Any]:
    """Join real feature windows to verified intervals, write the CSV and its manifest, return the manifest."""
    faults, excluded = load_fault_manifests(manifests_dir)
    healthy = load_healthy_intervals(healthy_intervals) if healthy_intervals else []
    labelers: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for manifest in faults + healthy:
        labelers[manifest["session_id"]].append(manifest)
    _check_session_intervals(labelers)
    legacy_sessions = {m["run_id"]: m["session_id"] for m in faults}

    rows: list[dict[str, Any]] = []
    recordings_info = []
    for path in sorted(recordings_dir.glob("*.jsonl")):
        windows = _read_recording(path)
        run_id = windows[0]["run_id"]
        if session_id:
            session, how = session_id, "argument"
        elif (found := _find_capture_session(run_id, captures_dir)):
            session, how = found, "capture manifest or folder"
        elif run_id in legacy_sessions:
            session, how = legacy_sessions[run_id], "manifest with the same run_id"
        else:
            raise ValueError(f"{path}: cannot tell which session run {run_id!r} belongs to. Pass --captures with the "
                             "collector's runs folder (runs/<session>/<run_id>/), or --session-id.")
        for window in windows:
            rows.append(_label_in_session(window, labelers.get(session, []), session, run_id))
        recordings_info.append({"file": str(path), "sha256": sha256_file(path), "windows": len(windows),
                                "collector_run_id": run_id, "session_id": session, "session_found_from": how})

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ALL_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    steady = [r for r in rows if r["phase"] == "steady"]
    by_session: dict[str, Counter] = defaultdict(Counter)
    classes: dict[str, set] = defaultdict(set)
    for r in rows:
        by_session[r["session_id"]][r["phase"]] += 1
    for r in steady:
        classes[r["session_id"]].add((r["state"], r["link_id"]))
    warnings = []
    for s in sorted(by_session):
        missing = [f"{st}/{ln}" for st, ln in EXPECTED_CLASSES if (st, ln) not in classes[s]]
        if missing:
            warnings.append(f"session {s}: no steady windows for {', '.join(missing)}")
    complete = [s for s in by_session if not [c for c in EXPECTED_CLASSES if c not in classes[s]]]
    if len(complete) < MIN_SESSIONS:
        warnings.append(f"{len(complete)} session(s) cover all 7 classes (healthy plus loss and outage on each of 3 links); "
                        f"at least {MIN_SESSIONS} are needed for a held-out evaluation, 5 are preferred")
    if not steady:
        warnings.append("no steady labeled windows: nothing here can be used for training")

    manifest = {
        "dataset_schema_version": SCHEMA_VERSION,
        "created_utc": _iso(datetime.now(timezone.utc)),
        "git_commit": _git_commit(),
        "output": {"file": str(output_csv), "sha256": sha256_file(output_csv), "rows": len(rows), "steady_rows": len(steady)},
        "rules": {"window_seconds": WINDOW_SECONDS, "stride_seconds": STRIDE_SECONDS, "guard_seconds": GUARD_SECONDS,
                  "fault": "steady only if the whole window lies inside [effect + guard, restore - guard]",
                  "healthy": "steady only if the whole window lies inside a declared healthy interval that stays "
                             f"{GUARD_SECONDS} s clear of every fault interval of the session",
                  "other": "transition: kept for replay, excluded from training"},
        "counts": {
            "by_label": {f"{k[0]}/{k[1]}": v for k, v in sorted(Counter((r["state"], r["link_id"]) for r in steady).items())},
            "by_session": {s: dict(c) for s, c in sorted(by_session.items())},
        },
        "recordings": recordings_info,
        "fault_manifests": [{k: m.get(k) for k in ("run_id", "session_id", "fault_type", "target_link_id",
                                                    "fault_start_utc", "fault_restore_utc")}
                            | {"file": m["_file"], "sha256": m["_sha256"]} for m in faults if m["fault_type"] != "healthy"],
        "healthy_intervals": [{k: m[k] for k in ("run_id", "session_id", "steady_start_utc", "steady_end_utc")}
                              | {"evidence": m.get("evidence"), "file": m["_file"], "sha256": m["_sha256"]}
                              for m in faults + healthy if m["fault_type"] == "healthy" and m.get("steady_start_utc")],
        "excluded_manifests": excluded,
        "warnings": warnings,
    }
    manifest_path = output_csv.with_name(output_csv.stem + ".manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    manifest["manifest_file"] = str(manifest_path)
    return manifest


def export_dataset(recordings_dir: Path, manifests_dir: Path, output_csv: Path, **options: Any) -> int:
    """Join real feature windows to verified manifests and write ALL_COLUMNS CSV. Returns the row count."""
    return export_dataset_detailed(recordings_dir, manifests_dir, output_csv, **options)["output"]["rows"]
