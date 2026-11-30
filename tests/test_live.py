"""Live source and recordings: read-only, validated, no fabricated state."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api.app as app_mod
from api import live

client = TestClient(app_mod.app)
SAMPLE = Path("data/fixtures/live_window_sample.jsonl").read_text()
LINES = SAMPLE.strip().split("\n")


def utc(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def write(tmp_path, text, name="live.jsonl"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_not_configured_is_unavailable():
    r = live.latest(None)
    assert r["status"] == "unavailable" and r["window"] is None


def test_missing_file_is_waiting(tmp_path):
    assert live.latest(tmp_path / "nope.jsonl")["status"] == "waiting"


def test_empty_file_and_partial_only_are_waiting(tmp_path):
    assert live.latest(write(tmp_path, ""))["status"] == "waiting"
    assert live.latest(write(tmp_path, LINES[0]))["status"] == "waiting"  # no newline yet


def test_fresh_window_is_ok_and_stale_after_20s(tmp_path):
    p = write(tmp_path, SAMPLE)  # newest window starts 09:01:20, ends 09:01:50
    ok = live.latest(p, now=utc("2026-12-02T09:02:05Z"))
    assert ok["status"] == "ok" and ok["last_window_utc"] == "2026-12-02T09:01:20Z" and ok["age_s"] == 15.0
    stale = live.latest(p, now=utc("2026-12-02T09:02:11Z"))
    assert stale["status"] == "stale" and stale["window"] is not None  # last timestamp stays visible


def test_window_ending_in_the_future_is_unavailable(tmp_path):
    p = write(tmp_path, SAMPLE)  # newest window ends 09:01:50
    assert live.latest(p, now=utc("2026-12-02T09:01:46Z"))["status"] == "ok"  # 4 s early: within tolerated skew
    r = live.latest(p, now=utc("2026-12-02T09:01:30Z"))  # 20 s early
    assert r["status"] == "unavailable" and "future" in r["reasons"][0]


def test_partial_trailing_line_is_ignored(tmp_path):
    p = write(tmp_path, "\n".join(LINES[:2]) + "\n" + LINES[2][:40])
    r = live.latest(p, now=utc("2026-12-02T09:01:45Z"))
    assert r["last_window_utc"] == "2026-12-02T09:01:10Z"


def test_corrupt_completed_line_is_unavailable_not_fabricated(tmp_path):
    p = write(tmp_path, "\n".join(LINES[:2]) + "\n{not json}\n")
    r = live.latest(p, now=utc("2026-12-02T09:01:45Z"))
    assert r["status"] == "unavailable" and r["window"] is None


def test_label_field_in_live_line_is_unavailable(tmp_path):
    d = json.loads(LINES[0])
    d["truth"] = "link_down"
    r = live.latest(write(tmp_path, json.dumps(d) + "\n"), now=utc("2026-12-02T09:01:45Z"))
    assert r["status"] == "unavailable"


def test_duplicate_or_decreasing_timestamps_are_unavailable(tmp_path):
    r = live.latest(write(tmp_path, LINES[1] + "\n" + LINES[1] + "\n"), now=utc("2026-12-02T09:01:45Z"))
    assert r["status"] == "unavailable"
    r = live.latest(write(tmp_path, LINES[1] + "\n" + LINES[0] + "\n"), now=utc("2026-12-02T09:01:45Z"))
    assert r["status"] == "unavailable"


def test_new_run_resets_the_check(tmp_path):
    """After a rotation to another run_id, only the newest run's windows are considered."""
    other = json.loads(LINES[0])
    other["run_id"] = "fixture_run_002"
    other["window_start_utc"] = "2026-12-02T10:00:00Z"
    p = write(tmp_path, SAMPLE + json.dumps(other) + "\n")
    r = live.latest(p, now=utc("2026-12-02T10:00:40Z"))
    assert r["status"] == "ok" and r["run_id"] == "fixture_run_002"


def test_endpoint_uses_startup_path_only(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "now_utc", lambda: utc("2026-12-02T09:02:00Z"))
    p = write(tmp_path, SAMPLE)
    monkeypatch.setattr(app_mod, "LIVE_PATH", p)
    got = client.get("/v1/live/latest", params={"path": "C:/Windows/win.ini"}).json()
    assert got["mode"] == "live" and got["status"] in ("ok", "stale")  # query path is ignored
    # and the returned window is a valid prediction request
    assert client.post("/v1/predict", json=got["window"]).status_code == 200


def test_live_window_has_no_label_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "now_utc", lambda: utc("2026-12-02T09:02:00Z"))
    monkeypatch.setattr(app_mod, "LIVE_PATH", write(tmp_path, SAMPLE))
    w = client.get("/v1/live/latest").json()["window"]
    assert set(w) <= {"schema_version", "window_start_utc", "run_id", "e2e_probes", "features"}


def test_recordings_list_and_load(tmp_path, monkeypatch):
    write(tmp_path, SAMPLE, "capture_a.jsonl")
    (tmp_path / "notes.txt").write_text("x")
    monkeypatch.setattr(app_mod, "RECORDINGS_DIR", tmp_path)
    assert client.get("/v1/recordings").json() == {"recordings": ["capture_a.jsonl"]}
    r = client.get("/v1/recordings/capture_a.jsonl").json()
    assert r["mode"] == "recorded" and len(r["windows"]) == 3
    assert r["windows"][0]["window_start_utc"] == "2026-12-02T09:01:00Z"  # as captured


@pytest.mark.parametrize("name", ["..%2Fsecret.jsonl", "notes.txt", "missing.jsonl", "..%5Cx.jsonl"])
def test_recordings_reject_unlisted_names(tmp_path, monkeypatch, name):
    write(tmp_path, SAMPLE, "capture_a.jsonl")
    monkeypatch.setattr(app_mod, "RECORDINGS_DIR", tmp_path)
    assert client.get("/v1/recordings/" + name).status_code in (404, 422)


def test_no_recordings_configured(monkeypatch):
    monkeypatch.setattr(app_mod, "RECORDINGS_DIR", None)
    assert client.get("/v1/recordings").json() == {"recordings": []}


def test_service_has_no_write_or_control_routes():
    for route in app_mod.app.routes:
        methods = getattr(route, "methods", None) or set()
        if route.path != "/v1/predict":
            assert methods <= {"GET", "HEAD"}, route.path  # predict only computes, never writes
