# Integration checks · Yahya

`python -m pytest -q` from the repo root.

- `test_api.py`: contract fixture round trip, schema validation, insufficient-data handling, fixture rows predict their labels.
- `test_integration_smoke.py`: synthetic lab event and recovery through the API for every fault type and link, plus dashboard serving. Expected: all pass.

- [x] Shared schema compatibility checks and deterministic synthetic fixtures.
- [ ] Run the same smoke test against live telemetry from a real lab.
- [ ] Record the clean-clone smoke test output.
