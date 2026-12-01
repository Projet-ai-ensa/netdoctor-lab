"""Collect one real session on the Linux lab VM: healthy period, then 6 faults.

    sudo .venv/bin/python scripts/collect_session.py --session-id netdoctor-session-01

Starts Saad's collector, records a healthy period (kept only if the lab baseline
passes before and after), runs Hiba's fault runner for each fault and link, then
stops the collector. Labels are built afterwards by scripts/build_real_dataset.py.
"""
import argparse
import csv
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINKS = ["r1_r2", "r1_r3", "r2_r3"]


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def baseline_ok():
    return subprocess.run(["bash", "lab/tests/verify_lab.sh", "baseline"], cwd=ROOT).returncode == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--data", type=Path, default=Path("/var/tmp/netdoctor"))
    parser.add_argument("--healthy-seconds", type=int, default=180)
    parser.add_argument("--fault-seconds", type=int, default=120)
    parser.add_argument("--loss", type=int, default=10)
    parser.add_argument("--settle", type=int, default=45, help="pause between runs")
    args = parser.parse_args()

    revision = subprocess.run(
        ["git", "-c", f"safe.directory={ROOT}", "rev-parse", "HEAD"],
        cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    args.data.mkdir(parents=True, exist_ok=True)
    if not baseline_ok():
        sys.exit("STOP: baseline failed, fix the lab first")

    # traffic server for the throughput measurement (harmless if already running)
    subprocess.run(["docker", "exec", "-d", "clab-netdoctor-server", "iperf3", "-s"])

    collector = subprocess.Popen(
        [sys.executable, "-m", "telemetry.collector", "--session-id", args.session_id,
         "--live-path", str(args.data / "live_windows.jsonl"),
         "--recordings", str(args.data / "recordings"),
         "--output", str(args.data / "captures")], cwd=ROOT)
    failed = []
    try:
        time.sleep(args.settle)
        print("\n=== HEALTHY PERIOD ===", flush=True)
        before, start = baseline_ok(), stamp()
        time.sleep(args.healthy_seconds)
        end, after = stamp(), baseline_ok()
        if collector.poll() is not None:
            sys.exit("STOP: the collector crashed, read the error above")
        if before and after:
            path = args.data / "healthy.csv"
            new = not path.exists()
            with path.open("a", newline="") as handle:
                writer = csv.writer(handle)
                if new:
                    writer.writerow(["session_id", "start_utc", "end_utc"])
                writer.writerow([args.session_id, start, end])
            print("Healthy period saved:", start, "to", end)
        else:
            failed.append("healthy")

        for fault in ["link_down", "packet_loss"]:
            for link in LINKS:
                time.sleep(args.settle)
                if collector.poll() is not None:
                    sys.exit("STOP: the collector crashed, read the error above")
                print(f"\n=== {fault} {link} ===", flush=True)
                command = [sys.executable, "-m", "experiments.runner.local_lab",
                           "--confirm-local-lab", "--fault", fault, "--link", link,
                           "--seconds", str(args.fault_seconds),
                           "--session-id", args.session_id,
                           "--topology-revision", revision,
                           "--output", str(args.data / "faults")]
                if fault == "packet_loss":
                    command += ["--loss", str(args.loss)]
                if subprocess.run(command, cwd=ROOT).returncode != 0:
                    failed.append(f"{fault} {link}")
                    if not baseline_ok():
                        sys.exit("STOP: the lab did not recover, ask Imrane")
        time.sleep(args.settle)
    finally:
        collector.terminate()
        collector.wait(timeout=60)
    print("\nSession finished:", args.session_id)
    print("Rejected runs:", failed or "none")


if __name__ == "__main__":
    main()