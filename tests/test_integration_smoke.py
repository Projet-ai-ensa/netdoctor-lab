"""Smoke test: lab event -> feature windows -> API -> diagnosis, then recovery.

Windows come from the deterministic synthetic scenario (api/demo.py) until live telemetry
is wired in. Labels ('truth') are never sent to the API.
"""
import pytest
from fastapi.testclient import TestClient

from api.app import app

client = TestClient(app)


def run(kind, link):
    sc = client.get(f"/v1/demo/scenario?kind={kind}&link={link}").json()
    out = []
    for w in sc["windows"]:
        body = {k: w[k] for k in ("schema_version", "window_start_utc", "run_id", "e2e_probes", "features")}
        out.append((w["truth"], client.post("/v1/predict", json=body).json()))
    return out


@pytest.mark.parametrize("kind", ["link_down", "packet_loss"])
@pytest.mark.parametrize("link", ["r1_r2", "r1_r3", "r2_r3"])
def test_event_and_recovery(kind, link):
    results = run(kind, link)
    for truth, p in results:
        assert p["status"] == "ok"
        if truth["phase"] == "fault":
            assert p["state"] == kind and p["link_id"] == link
        else:  # healthy before the event and after recovery
            assert p["state"] == "healthy" and p["link_id"] is None
    phases = [t["phase"] for t, _ in results]
    assert phases[0] == "healthy" and "fault" in phases and phases[-1] == "recovery"


def test_dashboard_is_served():
    r = client.get("/")
    assert r.status_code == 200 and "NetDoctor" in r.text
