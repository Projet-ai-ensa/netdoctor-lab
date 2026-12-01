"""OSPF neighbor state from FRR's `show ip ospf neighbor json` (collector and offline builder must agree)."""
import importlib.util
import json
from pathlib import Path

import pytest

from telemetry import collector


def table(**neighbors):
    return {"neighbors": {rid: [{"nbrState": state, "converged": state.split("/")[0], "ifaceName": "eth2:10.0.13.1"}]
                          for rid, state in neighbors.items()}}


HEALTHY = {"neighbors": {"2.2.2.2": [{"nbrState": "Full/DR", "converged": "Full"}],
                         "3.3.3.3": [{"nbrState": "Full/DR", "converged": "Full"}]}}
R3_GONE = {"neighbors": {"2.2.2.2": [{"nbrState": "Full/DR", "converged": "Full"}]}}


def ok(value):
    return {"status": "completed", "returncode": 0, "stdout": json.dumps(value), "stderr": ""}


def test_frr_table_full_neighbors():
    assert collector._find_neighbor_state(HEALTHY, "3.3.3.3") == "FULL/DR"
    assert collector._find_neighbor_state(HEALTHY, "2.2.2.2") == "FULL/DR"


def test_neighbor_missing_from_a_non_empty_table_is_down_not_unknown():
    assert collector._find_neighbor_state(R3_GONE, "3.3.3.3") == "DOWN"
    assert collector._find_neighbor_state(R3_GONE, "2.2.2.2") == "FULL/DR"


@pytest.mark.parametrize("state", ["2-Way/DROther", "Init/DROther", "ExStart/DR", "Down/-"])
def test_other_states_are_not_full(state):
    got = collector._find_neighbor_state(table(**{"3.3.3.3": state}), "3.3.3.3")
    assert got == state.upper() and not got.startswith("FULL")


@pytest.mark.parametrize("value", [{}, {"neighbors": None}, {"error": "x"}, [], "text", None])
def test_output_without_a_neighbors_table_stays_unknown(value):
    assert collector._find_neighbor_state(value, "3.3.3.3") is None


def test_an_empty_neighbors_table_means_not_adjacent():
    """A valid table with no neighbors is DOWN, the same answer scripts/build_real_dataset.py gives offline."""
    assert collector._find_neighbor_state({"neighbors": {}}, "3.3.3.3") == "DOWN"


def test_older_generic_shape_still_works():
    assert collector._find_neighbor_state({"x": [{"neighborId": "3.3.3.3", "state": "Full"}]}, "3.3.3.3") == "FULL"


def fake_docker(tables):
    """tables: {node: command result}; docker_exec is called once per router of the link."""
    def run(node, command, timeout):
        return tables[node]
    return run


def test_neighbor_job_healthy_link_is_up(monkeypatch):
    monkeypatch.setattr(collector, "docker_exec", fake_docker({"r1": ok(HEALTHY), "r3": ok(
        {"neighbors": {"1.1.1.1": [{"nbrState": "Full/DR"}], "2.2.2.2": [{"nbrState": "Full/DR"}]}})}))
    assert collector.neighbor_job("r1_r3")["neighbor_up"] == 1


def test_neighbor_job_failed_link_is_zero_not_null(monkeypatch):
    """The regression this fixes: a dead adjacency used to give null, so the API abstained during the outage."""
    r3_gone_r1 = {"neighbors": {"2.2.2.2": [{"nbrState": "Full/DR"}]}}
    monkeypatch.setattr(collector, "docker_exec", fake_docker({"r1": ok(R3_GONE), "r3": ok(r3_gone_r1)}))
    job = collector.neighbor_job("r1_r3")
    assert job["neighbor_up"] == 0
    assert [o["state"] for o in job["observations"]] == ["DOWN", "DOWN"]


def test_neighbor_job_one_side_down_is_zero(monkeypatch):
    monkeypatch.setattr(collector, "docker_exec", fake_docker({"r1": ok(R3_GONE), "r3": ok(
        {"neighbors": {"1.1.1.1": [{"nbrState": "Full/DR"}], "2.2.2.2": [{"nbrState": "Full/DR"}]}})}))
    assert collector.neighbor_job("r1_r3")["neighbor_up"] == 0


def test_neighbor_job_command_failure_is_unknown_not_down(monkeypatch):
    failed = {"status": "timeout", "returncode": None, "stdout": "", "stderr": ""}
    monkeypatch.setattr(collector, "docker_exec", fake_docker({"r1": failed, "r3": ok(HEALTHY)}))
    assert collector.neighbor_job("r1_r3")["neighbor_up"] is None


def test_neighbor_job_invalid_json_is_unknown(monkeypatch):
    garbage = {"status": "completed", "returncode": 0, "stdout": "not json", "stderr": ""}
    monkeypatch.setattr(collector, "docker_exec", fake_docker({"r1": garbage, "r3": ok(HEALTHY)}))
    assert collector.neighbor_job("r1_r3")["neighbor_up"] is None


LITERAL_FROM_THE_LIVE_LAB = '{"neighbors": {"3.3.3.3": [{"nbrState": "Full/DR", "converged": "Full"}]}}'


def test_exact_structure_reported_from_the_live_lab():
    value = json.loads(LITERAL_FROM_THE_LIVE_LAB)
    assert collector._find_neighbor_state(value, "3.3.3.3") == "FULL/DR"
    assert collector._find_neighbor_state(value, "2.2.2.2") == "DOWN"  # not adjacent: down, never unknown


ADJACENT = {"r1": ("2.2.2.2", "3.3.3.3"), "r2": ("1.1.1.1", "3.3.3.3"), "r3": ("1.1.1.1", "2.2.2.2")}


def frr_tables(cut_r1_r3=False):
    tables = {}
    for node, ids in ADJACENT.items():
        if cut_r1_r3:
            ids = tuple(i for i in ids if not ((node == "r1" and i == "3.3.3.3") or (node == "r3" and i == "1.1.1.1")))
        tables[node] = ok({"neighbors": {i: [{"nbrState": "Full/DR", "converged": "Full"}] for i in ids}})
    return tables


def window_through_the_collector(monkeypatch, cut_r1_r3):
    """Neighbor rows from the real neighbor_job, then Saad's window builder: what the live file would hold."""
    from datetime import datetime, timedelta, timezone

    from telemetry.windows import build_window, utc_z

    start = datetime(2026, 12, 2, 9, 0, 0, tzinfo=timezone.utc)
    stamp = lambda s: utc_z(start + timedelta(seconds=s))
    monkeypatch.setattr(collector, "docker_exec", fake_docker(frr_tables(cut_r1_r3)))
    rows = [{"kind": "probe", "stream": stream, "outcome_known": True,
             "success": not (cut_r1_r3 and stream == "r1_r3"), "rtt_ms": 0.1, "timestamp_utc": stamp(s)}
            for s in range(30) for stream in ("e2e", "r1_r2", "r1_r3", "r2_r3")]
    for link in ("r1_r2", "r1_r3", "r2_r3"):
        job = collector.neighbor_job(link)
        job["timestamp_utc"] = stamp(25)
        rows.append(job)
    return build_window(rows, start, "run_test_neighbor")


def test_baseline_neighbor_values_are_all_one_and_the_api_accepts_them(monkeypatch):
    from fastapi.testclient import TestClient

    from api.app import app
    from api.contract import FeatureWindow

    window = window_through_the_collector(monkeypatch, cut_r1_r3=False)
    assert [window["features"][f"{l}_neighbor_up"] for l in ("r1_r2", "r1_r3", "r2_r3")] == [1, 1, 1]
    FeatureWindow.model_validate(window)  # the exact request contract the live endpoint enforces
    reply = TestClient(app).post("/v1/predict", json=window).json()
    assert reply["status"] == "ok" and reply["reasons"] == []
    assert not [g for g in reply["data_gaps"] if g.endswith("neighbor_up")]


def test_failed_link_gives_zero_not_null_and_the_api_does_not_abstain(monkeypatch):
    from fastapi.testclient import TestClient

    from api.app import app
    from api.contract import FeatureWindow

    window = window_through_the_collector(monkeypatch, cut_r1_r3=True)
    f = window["features"]
    assert (f["r1_r2_neighbor_up"], f["r1_r3_neighbor_up"], f["r2_r3_neighbor_up"]) == (1, 0, 1)
    FeatureWindow.model_validate(window)
    reply = TestClient(app).post("/v1/predict", json=window).json()
    # before the fix r1_r3_neighbor_up was null here and the API answered insufficient_data
    assert reply["status"] == "ok" and not [r for r in reply["reasons"] if r.startswith("missing:")]


def offline_builder():
    spec = importlib.util.spec_from_file_location(
        "build_real_dataset", Path(__file__).resolve().parent.parent / "scripts" / "build_real_dataset.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("value", [HEALTHY, R3_GONE, {"neighbors": {}}, {}, {"neighbors": None}, table(**{"3.3.3.3": "2-Way/DROther"}), table(**{"3.3.3.3": "Init/DROther"})])
def test_collector_and_offline_builder_agree(value):
    """scripts/build_real_dataset.py recomputes neighbor_up from raw output: both must reach the same answer."""
    builder = offline_builder()
    live = collector._find_neighbor_state(value, "3.3.3.3")
    offline = builder.neighbor_state(ok(value), "3.3.3.3")
    assert live == offline
