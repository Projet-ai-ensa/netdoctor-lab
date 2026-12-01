# Machine learning · Chahd

Predicts the network state (`healthy`, `packet_loss`, `link_down`) and the faulty link.

**Status:** the demo model is trained on three real sessions (development: sessions 1 and 2) and evaluated once on a held-out real session (session 3). The rule baseline matches it, so no advantage of machine learning is claimed, and the results apply only to this topology and these two fault types.

## Run (from the project root)

    pip install -r ml/requirements.txt -r requirements.txt
    python ml/make_fake_data.py
    python ml/baselines.py
    python ml/models.py
    python ml/evaluate.py random_forest
    python ml/importance.py
    python ml/save_model.py

## Method

- 12 measurement features. IDs, times, phase and `e2e_probes` are not inputs.
- Split by session; `s5` is the synthetic test session.
- Leave-one-session-out cross-validation on the other sessions.
- One model predicts the state, a second one the faulty link.
- Compared: majority, rules, logistic regression, Random Forest, boosting.

## Development results (synthetic)

| Model | Macro-F1 | False alarms | Link accuracy |
|---|---|---|---|
| Logistic regression | 0.952 | 0.000 | 0.929 |
| Random Forest | 1.000 | 0.000 | 1.000 |
| Boosting | 0.996 | 0.012 | 1.000 |

Random Forest is used in the demo. The rule baseline also scores 1.000 on the
synthetic test session, so ML shows no advantage on this data. That test session
was already viewed before boosting was added.

Feature importance (drop in macro-F1): link loss 0.276, end-to-end 0.133,
link RTT 0.000, neighbor state 0.001. End-to-end features alone score 0.515.

## Two different rule sets

- `ml/baselines.py`: neighbor down, then loss **greater than** a threshold chosen
  on training data.
- API fallback (`api/model.py`): separate rules used when no trained model is loaded.
  Check `/v1/health` to see which one is active.

## Real data: Session 01

`data/real/windows_0.2.csv` holds 58 steady windows of one real session (`netdoctor-session-01`): 16 healthy and 7 for each of the six faults (loss and outage on each of three links, one run each).

Models trained on the **synthetic** development data, scored on those real windows (`python ml/eval_synthetic_on_real.py --dataset data/real/windows_0.2.csv --sessions netdoctor-session-01`; it needs `python ml/make_fake_data.py` first and refuses a session named as a test session):

| Method | Macro-F1 | False alarms | Link accuracy | Joint accuracy |
|---|---|---|---|---|
| Majority | 0.144 | 0.000 | 0.000 | 0.000 |
| Rules (threshold chosen on synthetic data) | 0.982 | 0.000 | 0.976 | 0.976 |
| Logistic regression | 0.144 | 0.000 | 0.000 | 0.000 |
| Random Forest | 0.177 | 1.000 | 0.952 | 0.500 |
| Boosting | 0.489 | 0.000 | 0.429 | 0.405 |

What this shows, and what it does not:

- The synthetic data did not resemble the real network. Logistic regression answers one class (the majority result), Random Forest flags **every** healthy window, boosting gets 0.489. In the synthetic data end-to-end RTT is about 2 ms and throughput about 5 Mbps; in the real session they are 0.08 to 0.46 ms and 34 to 5594 Mbps. The synthetic model must not be shown on real data.
- The rules get 57 of 58 windows right (the miss is one packet-loss window below the loss threshold). That is a baseline: OSPF neighbor state and link loss separate these classes. **No advantage of machine learning can be claimed**, as on the synthetic data.
- This is **not** an evaluation of a model trained on real data. That needs more sessions (below).

Limits of the real data so far:

- One session, 58 windows: no held-out session, no uncertainty by run, no split by session is possible.
- One configured loss severity (10 %), so errors by severity cannot be reported. Only 16 healthy windows (about 3 minutes).
- Session 01 has no per-link RTT, and sessions 2 and 3 do not either, although a parser fix for BusyBox ping output was merged. The cause is unconfirmed (older code on the lab VM, or another output format). The columns are constant in every session, so training stays consistent, but they carry no information.
- The loss of a downed link is unknown in the data (a ping through a downed interface cannot be sent), so the neighbor state carries the outage. The API accepts this (see `api/README.md`).
- Results would apply only to this topology and these two fault types.

## Results on real data: held-out test (session 3)

**Setup.** Three real sessions (`data/real/`): 166 steady windows from 20 runs. **Development:** sessions 1 and 2 (115 windows). **Test:** session 3 (47 windows from 6 runs), opened **once** with `--final`. The split is by session. The model was chosen on development data (leave-one-session-out) before the test set was opened.

- Chosen model: **logistic regression**, bundle `nd-logistic_regression-1e24924a`, SHA-256 `758af2bcb7bfc75572b62c60c3d1af76b6b48b1f2c868f0215560f1507f14426`.
- Dataset SHA-256 (the CSV of all three sessions): `1e24924a69a5d329dad42b9c6eb8e5b1a105c9d6c0754b5d25a39e65811e4939`. Selection record: `selection.json`; test record: `metrics.json` and `test_predictions.csv` (in `ml/results/real/`, not in Git).

Development results (leave-one-session-out on sessions 1 and 2):

| Method | Macro-F1 | False alarms | Link accuracy | Joint accuracy |
|---|---|---|---|---|
| majority | 0.178 | 1.000 | 0.333 | 0.167 |
| rules | 0.991 | 0.000 | 0.988 | 0.988 |
| logistic_regression **(chosen)** | 0.963 | 0.000 | 0.952 | 0.952 |
| random_forest | 0.886 | 0.167 | 0.917 | 0.917 |
| boosting | 0.445 | 0.260 | 0.190 | 0.095 |

**Test results (session 3):**

| Method | Macro-F1 | False alarms | Link accuracy | Joint accuracy |
|---|---|---|---|---|
| majority | 0.185 | 1.000 | 0.469 | 0.250 |
| rules | 1.000 | 0.000 | 1.000 | 1.000 |
| logistic_regression **(chosen)** | 1.000 | 0.000 | 1.000 | 1.000 |
| random_forest | 1.000 | 0.000 | 1.000 | 1.000 |
| boosting | 0.368 | 0.067 | 0.281 | 0.062 |

Confusion matrix of the chosen model, rows = true state, columns = predicted:

| true \ predicted | healthy | packet_loss | link_down |
|---|---|---|---|
| healthy | 15 | 0 | 0 |
| packet_loss | 0 | 14 | 0 |
| link_down | 0 | 0 | 18 |

**Reading.**

- Logistic regression, Random Forest and the rule baseline all score 1.000 on this test session. **No advantage of machine learning can be claimed**: OSPF neighbor state and link loss already separate these classes.
- Boosting fails on this small dataset (0.368 on test, 0.445 in development). Majority gives 0.185.
- The models trained on **synthetic** data fail on the real sessions (see the section above), so the synthetic data was not a valid stand-in.

**Limits of this test.**

- One test session of 47 windows. A perfect score on so few windows does not show that the model generalizes, and no uncertainty estimate is possible.
- Session 3 covers **6 of 7 classes**: there is no `packet_loss` run on `r1_r3`, so errors on that case are untested.
- `link_down` on `r2_r3` has only **3 test windows**: 4 of its 7 windows had fewer than 20 end-to-end probes (the collector had a bad stretch during that run) and were excluded as insufficient data. In the API the model abstains on such windows.
- Per-link RTT is empty in all three sessions. A parser fix was merged during the collection but the sessions still show it empty: the cause is unconfirmed (older code on the lab VM, or a ping output format the parser does not read). The columns are constant, so the models effectively use loss, OSPF neighbor state, end-to-end RTT and throughput.
- One configured loss severity (10 %), about 3 minutes of healthy windows per session, and only this topology and these two fault types.

## Final protocol (real data)

The test session stays locked until step 3. Replace the session names with the real ones.

1. After the sessions are captured: `python scripts/finalize_dataset.py --data /var/tmp/netdoctor --output <dataset.csv>`. Read the manifest warnings: sessions that miss a class, fewer than 3 complete sessions, healthy time, empty neighbor states.
2. Development only, test set locked: `python ml/train_real.py --dataset <dataset.csv> --test-session <test session> --out ml/results/real`. It writes `selection.json`.
3. Agree the choice, then run the same command **once** with `--final`. It writes `metrics.json`, the test predictions and the model bundle.
4. Check the bundle before it serves the dashboard: `python scripts/check_bundle.py --bundle ml/results/real/netdoctor_model.joblib --dataset <dataset.csv> --sessions <development sessions> --expect-sha256 <checksum>`. It verifies the checksum before opening the file, the schema and features, that the API loads it, and that the API and `predict.diagnose` agree on every window. It never reads labels.
5. Show it: `python scripts/csv_to_recordings.py <dataset.csv> --out recordings_demo --sessions <development sessions>` (labels dropped, neutral names), then `python scripts/demo.py --model <bundle> --recordings recordings_demo` and use the "Recorded real" tab.

## Remaining (needs real data)

- [x] Real dataset path and split record (`data/real/`, `selection.json` with the dataset checksum)
- [x] Locked evaluation on an unseen real session (session 3, opened once)
- [x] Model metadata and real model version (`nd-logistic_regression-1e24924a`)
- [ ] Errors by severity: not possible, only one loss severity was collected