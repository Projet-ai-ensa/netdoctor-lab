# Integration checks · Yahya

`python -m pytest tests -q` from the repo root. Passes with or without a trained bundle (`ml/netdoctor_model.joblib`).

- `test_api.py`: contract fixture round trip, schema validation, insufficient-data handling, fixture rows predict their labels.
- `test_validation.py`: UTC, range, NaN/Infinity, label and scenario fields, probe boundary (19 abstains, 20 predicts), model provenance, explicit bad bundle fails loudly, default fallback is labeled.
- `test_live.py`: live waiting/ok/stale/unavailable, partial and corrupt lines, duplicate or decreasing timestamps, run rotation, clock skew, recordings by name only, no write routes.
- `test_integration_smoke.py`: synthetic lab event and recovery through the API for every fault type and link, plus dashboard serving.

- [x] Shared schema compatibility checks and deterministic synthetic fixtures.
- [ ] Golden windows against Chahd's release bundle.
- [ ] Run against a captured real lab run and record the clean-clone output.
