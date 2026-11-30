# Integration checks · Yahya

`python -m pytest tests -q` from the repo root. Passes with or without a trained bundle (`ml/netdoctor_model.joblib`).

- `test_api.py`: contract fixture round trip, schema validation, insufficient-data handling, fixture rows predict their labels.
- `test_validation.py`: UTC, range, NaN/Infinity, label and scenario fields, probe boundary (19 abstains, 20 predicts), model provenance, explicit bad bundle fails loudly, default fallback is labeled.
- `test_live.py`: live waiting/ok/stale/unavailable, partial and corrupt lines, duplicate or decreasing timestamps, run rotation, clock skew, recordings by name only, no write routes.
- `test_parity.py`: the API against Chahd's standalone predictor (`ml/predict.diagnose` and the model's own scores) for logistic regression, random forest and boosting. Uses a bundle trained in the test on synthetic windows. Skipped without scikit-learn.
- `test_scripts.py`: the window-file checker and the evidence-pack tool.
- `test_integration_smoke.py`: synthetic lab event and recovery through the API for every fault type and link, plus dashboard serving.

- [x] Shared schema compatibility checks and deterministic synthetic fixtures.
- [x] Parity with Chahd's standalone predictor on a synthetic bundle.
- [ ] Golden windows against Chahd's release bundle (needs her release and golden windows).
- [ ] Run against a captured real lab run and record the clean-clone output.
