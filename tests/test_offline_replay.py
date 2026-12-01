"""The offline replay: one HTML file with recorded windows and the API's precomputed answers."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api.app as app_mod
from api import demo
from scripts import offline_replay


def write_recording(folder: Path, name: str, kind: str, link: str):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / name).open("w", encoding="utf-8") as f:
        for w in demo.scenario(kind, link)["windows"]:
            f.write(json.dumps({"schema_version": "0.2", "window_start_utc": w["window_start_utc"], "run_id": name[:-6],
                                "e2e_probes": w["e2e_probes"], "features": w["features"]}) + "\n")


@pytest.fixture
def recordings(tmp_path):
    folder = tmp_path / "rec"
    write_recording(folder, "run_a.jsonl", "link_down", "r1_r3")
    write_recording(folder, "run_b.jsonl", "packet_loss", "r2_r3")
    return folder


def embedded(page: str) -> dict:
    start = page.index(offline_replay.DATA_START) + len(offline_replay.DATA_START)
    return json.loads(page[start:page.index(offline_replay.DATA_END)])


def test_the_embedded_answers_are_exactly_the_apis_answers(recordings):
    page = offline_replay.render(offline_replay.build_data(recordings))
    data = embedded(page)
    client = TestClient(app_mod.app)
    assert set(data["recordings"]) == {"run_a.jsonl", "run_b.jsonl"}
    assert len(data["replies"]) == 20
    for name, windows in data["recordings"].items():
        for w in windows:
            body = {k: w[k] for k in ("schema_version", "window_start_utc", "run_id", "e2e_probes", "features")}
            assert data["replies"][f"{w['run_id']}|{w['window_start_utc']}"] == client.post("/v1/predict", json=body).json()


def test_the_page_is_self_contained_and_says_it_is_a_replay(recordings):
    page = offline_replay.render(offline_replay.build_data(recordings))
    urls = set(re.findall(r"https?://[^\s'\"<>)]+", page))
    assert urls <= {"http://www.w3.org/2000/svg"}  # the SVG namespace, not a request
    assert "OFFLINE REPLAY" in page and "<title>NetDoctor Lab · OFFLINE REPLAY</title>" in page
    assert "does not contact the API, the model or the lab, and shows nothing live" in page
    assert "#tab-live,#tab-synthetic{display:none}" in page
    assert page.index("window.fetch") < page.index("const SVGNS")  # the shim is installed before the dashboard runs
    assert page.count("window.__OFFLINE__=") == 1


def test_the_banner_names_the_model_and_warns_when_it_is_not_a_trained_one(recordings, monkeypatch):
    monkeypatch.delenv("NETDOCTOR_MODEL_PATH", raising=False)
    monkeypatch.setattr(app_mod, "model", __import__("api.model", fromlist=["x"]).RuleModel())
    app_mod.model.provenance = {"kind": "rule_baseline", "source": "fallback", "reason": "test"}
    page = offline_replay.render(offline_replay.build_data(recordings))
    assert "rule_baseline rule-baseline-0.1 (NOT a trained model)" in page


def test_embedded_data_cannot_break_out_of_the_script():
    hostile = {"x": "</script><!-- <script>alert(1)</script> & more"}
    out = offline_replay.safe_json(hostile)
    assert "<" not in out and ">" not in out and "&" not in out
    assert json.loads(out) == hostile


def test_it_never_invents_answers(recordings):
    """The shim can only return embedded answers: a window without one is not in the table."""
    data = offline_replay.build_data(recordings)
    assert "run_a|1999-01-01T00:00:00Z" not in data["replies"]
    assert all(r["status"] in ("ok", "insufficient_data") for r in data["replies"].values())


def test_cli_writes_a_file_and_refuses_to_overwrite(recordings, tmp_path, capsys):
    out = tmp_path / "out" / "replay.html"
    assert offline_replay.main(["--recordings", str(recordings), "--out", str(out)]) == 0
    assert out.exists() and "2 recording(s), 20 window(s)" in capsys.readouterr().out
    assert offline_replay.main(["--recordings", str(recordings), "--out", str(out)]) == 2
    assert "already exists" in capsys.readouterr().err


def test_cli_rejects_bad_inputs(recordings, tmp_path, capsys):
    assert offline_replay.main(["--recordings", str(tmp_path / "missing"), "--out", str(tmp_path / "a.html")]) == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert offline_replay.main(["--recordings", str(empty), "--out", str(tmp_path / "b.html")]) == 2
    (recordings / "bad.jsonl").write_text("{not json}\n")
    assert offline_replay.main(["--recordings", str(recordings), "--out", str(tmp_path / "c.html")]) == 2
    assert not (tmp_path / "c.html").exists()
    assert "cannot build the offline replay" in capsys.readouterr().err


def test_a_recording_with_two_runs_is_refused(tmp_path, capsys):
    folder = tmp_path / "rec"
    write_recording(folder, "r.jsonl", "link_down", "r1_r3")
    lines = (folder / "r.jsonl").read_text().splitlines()
    lines[2] = lines[2].replace('"run_id": "r"', '"run_id": "other"')
    (folder / "r.jsonl").write_text("\n".join(lines) + "\n")
    assert offline_replay.main(["--recordings", str(folder), "--out", str(tmp_path / "x.html")]) == 2
