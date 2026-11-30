"""The window-file checker and the evidence-pack tool."""
import hashlib
import json
from pathlib import Path

import pytest

from scripts import check_windows, evidence_pack

SAMPLE = Path("data/fixtures/live_window_sample.jsonl")
LINES = SAMPLE.read_text(encoding="utf-8").strip().split("\n")


def write(tmp_path, text, name="w.jsonl"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_checker_accepts_the_sample(capsys):
    assert check_windows.main([str(SAMPLE)]) == 0
    assert "[ok]" in capsys.readouterr().out


def test_checker_reports_every_problem_on_a_line(tmp_path, capsys):
    bad = json.loads(LINES[0])
    bad["phase"] = "steady"
    bad["features"]["r1_r3_loss_pct"] = 150
    bad["features"]["bogus"] = 1
    bad["window_start_utc"] = "2026-12-02 09:01:00"
    code = check_windows.main([str(write(tmp_path, json.dumps(bad) + "\n"))])
    out = capsys.readouterr().out
    assert code == 1 and "[FAIL]" in out
    for expected in ("phase", "r1_r3_loss_pct", "unknown features", "window_start_utc"):
        assert expected in out


def test_checker_run_level_rules(tmp_path, capsys):
    two_runs = json.loads(LINES[1])
    two_runs["run_id"] = "other_run"
    assert check_windows.main([str(write(tmp_path, LINES[0] + "\n" + json.dumps(two_runs) + "\n", "a.jsonl"))]) == 1
    assert "exactly one run_id" in capsys.readouterr().out
    assert check_windows.main(["--live", str(write(tmp_path, LINES[0] + "\n" + json.dumps(two_runs) + "\n", "b.jsonl"))]) in (0, 1)
    assert check_windows.main([str(write(tmp_path, LINES[1] + "\n" + LINES[0] + "\n", "c.jsonl"))]) == 1
    assert "strictly increase" in capsys.readouterr().out
    no_run = json.loads(LINES[0])
    del no_run["run_id"]
    assert check_windows.main([str(write(tmp_path, json.dumps(no_run) + "\n", "d.jsonl"))]) == 1
    assert "run_id is required" in capsys.readouterr().out


def test_checker_warns_on_partial_line_and_low_probes(tmp_path, capsys):
    low = json.loads(LINES[0])
    low["e2e_probes"] = 5
    p = write(tmp_path, json.dumps(low) + "\n" + LINES[1][:30])
    assert check_windows.main([str(p)]) == 0  # warnings do not fail the file
    out = capsys.readouterr().out
    assert "partial write" in out and "abstain" in out


def test_checker_folder_and_usage_errors(tmp_path, capsys):
    write(tmp_path, LINES[0] + "\n", "ok.jsonl")
    write(tmp_path, "{broken}\n", "bad.jsonl")
    assert check_windows.main([str(tmp_path)]) == 1
    assert "1 of 2 file(s) passed" in capsys.readouterr().out
    assert check_windows.main([str(tmp_path / "missing.jsonl")]) == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert check_windows.main([str(empty)]) == 2


def test_evidence_pack_contents_and_checksums(tmp_path):
    out = tmp_path / "pack"
    result = evidence_pack.build_pack(SAMPLE, out, note="unit test")
    assert result["windows"] == 3 and result["errors"] == 0
    assert {p.name for p in out.iterdir()} == {"input.jsonl", "requests.jsonl", "responses.jsonl",
                                               "health.json", "summary.md", "SHA256SUMS"}
    requests = [json.loads(line) for line in (out / "requests.jsonl").read_text().splitlines()]
    responses = [json.loads(line) for line in (out / "responses.jsonl").read_text().splitlines()]
    assert len(requests) == len(responses) == 3
    assert all(set(r) == {"schema_version", "window_start_utc", "run_id", "e2e_probes", "features"} for r in requests)
    assert all(r["http_status"] == 200 and "model_version" in r for r in responses)
    assert json.loads((out / "health.json").read_text())["model_kind"] in ("trained_bundle", "rule_baseline")
    summary = (out / "summary.md").read_text()
    assert "does not show" in summary and "unit test" in summary and "fixture_run_001" in summary
    for line in (out / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    assert (out / "input.jsonl").read_bytes() == SAMPLE.read_bytes()


def test_evidence_pack_refuses_overwrite_and_invalid_input(tmp_path, capsys):
    out = tmp_path / "pack"
    assert evidence_pack.main([str(SAMPLE), "--out", str(out)]) == 0
    assert evidence_pack.main([str(SAMPLE), "--out", str(out)]) == 2  # non-empty folder
    bad = write(tmp_path, "{broken}\n", "bad.jsonl")
    assert evidence_pack.main([str(bad), "--out", str(tmp_path / "pack2")]) == 1
    assert "check_windows.py" in capsys.readouterr().err
    assert not (tmp_path / "pack2").exists() or not any((tmp_path / "pack2").iterdir())
