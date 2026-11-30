"""Input hardening and model provenance (Gate G5)."""
import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import model as model_mod
from api.app import app

client = TestClient(app)
REQ = json.loads(Path("data/fixtures/api_request.json").read_text())


def post(**over):
    body = copy.deepcopy(REQ)
    for k, v in over.items():
        if k == "features":
            body["features"].update(v)
        else:
            body[k] = v
    return client.post("/v1/predict", json=body)


def test_response_has_full_contract_keys():
    got = post().json()
    for key in ("api_version", "schema_version", "model_version", "model_kind", "window_start_utc",
                "status", "state", "link_id", "confidence", "data_gaps", "reasons"):
        assert key in got


@pytest.mark.parametrize("bad", ["2026-11-28 11:00:00", "2026-11-28T11:00:00+00:00",
                                 "2026-11-28T11:00:00.5Z", "2026-13-28T11:00:00Z", "yesterday", ""])
def test_bad_utc_rejected(bad):
    assert post(window_start_utc=bad).status_code == 422


@pytest.mark.parametrize("feat,value", [("r1_r3_loss_pct", -1), ("r1_r3_loss_pct", 100.5),
                                        ("e2e_rtt_ms", -0.1), ("r1_r3_neighbor_up", 2),
                                        ("throughput_mbps", 1e9)])
def test_out_of_range_rejected(feat, value):
    assert post(features={feat: value}).status_code == 422


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_rejected(token):
    raw = json.dumps(REQ).replace('"e2e_loss_pct": 63.3', f'"e2e_loss_pct": {token}')
    assert token in raw
    r = client.post("/v1/predict", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 422


@pytest.mark.parametrize("field", ["phase", "truth", "severity", "state", "link_id", "scenario_id"])
def test_label_and_scenario_fields_rejected_top_level(field):
    assert post(**{field: "x"}).status_code == 422


def test_label_fields_rejected_inside_features():
    assert post(features={"phase": 1}).status_code == 422
    assert post(features={"e2e_probes": 30}).status_code == 422  # quality field is not a feature


def test_bad_run_id_rejected():
    assert post(run_id="../etc/passwd").status_code == 422


def test_probe_boundary_19_abstains_20_predicts():
    low = post(e2e_probes=19).json()
    assert low["status"] == "insufficient_data" and low["state"] is None and low["confidence"] is None
    assert any(r.startswith("too_few_probes") for r in low["reasons"])
    ok = post(e2e_probes=20).json()
    assert ok["status"] == "ok" and ok["state"] is not None


def test_missing_required_feature_reports_exact_reason():
    got = post(features={"r1_r2_loss_pct": None}).json()
    assert got["status"] == "insufficient_data" and "missing:r1_r2_loss_pct" in got["reasons"]


def test_health_shows_provenance():
    h = client.get("/v1/health").json()
    assert h["model_kind"] in ("trained_bundle", "rule_baseline")
    assert h["provenance"]["kind"] == h["model_kind"]
    if h["model_kind"] == "rule_baseline":
        assert h["model_version"] == "rule-baseline-0.1" and "reason" in h["provenance"]
    else:
        assert len(h["provenance"]["bundle_sha256"]) == 64


def test_default_path_without_bundle_falls_back_and_says_so(monkeypatch, tmp_path):
    monkeypatch.delenv("NETDOCTOR_MODEL_PATH", raising=False)
    monkeypatch.setattr(model_mod, "DEFAULT_MODEL_PATH", str(tmp_path / "missing.joblib"))
    m = model_mod.load_model()
    assert m.version == "rule-baseline-0.1" and m.provenance["kind"] == "rule_baseline"


def test_explicit_missing_bundle_fails_loudly(monkeypatch, tmp_path):
    monkeypatch.setenv("NETDOCTOR_MODEL_PATH", str(tmp_path / "missing.joblib"))
    with pytest.raises(Exception):
        model_mod.load_model()


def test_explicit_wrong_bundle_fails_loudly(monkeypatch, tmp_path):
    bad = tmp_path / "bad.joblib"
    bad.write_bytes(b"not a bundle")
    monkeypatch.setenv("NETDOCTOR_MODEL_PATH", str(bad))
    with pytest.raises(Exception):
        model_mod.load_model()
