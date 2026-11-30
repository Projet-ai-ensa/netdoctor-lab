# Machine learning · Chahd

Predicts the network state (`healthy`, `packet_loss`, `link_down`) and the faulty link.

**Status:** synthetic data only. No real-network accuracy is claimed.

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

## Remaining (needs real data)

- [ ] Real dataset path and split manifest
- [ ] Locked evaluation on an unseen real session
- [ ] Errors by severity, model metadata and real model version