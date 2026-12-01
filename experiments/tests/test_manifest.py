import json
from types import SimpleNamespace
from subprocess import CompletedProcess, TimeoutExpired

import pytest
import yaml
from jsonschema import Draft202012Validator

from experiments.runner import local_lab
from experiments.runner.dataset import is_eligible_for_dataset
from experiments.runner.manifest import SCHEMA_PATH, build_manifest, validate_manifest

TIME = "2026-11-30T12:00:00Z"


def test_manifest_schema_and_legacy_modes():
    Draft202012Validator.check_schema(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
    for mode in ("simulated", "dry-run", "mock"):
        manifest = build_manifest(
            {
                "status": "accepted",
                "restored_at": "2026-11-30T23:00:00.000Z",
            },
            {
                "run_id": "run",
                "session_id": "session",
                "topology_revision": "revision",
                "scenario_id": "healthy",
                "fault_type": "none",
                "mode": mode,
            },
        )
        assert validate_manifest(manifest)
        assert not is_eligible_for_dataset(manifest)


def test_allowlist_matches_router_links():
    topology = yaml.safe_load((local_lab.ROOT / "lab/topology.clab.yml").read_text(encoding="utf-8"))
    for link, (router, iface) in local_lab.ENDPOINTS.items():
        endpoints, = [
            edge["endpoints"] for edge in topology["topology"]["links"]
            if {item.split(":")[0] for item in edge["endpoints"]} == set(link.split("_"))
        ]
        assert f"{router}:{iface}" in endpoints


@pytest.mark.parametrize("network_mode", ["host", "none", "container:other"])
def test_router_rejects_nonprivate_namespace(monkeypatch, network_mode):
    inspect = [{
        "Name": "/clab-netdoctor-r1",
        "Id": "router-id",
        "Config": {"Labels": {"containerlab": "netdoctor", "clab-node-name": "r1"}},
        "HostConfig": {"NetworkMode": network_mode},
        "State": {"Running": True},
    }]
    monkeypatch.setattr(local_lab, "local_command", lambda *args: CompletedProcess(
        args, 0, json.dumps(inspect), "",
    ))
    with pytest.raises(RuntimeError, match="private network namespace"):
        local_lab.router_id("r1")


@pytest.mark.parametrize(("phases", "rc", "baseline_codes", "expected"), [
    (("injection_attempted", "fault_verified", "hold_completed", "restore_started", "restored"),
     0, (0, 1, 0), "accepted"),
    (("injection_attempted", "restore_started", "restored"), 1, (0, 0), "rejected_injection_failed"),
    (("injection_attempted", "fault_verified", "restore_started"), 3, (0,), "rejected_no_recovery"),
    (("injection_attempted", "fault_verified", "hold_completed", "restore_started", "restored"),
     0, (0, 1, 1, 1, 1, 1), "rejected_no_recovery"),
    (("preconditions_rejected",), 1, (0,), "rejected_preconditions"),
    ((), 125, (0,), "rejected_no_recovery"),
    ((), None, (0,), "rejected_no_recovery"),
    ((), None, (1,), "rejected_preconditions"),
])
def test_lab_manifest(monkeypatch, tmp_path, phases, rc, baseline_codes, expected):
    args = SimpleNamespace(
        output=tmp_path, session_id="session", topology_revision="revision",
        fault="packet_loss", link="r1_r3", loss=5, seconds=10,
        recovery_timeout=20, seed=None, workload=None,
    )
    monkeypatch.setattr(local_lab, "router_id", lambda node: "router-id")
    baselines = iter(baseline_codes)
    monkeypatch.setattr(local_lab, "baseline", lambda: CompletedProcess(
        ["verify"], next(baselines), "", "",
    ))
    clock = [0.0]
    monkeypatch.setattr(
        local_lab.time,
        "monotonic",
        lambda: clock[0],
    )
    monkeypatch.setattr(
        local_lab.time,
        "sleep",
        lambda seconds: clock.__setitem__(0, clock[0] + seconds),
    )

    def docker_exec(command, timeout):
        assert command[:5] == ["docker", "exec", "--user", "0", "router-id"]
        assert command[-4:] == ["packet_loss", "eth2", "10", "5"]
        manifest_path, = tmp_path.glob("*/manifest.json")
        checkpoint = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert checkpoint["status"] == "rejected_no_recovery"
        assert checkpoint["event_log"][-1]["event_type"] == "transaction_started"
        if rc is None:
            raise TimeoutExpired(command[:2], timeout)
        stdout = "".join(f"{phase} {TIME}\n" for phase in phases)
        return CompletedProcess(command, rc, stdout, "")

    monkeypatch.setattr(local_lab, "local_command", docker_exec)
    assert local_lab.run_lab(args) == (expected == "accepted")
    manifest_path, = tmp_path.glob("*/manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert validate_manifest(manifest)
    assert manifest["status"] == expected
    assert is_eligible_for_dataset(manifest) == (expected == "accepted")
    assert next(baselines, None) is None


def test_local_docker_environment(monkeypatch):
    monkeypatch.setenv("DOCKER_CONTEXT", "remote")
    monkeypatch.setenv("DOCKER_HOST", "ssh://remote")

    def run(command, *, env, **kwargs):
        assert "DOCKER_CONTEXT" not in env
        assert env["DOCKER_HOST"] == "unix:///var/run/docker.sock"

    monkeypatch.setattr(local_lab.subprocess, "run", run)
    local_lab.local_command(["docker", "info"], 10)


def test_manifest_rejects_malformed_timestamp():
    manifest = build_manifest(
        {
            "status": "accepted",
            "restored_at": "2026-11-30T23:00:00.000Z",
        },
        {
            "run_id": "run",
            "session_id": "session",
            "topology_revision": "revision",
            "scenario_id": "healthy",
            "fault_type": "healthy",
            "started_at": "yesterday",
        },
    )
    with pytest.raises(ValueError, match="date-time"):
        validate_manifest(manifest)