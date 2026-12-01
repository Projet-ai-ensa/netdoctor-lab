"""Opt-in fault experiments for the isolated Linux Containerlab VM."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime, timezone
from uuid import uuid4

from experiments.runner.eventlog import log_event, utc_timestamp
from experiments.runner.manifest import build_manifest, save_manifest
from experiments.runner.scenario_loader import SIMULATION_LOSS_LEVELS

ROOT = Path(__file__).resolve().parents[2]
SOCKET = "unix:///var/run/docker.sock"
ENDPOINTS = {"r1_r2": ("r1", "eth1"), "r1_r3": ("r1", "eth2"), "r2_r3": ("r2", "eth2")}
PHASES = (
    "preconditions_rejected", "injection_attempted", "fault_verified",
    "hold_completed", "restore_started", "restored",
)


def local_command(args, timeout):
    env = {key: value for key, value in os.environ.items() if not key.startswith("DOCKER_")}
    env.update(DOCKER_HOST=SOCKET, LC_ALL="C")
    return subprocess.run(args, env=env, timeout=timeout, capture_output=True, text=True)


def baseline():
    return local_command(["bash", str(ROOT / "lab/tests/verify_lab.sh"), "baseline"], 35)


def router_id(node):
    name = f"clab-netdoctor-{node}"
    response = local_command(["docker", "container", "inspect", name], 10)
    response.check_returncode()
    container, = json.loads(response.stdout)
    labels = container["Config"]["Labels"] or {}
    mode = container["HostConfig"]["NetworkMode"]
    if (
        container["Name"] != f"/{name}"
        or labels.get("containerlab") != "netdoctor"
        or labels.get("clab-node-name") != node
        or not container["State"]["Running"]
        or mode in {"host", "none"}
        or mode.startswith("container:")
    ):
        raise RuntimeError("Expected a running NetDoctor router in a private network namespace")
    return container["Id"]


def run_lab(args):
    run_id = uuid4().hex
    started_at = utc_timestamp()
    events = []
    result = {"event_log": events, "status": "rejected_no_recovery"}
    metadata = {
        "run_id": run_id,
        "started_at": started_at,
        "session_id": args.session_id,
        "topology_revision": args.topology_revision,
        "scenario_id": args.fault,
        "fault_type": args.fault,
        "mode": "real",
        "target_link_id": args.link,
        "severity_pct": args.loss,
        "planned_duration_seconds": args.seconds,
        "seed": args.seed,
        "workload": args.workload,
    }
    run_dir = args.output / run_id
    run_dir.mkdir(parents=True, mode=0o700)
    path = run_dir / "manifest.json"

    def record(event, **details):
        log_event(events, event, run_id, details)

    def checkpoint():
        staged = save_manifest(build_manifest(result, metadata), path.with_suffix(".tmp"))
        staged.replace(path)

    record("run_started")
    checkpoint()
    print(f"Manifest {path}", flush=True)
    try:
        node, iface = ENDPOINTS[args.link]
        container = router_id(node)
        before = baseline()
        record("preconditions_verified", success=before.returncode == 0,
               stdout=before.stdout, stderr=before.stderr)
        before.check_returncode()
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as error:
        record("preconditions_failed", reason=str(error))
        result["status"] = "rejected_preconditions"
    else:
        record("transaction_started", router=node, interface=iface)
        checkpoint()
        try:
            script = (ROOT / "experiments/runner/lab_fault.sh").read_text(encoding="utf-8")
            response = local_command(
                ["docker", "exec", "--user", "0", container, "/bin/sh", "-c", script,
                 "netdoctor", args.fault, iface, str(args.seconds), str(args.loss)],
                args.seconds + 30,
            )
            timestamps = {}
            for line in response.stdout.splitlines():
                phase, _, timestamp = line.partition(" ")
                if phase in PHASES:
                    timestamps[phase] = datetime.fromisoformat(timestamp)
                    record(phase, observed_utc=timestamp)
            record("transaction_completed", returncode=response.returncode, stderr=response.stderr)
            start = timestamps.get("fault_verified")
            restore = timestamps.get("restore_started")
            result["fault_start_utc"] = start.isoformat() if start else None
            result["fault_restore_utc"] = restore.isoformat() if restore else None
            if start and restore:
                result["observed_duration_seconds"] = max(0, int((restore - start).total_seconds()))
            if "preconditions_rejected" in timestamps and "injection_attempted" not in timestamps:
                result["status"] = "rejected_preconditions"
            elif "injection_attempted" in timestamps:
                restored = "restored" in timestamps
                result["injection_ok"] = start is not None and "hold_completed" in timestamps
                result["cleanup"] = {"success": restored}
                if restored:
                    result["restored_at"] = (
                        timestamps["restored"]
                        .astimezone(timezone.utc)
                        .isoformat(timespec="milliseconds")
                        .replace("+00:00", "Z")
                    )
                    checkpoint()
                    recovery_started = time.monotonic()
                    recovery_deadline = recovery_started + args.recovery_timeout
                    attempt = 0
                    while True:
                        attempt += 1
                        recovered = baseline()
                        elapsed = time.monotonic() - recovery_started
                        record(
                            "recovery_check",
                            attempt=attempt,
                            elapsed_seconds=round(elapsed, 2),
                            success=recovered.returncode == 0,
                            stdout=recovered.stdout,
                            stderr=recovered.stderr,
                        )
                        checkpoint()
                        if recovered.returncode == 0:
                            result["recovery_verified"] = True
                            result["status"] = (
                                "accepted"
                                if result["injection_ok"] and response.returncode == 0
                                else "rejected_injection_failed"
                            )
                            break
                        remaining = recovery_deadline - time.monotonic()
                        if remaining <= 0:
                            result["recovery_verified"] = False
                            result["status"] = "rejected_no_recovery"
                            break
                        time.sleep(min(5, remaining))
        except subprocess.TimeoutExpired as error:
            record("transaction_unconfirmed", reason=f"Command exceeded {error.timeout} seconds")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            record("transaction_unconfirmed", reason=str(error))
        except KeyboardInterrupt:
            record("run_interrupted")
        finally:
            record("transaction_finished", status=result["status"])
            checkpoint()

    record("run_completed", status=result["status"])
    checkpoint()
    return result["status"] == "accepted"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-local-lab", required=True, action="store_true")
    parser.add_argument("--fault", required=True, choices=("link_down", "packet_loss"))
    parser.add_argument("--link", required=True, choices=ENDPOINTS)
    parser.add_argument("--seconds", type=int, default=90)
    parser.add_argument(
        "--recovery-timeout",
        type=int,
        default=90,
        help="Maximum time in seconds to wait for network recovery (default: 90)",
    )
    parser.add_argument("--loss", type=int, choices=sorted(SIMULATION_LOSS_LEVELS))
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--topology-revision", required=True)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--workload")
    parser.add_argument("--output", type=Path, default=Path("runs"))
    args = parser.parse_args()
    if args.seconds < 90:
        parser.error("--seconds must be at least 90")
    if args.recovery_timeout <= 0:
        parser.error("--recovery-timeout must be greater than zero")
    if (args.fault == "packet_loss") != (args.loss is not None):
        parser.error("--loss is required for packet_loss and is available only for that fault")
    if sys.platform != "linux" or os.geteuid() != 0:
        parser.error("Run as root inside the isolated Linux lab VM")
    import fcntl

    with open("/run/netdoctor-lab-experiment.lock", "a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("A NetDoctor lab experiment is already running")
        return 0 if run_lab(args) else 1


if __name__ == "__main__":
    sys.exit(main())