# Inference API · Yahya

Versioned (`/v1`) FastAPI service for schema 0.2. Read-only with respect to the lab: it never starts, stops or changes lab components. Run it on loopback only.

```
pip install -r requirements.txt            # add -r ml/requirements.txt for the trained model
python -m pytest tests -q
python -m uvicorn api.app:app --host 127.0.0.1 --port 8000     # dashboard at http://127.0.0.1:8000/
```

## Model and provenance
- With `NETDOCTOR_MODEL_PATH` set, the API loads that bundle through `ml/adapter.py` and **fails at startup** if it is missing or invalid.
- Without it, it uses `ml/netdoctor_model.joblib` if present, otherwise falls back to the rule baseline `rule-baseline-0.1`.
- `GET /v1/health` reports `model_kind` (`trained_bundle` or `rule_baseline`), `model_version` and `provenance` (source, bundle file, SHA-256, or the fallback reason). Verify the checksum against Chahd's release before trusting a bundle.

## Endpoints
| Endpoint | Purpose |
|---|---|
| `POST /v1/predict` | Score one feature window. |
| `GET /v1/health` | Model kind, version, provenance, minimum probes, source availability. |
| `GET /v1/live/latest` | Newest captured window from the live collector, status `waiting`, `ok`, `stale` or `unavailable`. |
| `GET /v1/recordings`, `GET /v1/recordings/{name}` | Stored real captures, selected by name from a fixed listing. |
| `GET /v1/demo/scenario` | **Synthetic** healthy, fault, recovery windows (not measurements). |

## Predict request and response
`{schema_version, window_start_utc, run_id?, e2e_probes, features{...}}`. `e2e_probes` is a data-quality indicator: fewer than 20 gives `insufficient_data`. It is never a predictor.
Validation (HTTP 422): wrong schema version, unknown feature, any extra top-level field (`phase`, `truth`, `severity`, labels), UTC not exactly `YYYY-MM-DDTHH:MM:SSZ`, non-finite numbers, values outside range (loss 0..100, neighbor_up 0..1, RTT and throughput non-negative), bad `run_id`.
**Required measurements.** The API abstains (`insufficient_data`, with the reasons) when `e2e_probes` is below 20, when end-to-end loss is missing, when any link's OSPF `neighbor_up` is missing, or when a link's loss is missing **while its neighbor is up**. A link whose neighbor is down (`neighbor_up` = 0) may have unknown loss: a probe through a downed interface cannot be sent, so the collector records it as unknown (all 21 real outage windows of session 01), and the down neighbor is the evidence. The gap still appears in `data_gaps`. RTT and throughput are never required.

Response: `status` (`ok` or `insufficient_data`), `state`, `link_id`, `confidence` (a model score, not a probability of being correct), `model_version`, `model_kind`, `data_gaps`, `reasons`. Fixtures: `data/fixtures/api_request.json`, `api_response.json`.

## Live and recorded sources
Both locations are read **once at startup** from the environment. Callers cannot supply paths.
```
NETDOCTOR_LIVE_PATH=/path/to/live_windows.jsonl        # appended by the collector, one request-shaped window per line
NETDOCTOR_RECORDINGS_DIR=/path/to/recordings           # *.jsonl captures of real runs
```
Live rules: only completed lines are read (a trailing partial line is ignored); every window must pass the request validation; one `run_id`, strictly increasing `window_start_utc` (a new `run_id` resets the check); a window ending more than 5 s in the future is rejected as clock skew. No file or no window yet is `waiting`; 20 s after the newest window ended it is `stale`; any error is `unavailable`. Format example: `data/fixtures/live_window_sample.jsonl` (illustrative values). Check a file with `python scripts/check_windows.py FILE_OR_FOLDER [--live]` before using it, and save the evidence of a run with `python scripts/evidence_pack.py`.

- [x] Specify and validate the versioned feature-window request.
- [x] Load Chahd's exported pipeline and show its provenance.
- [x] Read-only live and recorded sources.
- [x] Parity with Chahd's standalone predictor on a synthetic bundle (`tests/test_parity.py`).
- [ ] Golden-window parity on her release bundle (needs the release and golden windows).
- [ ] Agree `min_e2e_probes` (20, provisional) and field ranges with Saad.
