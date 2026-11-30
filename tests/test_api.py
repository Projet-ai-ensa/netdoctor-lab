import csv
import json
from pathlib import Path

from fastapi.testclient import TestClient

from api.app import app
from data.schema import FEATURE_COLUMNS

client = TestClient(app)
FIX = Path("data/fixtures")
REQ = json.loads((FIX / "api_request.json").read_text())


def test_health():
    r = client.get("/v1/health").json()
    assert r["status"] == "ok" and r["schema_version"] == "0.2"


def test_shared_fixture_roundtrip():
    """Request/response fixture is the contract shared with Chahd and the dashboard."""
    got = client.post("/v1/predict", json=REQ).json()
    expected = json.loads((FIX / "api_response.json").read_text())
    for k, v in expected.items():
        assert got[k] == v, k
    assert "model_version" in got


def test_request_fixture_covers_schema():
    assert set(REQ["features"]) == set(FEATURE_COLUMNS)


def test_windows_sample_rows_predict_expected_state():
    with (FIX / "windows_sample.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            feats = {c: (float(row[c]) if row[c] != "" else None) for c in FEATURE_COLUMNS}
            body = {"schema_version": row["schema_version"], "window_start_utc": row["window_start_utc"], "e2e_probes": float(row["e2e_probes"]), "features": feats}
            got = client.post("/v1/predict", json=body).json()
            assert got["status"] == "ok"
            assert got["state"] == row["state"], row["run_id"]
            assert (got["link_id"] or "none") == row["link_id"], row["run_id"]


def test_wrong_schema_version_rejected():
    assert client.post("/v1/predict", json={**REQ, "schema_version": "9.9"}).status_code == 422


def test_unknown_feature_and_labels_rejected():
    assert client.post("/v1/predict", json={**REQ, "features": {**REQ["features"], "bogus": 1}}).status_code == 422
    assert client.post("/v1/predict", json={**REQ, "state": "healthy"}).status_code == 422  # labels never go in


def test_missing_required_data_is_insufficient_not_a_guess():
    feats = {**REQ["features"], "r2_r3_neighbor_up": None}
    got = client.post("/v1/predict", json={**REQ, "features": feats}).json()
    assert got["status"] == "insufficient_data" and got["state"] is None
    assert "missing:r2_r3_neighbor_up" in got["reasons"]


def test_too_few_probes_is_insufficient():
    feats = REQ["features"]
    assert client.post("/v1/predict", json={**REQ, "e2e_probes": 3}).json()["status"] == "insufficient_data"


def test_bad_demo_args():
    assert client.get("/v1/demo/scenario?kind=nope").status_code == 422
    assert client.get("/v1/demo/scenario?link=nope").status_code == 422
