# Inference API · Yahya

Versioned (`/v1`) FastAPI service for schema 0.2. It serves Chahd's trained model through `ml/adapter.py` when `ml/netdoctor_model.joblib` exists (or `NETDOCTOR_MODEL_PATH` is set, build it with `python ml/save_model.py`). Otherwise it falls back to a transparent rule baseline (`api/model.py: RuleModel`). `GET /v1/health` shows which model is active.

```
pip install -r requirements.txt
uvicorn api.app:app --port 8000     # dashboard at http://localhost:8000/
python -m pytest -q
```

- `POST /v1/predict` takes `{schema_version, window_start_utc, run_id?, e2e_probes, features{...}}` (`e2e_probes` is a data-quality indicator that gates the answer and is never a predictor; fewer than 20 gives `insufficient_data`) and returns state, candidate `link_id` (or null), model version and `status` (`ok` or `insufficient_data`), plus `data_gaps` and `reasons`. Requests are rejected (422) on a wrong schema version, unknown features or label fields.
- `GET /v1/health`, `GET /v1/demo/scenario?kind=link_down|packet_loss&link=r1_r3` (synthetic demo windows).
- Shared contract fixtures: `data/fixtures/api_request.json` and `api_response.json`.

- [x] Specify and validate the versioned feature-window request.
- [x] Load Chahd's exported pipeline (`api/model.py: load_model`). Still synthetic-data model only.
- [x] Shared request/response fixture and API smoke check.
