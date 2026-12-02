# Recorded demo

Use **Recorded real** to present the finished project from the checked-in measurements. You will replay steady windows from sessions 1 and 2, which were used for development. Show the held-out session 3 results separately using the [evaluation record](../ml/README.md#results-on-real-data-held-out-test-session-3).

## Build from a clean clone

Run these commands from the repository root in Bash with Python 3.12. Use a fresh output folder if you repeat the build. The trainer refuses to overwrite an existing final evaluation, and the offline exporter refuses to overwrite HTML.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r ml/requirements.txt
mkdir -p artifacts/demo

{
  head -n 1 data/real/windows_0.2.csv
  for csv in data/real/windows_0.2.csv data/real/windows_session_02.csv data/real/windows_session_03.csv; do
    tail -n +2 "$csv"
  done
} > artifacts/demo/windows.csv

sha256sum artifacts/demo/windows.csv
```

The combined CSV should have SHA-256 `1e24924a69a5d329dad42b9c6eb8e5b1a105c9d6c0754b5d25a39e65811e4939` (use `shasum -a 256` if needed). The following commands reproduce the published split and metrics. The first writes the selection record. The second scores the already-published holdout and writes the model fitted on sessions 1 and 2, along with `metrics.json` and `test_predictions.csv`.

```bash
python ml/train_real.py --dataset artifacts/demo/windows.csv \
  --test-session netdoctor-session-03 --out artifacts/demo/model
python ml/train_real.py --dataset artifacts/demo/windows.csv \
  --test-session netdoctor-session-03 --out artifacts/demo/model --final

python scripts/check_bundle.py --bundle artifacts/demo/model/netdoctor_model.joblib \
  --dataset artifacts/demo/windows.csv --sessions netdoctor-session-01 netdoctor-session-02
python scripts/csv_to_recordings.py artifacts/demo/windows.csv --out artifacts/demo/recordings \
  --sessions netdoctor-session-01 netdoctor-session-02 --show-labels
python scripts/check_windows.py artifacts/demo/recordings
```

Expect model version `nd-logistic_regression-1e24924a`, API and standalone predictor agreement on 115 windows, and 14 valid recording files. The label key prints to the terminal. The replay files contain measurements, run IDs, and timestamps with labels removed. The rebuilt bundle has its own checksum. For a team-supplied bundle, use `check_bundle.py --expect-sha256` with the bundle's published checksum before loading it. Only load trusted Joblib files.

## Present

```bash
python scripts/demo.py --model artifacts/demo/model/netdoctor_model.joblib \
  --recordings artifacts/demo/recordings
```

Open [the local dashboard](http://127.0.0.1:8000/), select **Recorded real**, and check that the model badge shows `trained_bundle` and the version above. The server binds to loopback. Use `--port` if port 8000 is occupied.

| Session 1 recording | Expected diagnosis | Point to show |
| --- | --- | --- |
| `netdoctor-session-01_run_01.jsonl` | Healthy | Baseline measurements and no likely fault link |
| `netdoctor-session-01_run_06.jsonl` | Packet loss, R1–R3 | Link loss with the OSPF neighbor still up |
| `netdoctor-session-01_run_03.jsonl` | Link down, R1–R3 | Down adjacency and the diagnosis for the direct link |

Each selection is a separate captured run. Use the recorded timestamps to make that clear. For a continuous healthy → fault → recovery walkthrough, the **Synthetic demo** tab provides a generated sequence. The [lab evidence](../lab/evidence/) documents measured failover and recovery, and the [live runbook](first-live-run.md) covers verification of the live dashboard chain.

## Prepare the offline replay

```bash
python scripts/offline_replay.py --recordings artifacts/demo/recordings \
  --model artifacts/demo/model/netdoctor_model.joblib --out artifacts/demo/replay.html
```

Stop the local server and open `artifacts/demo/replay.html` directly in a browser. Confirm the offline banner and repeat the same three selections. The HTML embeds 14 recordings and 115 precomputed answers, so the presentation works without the API, model file, or network. Build it ahead of time on the presentation machine or copy the HTML to it.
