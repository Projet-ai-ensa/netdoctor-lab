# Machine learning · Chahd

Predicts the network state (`healthy`, `packet_loss`, `link_down`) and the faulty link.

**Status:** tested on synthetic data only. No real results yet.

## Run (from the project root)

    pip install -r ml/requirements.txt
    python ml/make_fake_data.py
    python ml/baselines.py
    python ml/models.py
    python ml/save_model.py
    python ml/evaluate.py random_forest

## Files

| File | Role |
|---|---|
| `make_fake_data.py` | Creates synthetic test data |
| `load_data.py` | Loads, checks and splits the data |
| `baselines.py` | Majority and rule baselines, metrics |
| `models.py` | Logistic regression and Random Forest |
| `save_model.py` | Saves the model bundle |
| `predict.py` | `diagnose(window, bundle)` for the API |
| `evaluate.py` | Test results, confusion matrix, errors |

## Method

- 12 measurement features. IDs, times, phase and probe count are not inputs.
- Split by session; session `s5` is the test set for the synthetic data.
- Leave-one-session-out validation on the development sessions.
- One model predicts the state, a second one the faulty link.
- Fewer than 20 probes gives `insufficient_data` (provisional).

## Remaining

- [ ] Use real session names and freeze the test set
- [ ] Choose the model on real development data
- [ ] Run the test once and analyze errors