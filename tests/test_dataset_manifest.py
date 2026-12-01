"""Dataset manifest, live-versus-rebuilt parity and the finalize wrapper, on a synthetic collection folder.

The folder has the layout the collector, the experiment runner and scripts/build_real_dataset.py use:
captures/<session>/<run_id>/{raw.jsonl,manifest.json}, recordings/<run_id>.jsonl, faults/<run_id>/manifest.json,
healthy.csv. The CSV is built by the real builder script, not by the test.
"""
import csv
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from scripts import dataset_manifest, finalize_dataset
from telemetry.windows import build_window, completed_window_starts, utc_z

ROOT = Path(__file__).resolve().parent.parent
T0 = datetime(2026, 12, 2, 9, 0, 0, tzinfo=timezone.utc)
RUN = "run_20261202T090000Z_deadbeef"
SESSION = "session_01"
ADJACENT = {"r1": ("2.2.2.2", "3.3.3.3"), "r2": ("1.1.1.1", "3.3.3.3"), "r3": ("1.1.1.1", "2.2.2.2")}
LINK_NODES = {"r1_r2": (("r1", "2.2.2.2"), ("r2", "1.1.1.1")), "r1_r3": (("r1", "3.3.3.3"), ("r3", "1.1.1.1")),
              "r2_r3": (("r2", "3.3.3.3"), ("r3", "2.2.2.2"))}


def at(minute, second=0):
    return minute * 60 + second


def z(seconds):
    return utc_z(T0 + timedelta(seconds=seconds))


LINK_DOWN = (at(5), at(6, 30))      # observed effect to restore, r1_r3
PACKET_LOSS = (at(8), at(9, 30))    # r1_r3


def in_(interval, s):
    return interval[0] <= s < interval[1]


def raw_rows():
    rows = []
    for s in range(0, at(12)):
        down, lossy = in_(LINK_DOWN, s), in_(PACKET_LOSS, s)
        for stream in ("e2e", "r1_r2", "r1_r3", "r2_r3"):
            lost = (down and stream == "r1_r3") or (lossy and stream in ("r1_r3", "e2e") and s % 10 == 0)
            rows.append({"kind": "probe", "stream": stream, "outcome_known": True, "success": not lost,
                         "rtt_ms": None if lost else 0.1, "timestamp_utc": z(s)})
        if s % 5 == 0:
            for link, nodes in LINK_NODES.items():
                cut = down and link == "r1_r3"
                observations = []
                for node, expected in nodes:
                    ids = [i for i in ADJACENT[node] if not (cut and i == expected)]
                    table = {"neighbors": {i: [{"nbrState": "Full/DR", "converged": "Full"}] for i in ids}}
                    observations.append({"node": node, "expected_router_id": expected, "state": None,
                                         "command": {"status": "completed", "returncode": 0, "stdout": json.dumps(table)}})
                rows.append({"kind": "neighbor", "link_id": link, "timestamp_utc": z(s),
                             "neighbor_up": 0 if cut else 1, "observations": observations})
        if s % 10 == 0:
            rows.append({"kind": "throughput", "status": "completed", "throughput_mbps": 5000.0, "timestamp_utc": z(s)})
    return rows


def fault(kind, window, revision="abc123", status="accepted", seconds=None):
    start, restore = window
    return {"run_id": uuid4().hex, "session_id": SESSION, "mode": "real", "status": status, "fault_type": kind,
            "target_link_id": "r1_r3", "topology_revision": revision, "started_at": z(start - 30),
            "fault_start_utc": z(start), "fault_restore_utc": z(restore), "restored_at": z(restore + 5),
            "observed_duration_seconds": seconds if seconds is not None else restore - start,
            "injection_ok": True, "recovery_verified": True}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) + ("\n" if False else ""), encoding="utf-8")


def make_collection(root):
    rows = raw_rows()
    capture = root / "captures" / SESSION / RUN
    capture.mkdir(parents=True)
    with (capture / "raw.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    recording = root / "recordings" / f"{RUN}.jsonl"
    recording.parent.mkdir(parents=True)
    starts = list(completed_window_starts(T0 + timedelta(seconds=at(12)), T0))
    with recording.open("w", encoding="utf-8") as f:
        for start in starts:  # what the live collector writes: neighbor_up taken from the collector's own rows
            f.write(json.dumps(build_window(rows, start, RUN)) + "\n")
    write_json(capture / "manifest.json", {"run_id": RUN, "session_id": SESSION, "mode": "real_telemetry",
                                           "status": "captured", "started_at": z(0), "stopped_at": z(at(12)),
                                           "windows_emitted": len(starts), "raw_file": "raw.jsonl",
                                           "recording_file": str(recording)})
    for run in (fault("link_down", LINK_DOWN), fault("packet_loss", PACKET_LOSS),
                fault("link_down", (at(10), at(10, 40)), status="accepted", seconds=40),  # too short: labels nothing
                fault("packet_loss", (at(11), at(11, 30)), status="rejected_injection_failed")):
        write_json(root / "faults" / run["run_id"] / "manifest.json", run)
    with (root / "healthy.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["session_id", "start_utc", "end_utc"])
        w.writerow([SESSION, z(30), z(at(3, 30))])
    return root


def build_csv(root, name="windows.csv"):
    out = root / name
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_real_dataset.py"), "--data", str(root),
                           "--output", str(out)], capture_output=True, text=True, cwd=ROOT)
    assert done.returncode == 0, done.stdout + done.stderr
    return out


@pytest.fixture(scope="module")
def collection(tmp_path_factory):
    root = make_collection(tmp_path_factory.mktemp("collection"))
    build_csv(root)
    return root


@pytest.fixture
def copy(collection, tmp_path):
    target = tmp_path / "copy"
    shutil.copytree(collection, target)
    return target


def manifest_of(root, *extra):
    code = dataset_manifest.main(["--data", str(root), "--csv", str(root / "windows.csv"), *extra])
    return code, json.loads((root / "windows.manifest.json").read_text())


def tree_hashes(root):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*"))
            if p.is_file() and not p.name.startswith("windows.")}


def test_manifest_counts_checksums_and_provenance(collection):
    code, m = manifest_of(collection)
    assert code == 0
    assert m["csv"]["sha256"] == hashlib.sha256((collection / "windows.csv").read_bytes()).hexdigest()
    assert m["counts"]["by_label"] == {"healthy/none": 16, "link_down/r1_r3": 5, "packet_loss/r1_r3": 5}
    assert m["counts"]["healthy_seconds_by_session"] == {SESSION: 180}
    assert m["topology_revisions"] == {SESSION: ["abc123"]}
    raw = m["captures"][0]
    assert raw["raw_sha256"] == hashlib.sha256((collection / "captures" / SESSION / RUN / "raw.jsonl").read_bytes()).hexdigest()
    assert m["repository"]["commit"] and m["healthy_periods"]["periods"][0]["session_id"] == SESSION
    assert m["generated_by"] == "scripts/dataset_manifest.py"  # not to be confused with export_dataset.py's manifest


def test_fault_runs_list_why_each_run_was_or_was_not_used(collection):
    _, m = manifest_of(collection)
    used = [r for r in m["fault_runs"] if r["used_for_labels"]]
    skipped = {r["not_used_because"] for r in m["fault_runs"] if not r["used_for_labels"]}
    assert len(used) == 2 and len(m["fault_runs"]) == 4
    assert skipped == {"status rejected_injection_failed", "fault shorter than 90 s"}


def test_warns_about_the_25_minute_baseline_and_missing_classes(collection):
    _, m = manifest_of(collection)
    text = " | ".join(m["warnings"])
    assert "180 s of healthy windows, below the 1500 s (25 min)" in text
    assert "no windows for" in text and "link_down/r1_r2" in text
    assert "0 session(s) cover all 7 classes" in text
    _, relaxed = manifest_of(collection, "--min-healthy-seconds", "120")
    assert "controlled baseline" not in " ".join(relaxed["warnings"])
    _, off = manifest_of(collection, "--min-healthy-seconds", "0")
    assert "controlled baseline" not in " ".join(off["warnings"])


def test_live_windows_match_the_windows_rebuilt_from_raw(collection):
    _, m = manifest_of(collection)
    p = m["live_vs_rebuilt"][0]
    assert p["status"] == "compared" and p["compared"] > 60
    assert p["identical"] == p["compared"] and p["different"] == 0
    assert p["only_in_live_recording"] == 1  # the first aligned window, which the offline grid starts after
    assert not [w for w in m["warnings"] if "differ from the windows rebuilt" in w]


def test_parity_detects_live_windows_that_differ_from_raw(copy):
    """The old neighbor parser wrote null live while the offline rebuild read the real state."""
    recording = copy / "recordings" / f"{RUN}.jsonl"
    lines = [json.loads(line) for line in recording.read_text().splitlines()]
    for w in lines[10:16]:
        w["features"]["r1_r2_neighbor_up"] = None
    recording.write_text("\n".join(json.dumps(w) for w in lines) + "\n")
    _, m = manifest_of(copy)
    p = m["live_vs_rebuilt"][0]
    assert p["different"] == 6 and p["different_windows"][0]["fields"] == ["r1_r2_neighbor_up"]
    assert any("6 of" in w and "differ from the windows rebuilt" in w for w in m["warnings"])


def test_missing_recording_is_reported_not_fatal(copy):
    (copy / "recordings" / f"{RUN}.jsonl").unlink()
    manifest = json.loads((copy / "captures" / SESSION / RUN / "manifest.json").read_text())
    manifest["recording_file"] = "/nonexistent/recording.jsonl"
    (copy / "captures" / SESSION / RUN / "manifest.json").write_text(json.dumps(manifest))
    _, m = manifest_of(copy)
    assert m["live_vs_rebuilt"][0]["status"] == "no recording file found"
    assert any("not compared" in w for w in m["warnings"])


def test_topology_revision_problems_are_warned(copy):
    for path in (copy / "faults").rglob("manifest.json"):
        value = json.loads(path.read_text())
        if value["fault_type"] == "packet_loss" and value["status"] == "accepted":
            value["topology_revision"] = "def456"
            path.write_text(json.dumps(value))
    _, mixed = manifest_of(copy)
    assert any("mixes topology revisions" in w for w in mixed["warnings"])
    for path in (copy / "faults").rglob("manifest.json"):
        value = json.loads(path.read_text())
        value.pop("topology_revision")
        path.write_text(json.dumps(value))
    _, missing = manifest_of(copy)
    assert any("has no topology_revision" in w for w in missing["warnings"])


def test_empty_neighbor_cells_and_low_probe_windows_are_warned(copy):
    path = copy / "windows.csv"
    rows = list(csv.DictReader(path.open(newline="")))
    rows[0]["r1_r2_neighbor_up"] = ""
    rows[1]["e2e_probes"] = "5"
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    _, m = manifest_of(copy)
    text = " | ".join(m["warnings"])
    assert "1 neighbor_up cell(s) are empty" in text and "1 labeled window(s) have fewer than 20" in text


def test_strict_and_usage_errors(copy, capsys):
    assert dataset_manifest.main(["--data", str(copy), "--csv", str(copy / "windows.csv")]) == 0
    assert dataset_manifest.main(["--data", str(copy), "--csv", str(copy / "windows.csv"), "--strict"]) == 1
    assert dataset_manifest.main(["--data", str(copy), "--csv", str(copy / "missing.csv")]) == 2
    assert dataset_manifest.main(["--data", str(copy / "faults"), "--csv", str(copy / "windows.csv")]) == 2
    assert "healthy time" in capsys.readouterr().out


def test_the_tool_changes_none_of_its_inputs(copy):
    before = tree_hashes(copy)
    manifest_of(copy)
    assert tree_hashes(copy) == before


def test_finalize_builds_writes_the_manifest_and_publishes(copy, tmp_path):
    out = tmp_path / "out" / "final.csv"
    out.parent.mkdir()
    shared = tmp_path / "shared"
    code = finalize_dataset.main(["--data", str(copy), "--output", str(out), "--publish", str(shared),
                                  "--min-healthy-seconds", "120"])
    assert code == 0
    folders = list(shared.iterdir())
    assert len(folders) == 1 and folders[0].name.startswith("final_")
    names = sorted(p.name for p in folders[0].iterdir())
    assert names == ["SHA256SUMS", "final.csv", "final.manifest.json"]
    for line in (folders[0] / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        assert hashlib.sha256((folders[0] / name).read_bytes()).hexdigest() == digest
    assert json.loads((folders[0] / "final.manifest.json").read_text())["csv"]["rows"] == 26


def test_strict_warnings_block_publishing(copy, tmp_path):
    out = tmp_path / "final.csv"
    shared = tmp_path / "shared"
    code = finalize_dataset.main(["--data", str(copy), "--output", str(out), "--publish", str(shared), "--strict"])
    assert code == 1 and (out.with_name("final.manifest.json")).exists() and not shared.exists()


def test_finalize_stops_when_the_builder_fails(tmp_path, capsys):
    empty = tmp_path / "empty"
    (empty / "captures").mkdir(parents=True)
    out = tmp_path / "final.csv"
    assert finalize_dataset.main(["--data", str(empty), "--output", str(out)]) != 0
    assert not out.with_name("final.manifest.json").exists()
    assert "no manifest was written" in capsys.readouterr().err
