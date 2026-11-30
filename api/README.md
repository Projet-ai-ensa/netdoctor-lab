# Inference API · Yahya

Versioned (`/v1`) FastAPI service. Until Chahd's pipeline is published it serves a transparent rule baseline (`api/model.py: RuleModel`) behind the same interface.

```
pip install -r requirements.txt
uvicorn api.app:app --port 8000     # dashboard at http://localhost:8000/
python -m pytest -q
```

- `POST /v1/predict` takes `{schema_version, window_start_utc, run_id?, features{...}}` and returns state, candidate `link_id` (or null), model version and `status` (`ok` or `insufficient_data`), plus `data_gaps` and `reasons`. Requests are rejected (422) on a wrong schema version, unknown features or label fields.
- `GET /v1/health`, `GET /v1/demo/scenario?kind=link_down|packet_loss&link=r1_r3` (synthetic demo windows).
- Shared contract fixtures: `data/fixtures/api_request.json` and `api_response.json`.

- [x] Specify and validate the versioned feature-window request.
- [ ] Load Chahd's exported pipeline (hook in `api/model.py: load_model`, `NETDOCTOR_MODEL_PATH`).
- [x] Shared request/response fixture and API smoke check.
