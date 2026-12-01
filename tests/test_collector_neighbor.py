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


@pytest.mark.parametrize("value", [{}, {"neighbors": {}}, {"neighbors": None}, {"error": "x"}, [], "text", None])
def test_empty_or_unrecognized_output_stays_unknown(value):
    assert collector._find_neighbor_state(value, "3.3.3.3") is None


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


def offline_builder():
    spec = importlib.util.spec_from_file_location(
        "build_real_dataset", Path(__file__).resolve().parent.parent / "scripts" / "build_real_dataset.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("value", [HEALTHY, R3_GONE, table(**{"3.3.3.3": "2-Way/DROther"}), table(**{"3.3.3.3": "Init/DROther"})])
def test_collector_and_offline_builder_agree(value):
    """scripts/build_real_dataset.py recomputes neighbor_up from raw output: both must reach the same answer."""
    builder = offline_builder()
    live = collector._find_neighbor_state(value, "3.3.3.3")
    offline = builder.neighbor_state(ok(value), "3.3.3.3")
    assert live == offline
