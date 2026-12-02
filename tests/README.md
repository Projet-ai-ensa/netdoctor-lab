# Testing NetDoctor Lab

Run Python checks from the repository root. Python 3.12 matches CI. The automated suite uses fixtures and temporary files, so the Python checks run without a deployed routing lab.

## Base and trained-bundle checks

Create and activate a fresh virtual environment for the base run.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

Use a clean checkout for the rule-baseline configuration. If a previously generated `ml/netdoctor_model.joblib` exists, the API may load it automatically when ML dependencies are installed. The standalone predictor parity cases are skipped without scikit-learn.

To match the trained-bundle CI job, continue in the same environment. These commands generate an ignored fixture dataset and model for automated checks.

```bash
python -m pip install -r ml/requirements.txt
python ml/make_fake_data.py
python ml/save_model.py
python -m pytest -q
```

| Area | Coverage |
| --- | --- |
| [Experiment runner](../experiments/tests/) | Scenarios, manifest validation, cleanup, verification, and command handling |
| [Telemetry and dataset](.) | Probe parsing, rolling windows, label joins, export, and schema validation |
| [API](test_api.py) | Prediction and health contracts, fixture inference and abstention |
| [Input validation](test_validation.py) and [live ingestion](test_live.py) | Probe threshold, invalid or missing values, timestamp handling, freshness, and recording lookup |
| [Predictor parity](test_parity.py) | API versus standalone inference with logistic regression, Random Forest, and boosting |
| [Integration smoke](test_integration_smoke.py) and [offline replay](test_offline_replay.py) | Synthetic fault and recovery, dashboard served by the API, and precomputed replay behavior |

The [Checks workflow](../.github/workflows/checks.yml) also runs Ruff and shell syntax checks. The [Trained model workflow](../.github/workflows/trained-model.yml) runs the suite against a synthetic-trained bundle. Generation of that bundle is separate from the recorded demo build.

## Recorded demo smoke check

1. Follow the [recorded demo guide](../docs/demo.md). Confirm the trusted local bundle passes parity on 115 development windows and all 14 recordings pass window validation.
2. With the server running, run the commands below. Expect `trained_bundle`, `nd-logistic_regression-1e24924a`, and 14 available recordings. The dashboard should return HTTP 200.
3. Select the three session 1 recordings listed in the demo guide and compare their diagnoses. Stop the server and confirm the offline HTML still shows the recorded diagnoses and model version.

```bash
curl -fsS http://127.0.0.1:8000/v1/health
curl -fsS http://127.0.0.1:8000/v1/recordings
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/
```

For the held-out reproduction, inspect `artifacts/demo/model/metrics.json` after the build. Expect 47 scored windows across six runs and a state macro-F1 of 1.000 for both logistic regression and the rule baseline.

## Lab VM verification

Use the [lab testing runbook](../lab/docs/TESTING.md) for routing baseline, failover, and recovery on the local Linux Containerlab topology. Compare results with the [captured lab evidence](../lab/evidence/). Use the [live integration runbook](../docs/first-live-run.md) to check collector freshness, the live display, and evidence capture during an actual lab run. Record the Git commit, the model checksum from health, the capture manifest, and the independent routing checks.
