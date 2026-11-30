"""The API must give the same answer as Chahd's standalone predictor (Gate G5 parity).

A small bundle is trained here with Chahd's own `ml.models.fit` on deterministic synthetic
windows, for each model kind, then saved in the same bundle format as `ml/save_model.py`.
The API loads it through `api.model.load_model` (the same path as a server start) and is
compared with `ml/predict.diagnose` and with the model's own probabilities.

This proves the API adds no behavior of its own beyond its input checks. It says nothing about
accuracy on real traffic. When Chahd ships a release bundle with golden windows, point the
same comparison at them.
"""
import copy
import csv
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
joblib = pytest.importorskip("joblib")
pytest.importorskip("sklearn")

from fastapi.testclient import TestClient  # noqa: E402

import api.app as app_mod  # noqa: E402
from api import demo  # noqa: E402
from api.model import REQUIRED_FEATURES, load_model  # noqa: E402
from data.schema import FEATURE_COLUMNS, LINKS, SCHEMA_VERSION  # noqa: E402

ML_DIR = Path(__file__).resolve().parent.parent / "ml"
KINDS = ["logistic_regression", "random_forest", "boosting"]


@pytest.fixture(scope="module")
def ml_modules():
    """Import Chahd's scripts the way she runs them (bare module names from the ml folder)."""
    sys.path.insert(0, str(ML_DIR))
    try:
        import load_data  # noqa: F401
        import models
        import predict
    finally:
        sys.path.remove(str(ML_DIR))
    assert list(load_data.FEATURES) == FEATURE_COLUMNS, "ml/load_data.py FEATURES must equal data/schema.py FEATURE_COLUMNS"
    return load_data, models, predict


def noisy(features, rng):
    out = {}
    for name, value in features.items():
        if value is None or name.endswith("neighbor_up"):
            out[name] = value
        elif name.endswith("loss_pct"):
            out[name] = float(np.clip(value + rng.normal(0, 0.5), 0, 100))
        else:
            out[name] = float(max(0.0, value * (1 + rng.normal(0, 0.05))))
    return out


def training_frame(rng):
    rows = []
    cases = [("healthy", "none")] + [(k, l) for k in ("packet_loss", "link_down") for l in LINKS]
    for state, link in cases:
        for _ in range(25):
            base = demo._healthy() if state == "healthy" else demo._fault(state, link)
            rows.append({**noisy(base, rng), "state": state, "link_id": link})
    return pd.DataFrame(rows)


@pytest.fixture(scope="module", params=KINDS)
def trained(request, ml_modules, tmp_path_factory):
    load_data, models, predict = ml_modules
    rng = np.random.default_rng(7)
    frame = training_frame(rng)
    bundle = {"models": models.fit(frame, request.param), "features": load_data.FEATURES,
              "schema_version": SCHEMA_VERSION, "model_version": f"parity-{request.param}"}
    path = tmp_path_factory.mktemp("bundle") / "bundle.joblib"
    joblib.dump(bundle, path)
    mp = pytest.MonkeyPatch()
    mp.setenv("NETDOCTOR_MODEL_PATH", str(path))
    try:
        model = load_model()
    finally:
        mp.undo()
    assert model.provenance["kind"] == "trained_bundle"
    return bundle, model, predict


def comparison_windows():
    rng = np.random.default_rng(11)
    windows = []
    for kind in ("link_down", "packet_loss"):
        for link in LINKS:
            for w in demo.scenario(kind, link)["windows"]:
                windows.append(w)
                windows.append({**w, "features": noisy(w["features"], rng)})
    with Path("data/fixtures/windows_sample.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            feats = {c: (float(row[c]) if row[c] != "" else None) for c in FEATURE_COLUMNS}
            windows.append({"schema_version": row["schema_version"], "window_start_utc": row["window_start_utc"],
                            "run_id": row["run_id"], "e2e_probes": float(row["e2e_probes"]), "features": feats})
    return [w for w in windows if all(w["features"].get(f) is not None for f in REQUIRED_FEATURES)]


def request_body(w):
    return {k: w[k] for k in ("schema_version", "window_start_utc", "run_id", "e2e_probes", "features")}


def expected_score(bundle, features):
    state_model, link_model = bundle["models"]
    table = pd.DataFrame([features])[bundle["features"]].astype(float)
    p = state_model.predict_proba(table)[0]
    score = float(p.max())
    if str(state_model.classes_[p.argmax()]) != "healthy":
        score *= float(link_model.predict_proba(table)[0].max())
    return score


def test_api_matches_standalone_predictor(trained, monkeypatch):
    bundle, model, predict = trained
    monkeypatch.setattr(app_mod, "model", model)
    client = TestClient(app_mod.app)
    windows = comparison_windows()
    assert len(windows) > 60
    for w in windows:
        body = request_body(w)
        got = client.post("/v1/predict", json=body).json()
        flat = {"schema_version": body["schema_version"], "e2e_probes": body["e2e_probes"], **body["features"]}
        want = predict.diagnose(flat, bundle)
        assert got["status"] == want["status"] == "ok"
        assert got["state"] == want["state"], body["window_start_utc"]
        assert (got["link_id"] or "none") == want["link_id"], body["window_start_utc"]
        assert got["model_version"] == want["model_version"] == bundle["model_version"]
        assert got["confidence"] == pytest.approx(expected_score(bundle, body["features"]), abs=1e-9)


def test_both_abstain_below_the_probe_minimum(trained, monkeypatch):
    bundle, model, predict = trained
    monkeypatch.setattr(app_mod, "model", model)
    client = TestClient(app_mod.app)
    body = request_body(demo.scenario("link_down", "r1_r3")["windows"][4])
    for probes, expected in ((19, "insufficient_data"), (20, "ok")):
        got = client.post("/v1/predict", json={**body, "e2e_probes": probes}).json()
        flat = {"schema_version": SCHEMA_VERSION, "e2e_probes": probes, **body["features"]}
        assert got["status"] == predict.diagnose(flat, bundle)["status"] == expected


def test_api_is_stricter_than_the_standalone_predictor_on_missing_required_data(trained, monkeypatch):
    """Intended difference: the API abstains on a missing required feature, `diagnose` would impute."""
    _, model, _ = trained
    monkeypatch.setattr(app_mod, "model", model)
    body = copy.deepcopy(request_body(demo.scenario("link_down", "r1_r3")["windows"][4]))
    body["features"]["r2_r3_neighbor_up"] = None
    got = TestClient(app_mod.app).post("/v1/predict", json=body).json()
    assert got["status"] == "insufficient_data" and got["state"] is None
