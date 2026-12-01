"""Dataset join by session and time (collector and experiment runner do not share run ids)."""
import csv
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from data.schema import ALL_COLUMNS
from scripts import export_dataset as cli
from telemetry.dataset import export_dataset, export_dataset_detailed

T0 = datetime(2026, 12, 2, 9, 0, 0, tzinfo=timezone.utc)
COLLECTOR_RUN = "run_20261202T090000Z_deadbeef"
FEATURES = {"e2e_loss_pct": 0.0, "e2e_rtt_ms": 0.1, "throughput_mbps": 5000.0,
            "r1_r2_loss_pct": 0.0, "r1_r2_rtt_ms": 0.1, "r1_r2_neighbor_up": 1,
            "r1_r3_loss_pct": 0.0, "r1_r3_rtt_ms": 0.1, "r1_r3_neighbor_up": 1,
            "r2_r3_loss_pct": 0.0, "r2_r3_rtt_ms": 0.1, "r2_r3_neighbor_up": 1}


def z(offset_seconds):
    return (T0 + timedelta(seconds=offset_seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def at(minute, second=0):
    return minute * 60 + second


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def experiment_manifest(fault, link, start, restore, session="session_01", status="accepted", run_id=None):
    return {"run_id": run_id or uuid4().hex, "session_id": session, "mode": "real", "status": status,
            "fault_type": fault, "target_link_id": link, "injection_ok": True, "recovery_verified": True,
            "fault_start_utc": z(start), "fault_restore_utc": z(restore)}


def build(tmp_path, *, run_id=COLLECTOR_RUN, session="session_01", capture_manifest=True, windows_end=at(7)):
    """One 7-minute capture holding two faults, in the folder layout both tools write by default."""
    runs = tmp_path / "runs"
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    with (recordings / f"{run_id}.jsonl").open("w", encoding="utf-8") as f:
        for s in range(0, windows_end - 29, 10):
            f.write(json.dumps({"schema_version": "0.2", "window_start_utc": z(s), "run_id": run_id,
                                "e2e_probes": 30, "features": FEATURES}) + "\n")
    folder = runs / session / run_id
    folder.mkdir(parents=True)
    if capture_manifest:
        write_json(folder / "manifest.json", {"run_id": run_id, "session_id": session, "mode": "real_telemetry",
                                              "status": "captured"})
    a = experiment_manifest("link_down", "r1_r3", at(1, 30), at(3))
    b = experiment_manifest("packet_loss", "r1_r3", at(4), at(5, 30))
    bad = experiment_manifest("link_down", "r2_r3", at(6), at(6, 20), status="rejected_injection_failed")
    for m in (a, b, bad):
        write_json(runs / m["run_id"] / "manifest.json", m)
    healthy = [
        {"run_id": "healthy_session_01_pre", "session_id": session, "start_utc": z(0), "end_utc": z(at(1, 10)),
         "evidence": "verify_lab.sh baseline PASS before the first fault"},
        {"run_id": "healthy_session_01_mid", "session_id": session, "start_utc": z(at(3, 20)), "end_utc": z(at(3, 50)),
         "evidence": "verify_lab.sh baseline PASS after recovery"},
    ]
    write_json(tmp_path / "healthy.json", healthy)
    return recordings, runs, tmp_path / "healthy.json", (a, b)


def read_rows(path):
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_labels_attach_by_session_and_time_when_run_ids_differ(tmp_path):
    recordings, runs, healthy, (a, b) = build(tmp_path)
    assert COLLECTOR_RUN not in (a["run_id"], b["run_id"])
    out = tmp_path / "out" / "windows.csv"
    result = export_dataset_detailed(recordings, runs, out, captures_dir=runs, healthy_intervals=healthy)
    rows = read_rows(out)
    assert len(rows) == 40 and list(rows[0]) == ALL_COLUMNS
    steady = [r for r in rows if r["phase"] == "steady"]
    by = {}
    for r in steady:
        by.setdefault((r["state"], r["link_id"]), []).append(r)
    assert {k: len(v) for k, v in by.items()} == {("healthy", "none"): 6, ("link_down", "r1_r3"): 5,
                                                   ("packet_loss", "r1_r3"): 5}
    # the outage windows are exactly those wholly inside [effect + 10 s, restore - 10 s]
    assert [r["window_start_utc"] for r in by[("link_down", "r1_r3")]] == [z(s) for s in range(at(1, 40), at(2, 30), 10)]
    # labeled rows carry the labeling run id; unlabeled rows keep the collector's
    assert {r["run_id"] for r in by[("link_down", "r1_r3")]} == {a["run_id"]}
    assert {r["run_id"] for r in by[("packet_loss", "r1_r3")]} == {b["run_id"]}
    assert {r["run_id"] for r in by[("healthy", "none")]} == {"healthy_session_01_pre", "healthy_session_01_mid"}
    transition = [r for r in rows if r["phase"] == "transition"]
    assert len(transition) == 24 and {r["run_id"] for r in transition} == {COLLECTOR_RUN}
    assert all(r["state"] == "" and r["link_id"] == "" for r in transition)
    assert all(r["session_id"] == "session_01" for r in rows)
    assert result["output"]["steady_rows"] == 16


def test_healthy_rows_never_touch_a_fault(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path)
    export_dataset(recordings, runs, tmp_path / "w.csv", captures_dir=runs, healthy_intervals=healthy)
    rows = read_rows(tmp_path / "w.csv")
    for r in rows:
        assert (r["state"] == "healthy") == (r["link_id"] == "none") if r["phase"] == "steady" else True
    healthy_windows = [r["window_start_utc"] for r in rows if r["state"] == "healthy"]
    # no healthy window starts within 30 s before, or inside, a fault interval
    for fault_start, fault_end in ((at(1, 30), at(3)), (at(4), at(5, 30))):
        assert not [w for w in healthy_windows if z(fault_start - 30) < w < z(fault_end)]


def test_without_healthy_intervals_no_healthy_label_exists(tmp_path):
    recordings, runs, _, _ = build(tmp_path)
    result = export_dataset_detailed(recordings, runs, tmp_path / "w.csv", captures_dir=runs)
    assert "healthy/none" not in result["counts"]["by_label"]
    assert any("healthy/none" in w for w in result["warnings"])


def test_ineligible_and_collector_manifests_are_skipped_not_fatal(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path)
    result = export_dataset_detailed(recordings, runs, tmp_path / "w.csv", captures_dir=runs, healthy_intervals=healthy)
    reasons = " ".join(e["reason"] for e in result["excluded_manifests"])
    assert "collector capture manifest" in reasons and "rejected_injection_failed" in reasons
    assert len(result["fault_manifests"]) == 2  # the rejected run never labels anything
    assert all(m["run_id"] != "x" for m in result["fault_manifests"])


def test_dataset_manifest_has_checksums_counts_and_coverage_warnings(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path)
    out = tmp_path / "windows.csv"
    result = export_dataset_detailed(recordings, runs, out, captures_dir=runs, healthy_intervals=healthy)
    stored = json.loads((tmp_path / "windows.manifest.json").read_text())
    assert stored["output"]["sha256"] == hashlib.sha256(out.read_bytes()).hexdigest() == result["output"]["sha256"]
    assert stored["counts"]["by_label"] == {"healthy/none": 6, "link_down/r1_r3": 5, "packet_loss/r1_r3": 5}
    assert stored["counts"]["by_session"]["session_01"] == {"steady": 16, "transition": 24}
    rec = stored["recordings"][0]
    assert rec["session_found_from"] == "capture manifest or folder" and rec["windows"] == 40
    assert rec["sha256"] == hashlib.sha256((recordings / f"{COLLECTOR_RUN}.jsonl").read_bytes()).hexdigest()
    assert all(len(m["sha256"]) == 64 for m in stored["fault_manifests"] + stored["healthy_intervals"])
    assert any("no steady windows for" in w and "link_down/r1_r2" in w for w in stored["warnings"])
    assert any("at least 3 are needed" in w for w in stored["warnings"])


def test_session_comes_from_the_folder_when_the_capture_manifest_is_missing(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path, capture_manifest=False)
    result = export_dataset_detailed(recordings, runs, tmp_path / "w.csv", captures_dir=runs, healthy_intervals=healthy)
    assert result["recordings"][0]["session_id"] == "session_01"


def test_unknown_session_is_an_error_that_says_how_to_fix_it(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path)
    with pytest.raises(ValueError, match="--captures"):
        export_dataset(recordings, runs, tmp_path / "w.csv", healthy_intervals=healthy)


def test_explicit_session_id_works_without_captures(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path)
    n = export_dataset(recordings, runs, tmp_path / "w.csv", session_id="session_01", healthy_intervals=healthy)
    assert n == 40


def test_old_behavior_with_matching_run_ids_still_works(tmp_path):
    recordings, runs, _, _ = build(tmp_path)
    shared = "run_shared_1"
    (recordings / f"{COLLECTOR_RUN}.jsonl").rename(recordings / f"{shared}.jsonl")
    lines = (recordings / f"{shared}.jsonl").read_text().replace(COLLECTOR_RUN, shared)
    (recordings / f"{shared}.jsonl").write_text(lines)
    m = experiment_manifest("link_down", "r1_r3", at(1, 30), at(3), run_id=shared)
    write_json(runs / "legacy" / "manifest.json", m)
    result = export_dataset_detailed(recordings, runs / "legacy", tmp_path / "w.csv")
    assert result["recordings"][0]["session_found_from"] == "manifest with the same run_id"
    assert result["counts"]["by_label"] == {"link_down/r1_r3": 5}


def test_healthy_interval_close_to_a_fault_is_rejected(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path)
    items = json.loads(healthy.read_text())
    items[0]["end_utc"] = z(at(1, 25))  # inside the 10 s guard before the fault at 01:30
    healthy.write_text(json.dumps(items))
    with pytest.raises(ValueError, match="comes within 10 s"):
        export_dataset(recordings, runs, tmp_path / "w.csv", captures_dir=runs, healthy_intervals=healthy)


@pytest.mark.parametrize("missing", ["evidence", "run_id", "session_id", "start_utc", "end_utc"])
def test_healthy_interval_needs_evidence_and_ids(tmp_path, missing):
    recordings, runs, healthy, _ = build(tmp_path)
    items = json.loads(healthy.read_text())
    del items[0][missing]
    healthy.write_text(json.dumps(items))
    with pytest.raises(ValueError, match=missing):
        export_dataset(recordings, runs, tmp_path / "w.csv", captures_dir=runs, healthy_intervals=healthy)


def test_short_healthy_interval_is_rejected(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path)
    items = json.loads(healthy.read_text())
    items[0]["end_utc"] = z(20)
    healthy.write_text(json.dumps(items))
    with pytest.raises(ValueError, match="at least 30 s"):
        export_dataset(recordings, runs, tmp_path / "w.csv", captures_dir=runs, healthy_intervals=healthy)


def test_overlapping_faults_in_one_session_are_rejected(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path)
    clash = experiment_manifest("link_down", "r1_r2", at(2), at(3, 30))
    write_json(runs / clash["run_id"] / "manifest.json", clash)
    with pytest.raises(ValueError, match="overlap in time"):
        export_dataset(recordings, runs, tmp_path / "w.csv", captures_dir=runs, healthy_intervals=healthy)


def test_duplicate_manifest_run_id_is_rejected(tmp_path):
    recordings, runs, healthy, (a, _) = build(tmp_path)
    write_json(runs / "copy" / "manifest.json", a)
    with pytest.raises(ValueError, match="duplicate manifest run_id"):
        export_dataset(recordings, runs, tmp_path / "w.csv", captures_dir=runs, healthy_intervals=healthy)


def test_recording_with_two_run_ids_is_rejected(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path)
    path = recordings / f"{COLLECTOR_RUN}.jsonl"
    lines = path.read_text().splitlines()
    lines[3] = lines[3].replace(COLLECTOR_RUN, "run_other")
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(ValueError, match="exactly one run_id"):
        export_dataset(recordings, runs, tmp_path / "w.csv", captures_dir=runs, healthy_intervals=healthy)


def test_two_sessions_never_label_each_other(tmp_path):
    recordings, runs, healthy, _ = build(tmp_path, session="session_02")  # faults belong to session_01
    result = export_dataset_detailed(recordings, runs, tmp_path / "w.csv", captures_dir=runs)
    assert result["output"]["steady_rows"] == 0 and any("no steady labeled windows" in w for w in result["warnings"])


def test_cli_prints_summary_and_strict_fails_on_missing_coverage(tmp_path, capsys):
    recordings, runs, healthy, _ = build(tmp_path)
    args = ["--recordings", str(recordings), "--manifests", str(runs), "--captures", str(runs),
            "--healthy-intervals", str(healthy), "--output", str(tmp_path / "cli.csv")]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "16 steady" in out and "healthy/none: 6" in out and "WARNING" in out
    assert cli.main(args + ["--strict"]) == 1
    assert cli.main(["--recordings", str(recordings), "--manifests", str(runs),
                     "--output", str(tmp_path / "bad.csv")]) == 2
    assert "--captures" in capsys.readouterr().err


def test_exported_csv_loads_with_chahds_loader(tmp_path):
    pd = pytest.importorskip("pandas")
    recordings, runs, healthy, _ = build(tmp_path)
    out = tmp_path / "windows.csv"
    export_dataset(recordings, runs, out, captures_dir=runs, healthy_intervals=healthy)
    ml = str(Path(__file__).resolve().parent.parent / "ml")
    sys.path.insert(0, ml)
    try:
        import load_data
    finally:
        sys.path.remove(ml)
    data = load_data.load(str(out))
    assert len(data) == 16 and set(data["state"]) == {"healthy", "link_down", "packet_loss"}
    assert isinstance(data, pd.DataFrame)
