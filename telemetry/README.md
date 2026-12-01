# Real telemetry collector · Saad

The collector is an opt-in, read-only observer for the Linux Containerlab host. It does not deploy the lab, inject faults, modify routes, or alter interfaces.

## Start a capture

Deploy and verify the topology first (see lab/README.md). Ensure the endpoint containers can reach each other and that iperf3 is available in the client and server containers. From the repository root:

\`\`\`bash
python -m telemetry.collector \
  --session-id session_01 \
  --live-path /var/tmp/netdoctor/live_windows.jsonl \
  --recordings /var/tmp/netdoctor/recordings \
  --output /var/tmp/netdoctor/runs
\`\`\`

Use --duration 300 for a five-minute capture; the default 0 runs until Ctrl+C. Start the API with NETDOCTOR_LIVE_PATH=/var/tmp/netdoctor/live_windows.jsonl and NETDOCTOR_RECORDINGS_DIR=/var/tmp/netdoctor/recordings, then restart it after changing either environment variable.

## Measurement schedule

- E2E: client eth1 → server 10.10.3.10, one ping per second.
- Three router links: ping the far-side address from the configured router interface, one per second.
- OSPF: query both routers at each adjacency every five seconds; report up only when both sides identify the expected router ID in FULL state.
- Throughput: a three-second iperf3 TCP test every ten seconds.

The collector records full command outcomes, stdout/stderr, return codes, and timestamps in raw.jsonl. A failed-to-launch or timed-out command is unknown data, not packet loss. A completed ping reporting sent packets and zero replies is a valid 100% loss observation.

## Output layout

\`\`\`text
runs/<session_id>/<run_id>/
  raw.jsonl
  events.jsonl
  manifest.json
recordings/<run_id>.jsonl
<live-path>
\`\`\`

The live file is append-only across collector invocations; each recorded run gets its own JSONL file. Both window files contain only the five top-level schema 0.2 fields and exactly the 12 inference features. Windows are 30 seconds long, emitted every 10 seconds, and written only after completion. Missing values are JSON null. The collector's own capture manifest has mode real_telemetry and status captured; it is deliberately not an experiment manifest and cannot be used to label training data.

## Finish a collection session

For real collections, one command builds the training CSV, writes its manifest and can publish both:

```bash
python scripts/finalize_dataset.py --data /var/tmp/netdoctor   --output /var/tmp/netdoctor/windows_0.2.csv   --publish /path/to/shared/folder
```

It runs `scripts/build_real_dataset.py` (unchanged: it joins by session and time and recomputes `neighbor_up` from `raw.jsonl`), then `scripts/dataset_manifest.py`, then copies the CSV, `windows_0.2.manifest.json` and a `SHA256SUMS` file into a new folder `<publish>/<csv name>_<UTC time>/`. It never overwrites a folder or changes an input.

The manifest holds the SHA-256 of the CSV and of every input, the repository commit, window counts per class and per session, the topology revision of each session, why each fault run was or was not used, and a **parity check** of the windows the collector wrote live against the windows rebuilt from `raw.jsonl` (the dashboard and training should see the same data). Warnings never change the CSV; `--strict` turns them into exit code 1 and blocks `--publish`. They cover:

- a session missing any of the 7 classes (healthy, plus loss and outage on each of 3 links), or fewer than 3 complete sessions;
- less than **25 minutes (1500 s) of healthy windows in a session** (`--min-healthy-seconds`, 0 disables). This is Chahd's controlled baseline; `scripts/collect_session.py --healthy-seconds 1500` records it. Confirm with Chahd whether 25 minutes applies per session or to one session overall;
- empty `neighbor_up` cells, windows with fewer than 20 end-to-end probes, a fault run without a `topology_revision`, or mixed topology revisions;
- live windows that differ from the rebuilt ones.

`scripts/dataset_manifest.py` can also be run on its own on an existing CSV.

## Training export

> `scripts/export_dataset.py` below joins labels by `run_id`. The collector and the experiment runner generate different run ids, so on real captures it cannot match them: use `scripts/finalize_dataset.py` above.

Only Hiba's separate, verified experiment manifests with mode=real and status=accepted are eligible for labels. Never use the collector capture manifest as ground truth. After matching run IDs and checking the verified fault interval:

\`\`\`bash
python scripts/export_dataset.py \
  --recordings /var/tmp/netdoctor/recordings \
  --manifests /path/to/verified-manifests \
  --output release/dataset/windows_0.2.csv
\`\`\`

The CSV uses data.schema.ALL_COLUMNS. Fault windows are steady only when their full 30-second interval lies inside the observed effect/restore interval with a 10-second safety margin on each side. Healthy windows require explicit steady_start_utc and steady_end_utc in the accepted manifest; otherwise they remain transition/unlabelled. Synthetic fixtures are never exported as real training data.

## Operational cautions

- Run on the Linux VM hosting Containerlab and Docker; Windows PowerShell/WSL without the lab Docker socket is not sufficient.
- The first emitted window appears after at least 30 seconds of observations.
- Verify the actual vtysh JSON shape and iperf3 availability in the target lab image before relying on measurements. Unknown neighbor state stays null.
- The code has unit tests, but it has not been executed against the live Containerlab VM from this environment.
