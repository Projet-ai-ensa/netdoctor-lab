# Experiment automation

The original YAML scenarios and Python simulation runner support development without Docker. The real runner is a separate command for the Ubuntu VM hosting the isolated NetDoctor Containerlab topology. It uses the local Docker socket and accepts only the inter-router links in the table below.

| Link | Interface changed |
| --- | --- |
| `r1_r2` | `clab-netdoctor-r1` · `eth1` |
| `r1_r3` | `clab-netdoctor-r1` · `eth2` |
| `r2_r3` | `clab-netdoctor-r2` · `eth2` |

## Verify in the Ubuntu VM

Use a fresh checkout or worktree of the follow-up branch with the lab already running from `lab/topology.clab.yml`. Install the Python dependencies in a virtual environment. The FRR router needs `ip` and, for loss, a `tc` build with netem support and the VM kernel's `sch_netem` module. If netem is modular, load it on the VM with `sudo modprobe sch_netem`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
sudo bash lab/tests/verify_lab.sh baseline

revision=$(git rev-parse HEAD)
sudo .venv/bin/python -m experiments.runner.local_lab --confirm-local-lab \
  --fault link_down --link r1_r3 --seconds 30 \
  --session-id vm-smoke --topology-revision "$revision"
sudo .venv/bin/python -m experiments.runner.local_lab --confirm-local-lab \
  --fault packet_loss --link r1_r3 --loss 20 --seconds 20 \
  --session-id vm-smoke --topology-revision "$revision"

sudo bash lab/tests/verify_lab.sh baseline
```

For the outage test, run `sudo bash lab/tests/verify_lab.sh failover` in a second VM terminal while the 30-second fault is active. For the loss test, confirm the egress netem rule while active with `sudo docker exec clab-netdoctor-r1 tc qdisc show dev eth2` and confirm the original `noqueue` after restoration. Netem loss is probabilistic. Its configuration check and the post-run baseline are recorded, while measured loss comes from a separate telemetry probe.

Each command prints its `runs/<run_id>/manifest.json` path. Check for `status: accepted`, `injection_ok: true`, `cleanup.success: true` and `recovery_verified: true`. Run a second fault only after the previous run and the baseline complete. To exercise interruption, repeat the link test and press Ctrl+C during the hold. Wait out the configured hold, confirm the interface is back up, and run the baseline again. If the terminal, Docker daemon or container is forcibly stopped, the manifest can show unconfirmed recovery. Verify the interface and queue before starting another experiment. If automatic recovery is unconfirmed, consult the runner output and restore the lab from its known baseline configuration.

The V2 manifest keeps the same fields and adds `real` as an allowed mode. The telemetry window schema is unchanged. CI exercises the runner and rollback with fake Docker and shell commands. Live OSPF failover, kernel netem and VM recovery are verified with the steps above.
