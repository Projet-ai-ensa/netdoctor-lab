"""A downed link has unknown loss: that is evidence, not a gap (found in the real session 01 data)."""
import csv
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import demo
from api.app import app
from api.model import RuleModel, insufficient_reasons, missing_required
from data.schema import FEATURE_COLUMNS

REAL = Path("data/real/windows_0.2.csv")
client = TestClient(app)


def base():
    return {"e2e_loss_pct": 0.0, "r1_r2_loss_pct": 0.0, "r1_r2_neighbor_up": 1, "r1_r3_loss_pct": 0.0,
            "r1_r3_neighbor_up": 1, "r2_r3_loss_pct": 0.0, "r2_r3_neighbor_up": 1}


def test_complete_window_has_no_gap():
    assert missing_required(base()) == []


def test_unknown_loss_on_a_link_whose_neighbor_is_down_is_not_a_gap():
    f = {**base(), "r1_r3_loss_pct": None, "r1_r3_neighbor_up": 0}
    assert missing_required(f) == []
    assert insufficient_reasons(f, 30) == []


def test_unknown_loss_with_the_neighbor_up_is_still_a_gap():
    assert missing_required({**base(), "r1_r3_loss_pct": None}) == ["r1_r3_loss_pct"]


def test_unknown_neighbor_state_is_always_a_gap():
    assert missing_required({**base(), "r2_r3_neighbor_up": None}) == ["r2_r3_neighbor_up"]
    both = {**base(), "r2_r3_loss_pct": None, "r2_r3_neighbor_up": None}
    assert missing_required(both) == ["r2_r3_loss_pct", "r2_r3_neighbor_up"]


def test_end_to_end_loss_is_always_required():
    assert missing_required({**base(), "e2e_loss_pct": None}) == ["e2e_loss_pct"]


def test_a_down_neighbor_does_not_excuse_other_links():
    f = {**base(), "r1_r3_loss_pct": None, "r1_r3_neighbor_up": 0, "r1_r2_loss_pct": None}
    assert missing_required(f) == ["r1_r2_loss_pct"]


def test_rule_baseline_handles_unknown_loss_on_the_downed_link():
    f = {**base(), "r1_r3_loss_pct": None, "r1_r3_neighbor_up": 0}
    assert RuleModel().predict(f)[:2] == ("link_down", "r1_r3")


def test_the_api_answers_instead_of_abstaining_when_the_downed_link_has_unknown_loss():
    window = demo.scenario("link_down", "r1_r3")["windows"][4]
    window["features"]["r1_r3_loss_pct"] = None  # what the collector writes for a downed interface
    body = {k: window[k] for k in ("schema_version", "window_start_utc", "run_id", "e2e_probes", "features")}
    got = client.post("/v1/predict", json=body).json()
    assert got["status"] == "ok" and got["reasons"] == []
    assert "r1_r3_loss_pct" in got["data_gaps"]  # the gap stays visible


def real_rows():
    with REAL.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def features_of(row):
    return {c: (float(row[c]) if row[c] != "" else None) for c in FEATURE_COLUMNS}


@pytest.mark.skipif(not REAL.exists(), reason="real session data not in this checkout")
def test_no_window_of_the_real_session_is_abstained_on():
    rows = real_rows()
    assert len(rows) > 50
    for row in rows:
        assert insufficient_reasons(features_of(row), float(row["e2e_probes"])) == [], row["window_start_utc"]


@pytest.mark.skipif(not REAL.exists(), reason="real session data not in this checkout")
def test_every_real_outage_window_reaches_the_model_through_the_api():
    """Before the fix all 21 real outage windows came back insufficient_data."""
    outages = [r for r in real_rows() if r["state"] == "link_down"]
    assert len(outages) == 21
    for row in outages:
        body = {"schema_version": "0.2", "window_start_utc": row["window_start_utc"], "run_id": "real_check",
                "e2e_probes": float(row["e2e_probes"]), "features": features_of(row)}
        got = client.post("/v1/predict", json=body).json()
        assert got["status"] == "ok", (row["window_start_utc"], got["reasons"])


@pytest.mark.skipif(not REAL.exists(), reason="real session data not in this checkout")
def test_rule_baseline_on_the_real_session():
    """A fixed rule, written before this data existed: a baseline for Chahd's evaluation, not a result."""
    model, right, by_class = RuleModel(), 0, {}
    rows = real_rows()
    for row in rows:
        state, link, _ = model.predict(features_of(row))
        good = state == row["state"] and (link or "none") == row["link_id"]
        right += good
        by_class.setdefault(row["state"], []).append(good)
    assert all(by_class["healthy"]) and all(by_class["link_down"])  # OSPF state and loss are unambiguous
    assert right >= len(rows) - 2  # the only misses are loss windows below the 2 % threshold
