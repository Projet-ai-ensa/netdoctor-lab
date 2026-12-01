"""Write the manifest of a training CSV built by scripts/build_real_dataset.py, and check its quality.

    python scripts/dataset_manifest.py --data /var/tmp/netdoctor --csv /var/tmp/netdoctor/windows_0.2.csv

Reads the session folders the collector, the experiment runner and the builder use
(captures/, recordings/, faults/, healthy.csv) and the CSV. It changes none of them. It writes
<csv name>.manifest.json next to the CSV with:

* SHA-256 of the CSV and of every input file, the repository commit, and when it was made;
* window counts per class and per session, and which of the 7 classes each session covers;
* topology revisions per session, from the accepted fault manifests;
* the manifests that did not label anything, with the reason;
* a parity check: the windows the collector wrote live versus the windows rebuilt from raw.jsonl;
* warnings for everything that would make the dataset weaker than it looks.

Warnings never change the CSV. --strict turns them into exit code 1.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import math
import platform
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.schema import FEATURE_COLUMNS, LINKS, WINDOW_SECONDS  # noqa: E402
from telemetry.windows import parse_timestamp  # noqa: E402

DEFAULT_MIN_HEALTHY_SECONDS = 25 * 60  # Chahd's controlled healthy baseline
MIN_SESSIONS = 3
EXPECTED_CLASSES = [("healthy", "none")] + [(s, link) for s in ("packet_loss", "link_down") for link in LINKS]
MIN_PROBES = 20


def load_builder():
    """Chahd's builder, imported so its constants and window code are never copied here."""
    spec = importlib.util.spec_from_file_location("build_real_dataset", ROOT / "scripts" / "build_real_dataset.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_state() -> dict:
    def run(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
    try:
        return {"commit": run("rev-parse", "HEAD") or None, "uncommitted_changes": bool(run("status", "--porcelain"))}
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "uncommitted_changes": None}


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def union_seconds(starts: list[datetime]) -> int:
    """Seconds covered by the union of [start, start + 30 s) over the given window starts."""
    covered, edge = 0, None
    for start in sorted(set(starts)):
        end = start + timedelta(seconds=WINDOW_SECONDS)
        covered += (end - (start if edge is None or start >= edge else edge)).total_seconds()
        edge = end if edge is None or end > edge else edge
    return int(covered)


def fault_runs(data: Path, builder) -> tuple[list[dict], list[dict]]:
    """(manifests that label data, every manifest with the reason it was or was not used)."""
    used, listed = [], []
    for path in sorted((data / "faults").rglob("manifest.json")):
        value = json.loads(path.read_text(encoding="utf-8"))
        reason = None
        if value.get("mode") != "real" or value.get("status") != "accepted":
            reason = f"status {value.get('status')}"
        elif (value.get("observed_duration_seconds") or 0) < builder.MIN_FAULT_SECONDS:
            reason = f"fault shorter than {builder.MIN_FAULT_SECONDS} s"
        entry = {"file": str(path), "sha256": sha256_file(path), "run_id": value.get("run_id"),
                 "session_id": value.get("session_id"), "fault_type": value.get("fault_type"),
                 "target_link_id": value.get("target_link_id"), "status": value.get("status"),
                 "observed_duration_seconds": value.get("observed_duration_seconds"),
                 "topology_revision": value.get("topology_revision"),
                 "used_for_labels": reason is None, "not_used_because": reason}
        listed.append(entry)
        if reason is None:
            used.append(entry)
    return used, listed


def same_value(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-9)


def live_vs_rebuilt(capture: Path, data: Path, builder) -> dict:
    """Do the windows written live match the windows rebuilt from this capture's raw.jsonl?"""
    info = json.loads((capture / "manifest.json").read_text(encoding="utf-8"))
    out = {"run_id": info["run_id"], "session_id": info["session_id"]}
    # Prefer the recording inside the folder we were given: the capture manifest holds the absolute path
    # from capture time, which is stale as soon as the folder is copied or moved.
    recording = data / "recordings" / f"{info['run_id']}.jsonl"
    if not recording.is_file():
        recording = Path(info.get("recording_file") or "")
    if not recording.is_file():
        return {**out, "status": "no recording file found"}
    live = {}
    for line in recording.read_text(encoding="utf-8").splitlines():
        if line.strip():
            window = json.loads(line)
            live[window["window_start_utc"]] = window
    _, rebuilt_list = builder.capture_windows(capture)
    rebuilt = {w["window_start_utc"]: w for w in rebuilt_list}
    common = sorted(set(live) & set(rebuilt))
    different = []
    for start in common:
        names = [k for k in ["e2e_probes"] + FEATURE_COLUMNS
                 if not same_value(live[start].get("e2e_probes") if k == "e2e_probes" else live[start]["features"].get(k),
                                   rebuilt[start].get("e2e_probes") if k == "e2e_probes" else rebuilt[start]["features"].get(k))]
        if names:
            different.append({"window_start_utc": start, "fields": names})
    return {**out, "status": "compared", "recording": str(recording), "recording_sha256": sha256_file(recording),
            "compared": len(common), "identical": len(common) - len(different), "different": len(different),
            "different_windows": different[:10], "only_in_live_recording": len(set(live) - set(rebuilt)),
            "only_in_rebuilt": len(set(rebuilt) - set(live))}


def build_manifest(data: Path, csv_path: Path, min_healthy_seconds: int) -> dict:
    builder = load_builder()
    rows = read_csv(csv_path)
    warnings: list[str] = []

    by_session: dict[str, Counter] = defaultdict(Counter)
    healthy_starts: dict[str, list] = defaultdict(list)
    for row in rows:
        by_session[row["session_id"]][(row["state"], row["link_id"])] += 1
        if row["state"] == "healthy":
            healthy_starts[row["session_id"]].append(parse_timestamp(row["window_start_utc"]))
    classes = Counter((r["state"], r["link_id"]) for r in rows)

    for session in sorted(by_session):
        missing = [f"{s}/{link}" for s, link in EXPECTED_CLASSES if (s, link) not in by_session[session]]
        if missing:
            warnings.append(f"session {session}: no windows for {', '.join(missing)}")
    complete = [s for s in by_session if all((c in by_session[s]) for c in EXPECTED_CLASSES)]
    if len(complete) < MIN_SESSIONS:
        warnings.append(f"{len(complete)} session(s) cover all 7 classes; at least {MIN_SESSIONS} are needed for a "
                        "held-out evaluation, 5 are preferred")

    healthy_seconds = {s: union_seconds(healthy_starts.get(s, [])) for s in sorted(by_session)}
    if min_healthy_seconds:
        for session, seconds in healthy_seconds.items():
            if seconds < min_healthy_seconds:
                warnings.append(f"session {session}: {seconds} s of healthy windows, below the {min_healthy_seconds} s "
                                f"({min_healthy_seconds // 60} min) controlled baseline")

    null_neighbor = sum(1 for r in rows for link in LINKS if r[f"{link}_neighbor_up"] == "")
    if null_neighbor:
        warnings.append(f"{null_neighbor} neighbor_up cell(s) are empty in labeled windows: OSPF state was unknown")
    low_probes = sum(1 for r in rows if (float(r["e2e_probes"]) if r["e2e_probes"] else 0) < MIN_PROBES)
    if low_probes:
        warnings.append(f"{low_probes} labeled window(s) have fewer than {MIN_PROBES} end-to-end probes")
    if not rows:
        warnings.append("the CSV has no labeled windows")

    used, listed = fault_runs(data, builder)
    revisions: dict[str, set] = defaultdict(set)
    for run in used:
        if not run["topology_revision"]:
            warnings.append(f"fault run {run['run_id']} has no topology_revision")
        else:
            revisions[run["session_id"]].add(run["topology_revision"])
    for session, found in sorted(revisions.items()):
        if len(found) > 1:
            warnings.append(f"session {session} mixes topology revisions: {', '.join(sorted(found))}")
    if len({r for found in revisions.values() for r in found}) > 1:
        warnings.append("sessions were run on different topology revisions")

    captures, parity = [], []
    for manifest in sorted((data / "captures").rglob("manifest.json")):
        info = json.loads(manifest.read_text(encoding="utf-8"))
        capture = manifest.parent
        raw = capture / "raw.jsonl"
        captures.append({"run_id": info.get("run_id"), "session_id": info.get("session_id"),
                         "started_at": info.get("started_at"), "stopped_at": info.get("stopped_at"),
                         "windows_emitted": info.get("windows_emitted"),
                         "manifest_sha256": sha256_file(manifest),
                         "raw_file": str(raw), "raw_sha256": sha256_file(raw) if raw.is_file() else None})
        if raw.is_file():
            parity.append(live_vs_rebuilt(capture, data, builder))
    for p in parity:
        if p["status"] != "compared":
            warnings.append(f"capture {p['run_id']}: live windows not compared ({p['status']})")
        elif p["different"]:
            warnings.append(f"capture {p['run_id']}: {p['different']} of {p['compared']} live windows differ from the "
                            "windows rebuilt from raw.jsonl (dashboard and training would not see the same data)")

    healthy_file = data / "healthy.csv"
    healthy_info = None
    if healthy_file.exists():
        healthy_info = {"file": str(healthy_file), "sha256": sha256_file(healthy_file), "periods": read_csv(healthy_file)}

    return {
        "generated_by": "scripts/dataset_manifest.py",
        "dataset_schema_version": "0.2",
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repository": git_state(),
        "python": platform.python_version(),
        "csv": {"file": str(csv_path), "sha256": sha256_file(csv_path), "rows": len(rows)},
        "rules": {"window_seconds": WINDOW_SECONDS, "min_fault_seconds": builder.MIN_FAULT_SECONDS,
                  "min_healthy_seconds_per_session": min_healthy_seconds,
                  "note": "labels come only from accepted real fault manifests and healthy periods with a passing baseline before and after"},
        "counts": {"by_label": {f"{s}/{link}": n for (s, link), n in sorted(classes.items())},
                   "by_session": {s: {f"{a}/{b}": n for (a, b), n in sorted(c.items())} for s, c in sorted(by_session.items())},
                   "healthy_seconds_by_session": healthy_seconds},
        "topology_revisions": {s: sorted(v) for s, v in sorted(revisions.items())},
        "captures": captures,
        "fault_runs": listed,
        "healthy_periods": healthy_info,
        "live_vs_rebuilt": parity,
        "warnings": warnings,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True, help="the collection folder (captures/, recordings/, faults/, healthy.csv)")
    ap.add_argument("--csv", type=Path, required=True, help="the training CSV written by scripts/build_real_dataset.py")
    ap.add_argument("--min-healthy-seconds", type=int, default=DEFAULT_MIN_HEALTHY_SECONDS,
                    help="warn when a session has less healthy time than this (default 1500 = 25 min; 0 disables)")
    ap.add_argument("--strict", action="store_true", help="exit 1 when there are warnings")
    args = ap.parse_args(argv)
    if not args.csv.is_file():
        print(f"CSV not found: {args.csv}", file=sys.stderr)
        return 2
    if not (args.data / "captures").is_dir():
        print(f"no captures/ folder in {args.data}", file=sys.stderr)
        return 2
    manifest = build_manifest(args.data, args.csv, args.min_healthy_seconds)
    out = args.csv.with_name(args.csv.stem + ".manifest.json")
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Dataset manifest: {out}")
    print(f"CSV sha256 {manifest['csv']['sha256']}  ({manifest['csv']['rows']} labeled windows)")
    for label, count in manifest["counts"]["by_label"].items():
        print(f"  {label}: {count}")
    for session, seconds in manifest["counts"]["healthy_seconds_by_session"].items():
        print(f"  healthy time, {session}: {seconds} s")
    for p in manifest["live_vs_rebuilt"]:
        if p["status"] == "compared":
            print(f"  live vs rebuilt, {p['run_id']}: {p['identical']} of {p['compared']} windows identical")
    for warning in manifest["warnings"]:
        print(f"WARNING: {warning}")
    return 1 if (args.strict and manifest["warnings"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
