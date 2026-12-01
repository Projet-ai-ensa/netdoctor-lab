# Real telemetry collector · Saad

The collector is an opt-in, read-only observer for the Linux Containerlab host. It does not deploy the lab, inject faults, modify routes, or alter interfaces.

## Start a capture

Deploy and verify the topology first (see lab/README.md). Ensure the endpoint containers can reach each other and that iperf3 is available in the client and server containers. From the repository root:

```bash
python -m telemetry.collector \
  --session-id session_01 \
  --live-path /var/tmp/netdoctor/live_windows.jsonl \
  --recordings /var/tmp/netdoctor/recordings \
  --output /var/tmp/netdoctor/runs
```

Use --duration 300 for a five-minute capture; the default 0 runs until Ctrl+C. Start the API with NETDOCTOR_LIVE_PATH=/var/tmp/netdoctor/live_windows.jsonl and NETDOCTOR_RECORDINGS_DIR=/var/tmp/netdoctor/recordings, then restart it after changing either environment variable.

## Measurement schedule

- E2E: client eth1 → server 10.10.3.10, one ping per second.
- Three router links: ping the far-side address from the configured router interface, one per second.
- OSPF: query both routers at each adjacency every five seconds; report up only when both sides identify the expected router ID in FULL state.
- Throughput: a three-second iperf3 TCP test every ten seconds.

The collector records full command outcomes, stdout/stderr, return codes, and timestamps in raw.jsonl. A failed-to-launch or timed-out command is unknown data, not packet loss. A completed ping reporting sent packets and zero replies is a valid 100% loss observation.

## Output layout

```text
runs/<session_id>/<run_id>/
  raw.jsonl
  events.jsonl
  manifest.json
recordings/<run_id>.jsonl
<live-path>
```

The live file is append-only across collector invocations; each recorded run gets its own JSONL file. Both window files contain only the five top-level schema 0.2 fields and exactly the 12 inference features. Windows are 30 seconds long, emitted every 10 seconds, and written only after completion. Missing values are JSON null. The collector's own capture manifest has mode real_telemetry and status captured; it is deliberately not an experiment manifest and cannot be used to label training data.

## Finish a collection session

Two builders can turn a collection into a training CSV. Both join labels by session and time:

| | `scripts/build_real_dataset.py` | `scripts/export_dataset.py` |
| --- | --- | --- |
| Windows come from | rebuilt offline from each capture's `raw.jsonl`, with `neighbor_up` recomputed from the stored `vtysh` output | the recordings the collector wrote live |
| Healthy windows come from | `healthy.csv`, written by `scripts/collect_session.py` (baseline PASS before and after) | a JSON file of declared healthy intervals, each with its evidence |
| Writes | the CSV, steady windows only | the CSV (with `transition` rows) and its own manifest |

`scripts/collect_session.py` produces what the first one reads, so for sessions it collected, use that:

```bash
python scripts/finalize_dataset.py --data /var/tmp/netdoctor   --output /var/tmp/netdoctor/windows_0.2.csv   --publish /path/to/shared/folder
```

`finalize_dataset.py` runs `scripts/build_real_dataset.py` (unchanged), then `scripts/dataset_manifest.py`, then copies the CSV, `windows_0.2.manifest.json` and a `SHA256SUMS` file into a new folder `<publish>/<csv name>_<UTC time>/`. It never overwrites a folder or changes an input. Use one tool per CSV: both write `<csv name>.manifest.json` next to the CSV, with different contents (`dataset_manifest.py` marks its file with `"generated_by"`).

The manifest holds the SHA-256 of the CSV and of every input, the repository commit, window counts per class and per session, the topology revision of each session, why each fault run was or was not used, and a **parity check** of the windows the collector wrote live against the windows rebuilt from `raw.jsonl` (the dashboard and training should see the same data). Warnings never change the CSV; `--strict` turns them into exit code 1 and blocks `--publish`. They cover:

- a session missing any of the 7 classes (healthy, plus loss and outage on each of 3 links), or fewer than 3 complete sessions;
- less than **25 minutes (1500 s) of healthy windows in a session** (`--min-healthy-seconds`, 0 disables). This is Chahd's controlled baseline; `scripts/collect_session.py --healthy-seconds 1500` records it. Confirm with Chahd whether 25 minutes applies per session or to one session overall;
- empty `neighbor_up` cells, windows with fewer than 20 end-to-end probes, a fault run without a `topology_revision`, or mixed topology revisions;
- live windows that differ from the rebuilt ones.

`scripts/dataset_manifest.py` can also be run on its own on an existing CSV built by `build_real_dataset.py`.

## Training export

Only Hiba's verified experiment manifests with mode=real and status=accepted can label data. Never use the collector capture manifest as ground truth.

**Labels join by session and time, not by run id.** The collector and the experiment runner each generate their own run ids and cannot share one, and one capture can span several faults. Both take `--session-id`: **use the same value in the collector and in every experiment run of a session.** The export finds each recording's session from the collector's runs folder (`runs/<session>/<run_id>/`), then labels each window from that session's verified intervals.

```bash
python scripts/export_dataset.py   --recordings /var/tmp/netdoctor/recordings   --manifests  /var/tmp/netdoctor/runs   --captures   /var/tmp/netdoctor/runs   --healthy-intervals /var/tmp/netdoctor/healthy_intervals.json   --output release/dataset/windows_0.2.csv
```

`--manifests` may point at a folder that also holds collector captures, simulated runs and rejected runs: those are skipped and listed in the dataset manifest. Use `--session-id NAME` instead of `--captures` only when every recording belongs to one session.

**Fault windows** are `steady` and labeled only if their whole 30 s interval lies inside `[effect + 10 s, restore - 10 s]` of an accepted fault manifest of the same session.

**Healthy windows** have no source in the real runner, so declare them in a JSON file. Each entry is a steady interval the operator vouches for, with the evidence:

```json
[{"run_id": "healthy_session_01_pre", "session_id": "session_01",
  "start_utc": "2026-12-02T09:00:30Z", "end_utc": "2026-12-02T09:01:10Z",
  "evidence": "verify_lab.sh baseline PASS at 09:00:20Z, no fault active"}]
```

The export rejects an interval shorter than 30 s, one without evidence, and one that comes within 10 s of a fault interval of the same session. Declare it only for periods when the lab was verified healthy, for example after a baseline PASS and before the first fault, or after a verified recovery.

Everything else is `transition`: kept for replay, excluded from training. **Labeled rows carry the labeling run's id** (the experiment run, or the healthy interval's id); unlabeled rows keep the collector's run id.

The export also writes `windows_0.2.manifest.json` next to the CSV: SHA-256 of the CSV, recordings, fault manifests and healthy intervals, window counts per class and session, the rules used, skipped manifests, and **warnings** when a session lacks any of the 7 classes (healthy, plus loss and outage on each of 3 links) or fewer than 3 sessions are complete. `--strict` makes those warnings an error. Synthetic fixtures are never exported as real training data.

## Operational cautions

- Run on the Linux VM hosting Containerlab and Docker; Windows PowerShell/WSL without the lab Docker socket is not sufficient.
- The first emitted window appears after at least 30 seconds of observations.
- Verify the actual vtysh JSON shape and iperf3 availability in the target lab image before relying on measurements. Unknown neighbor state stays null.
- The code has unit tests, but it has not been executed against the live Containerlab VM from this environment.
