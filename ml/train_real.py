"""Train and evaluate on a REAL dataset. Never reads the synthetic file by default."""
import argparse
import hashlib
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import LeaveOneGroupOut
from baselines import majority, rules, scores
from load_data import FEATURES, STATES, load
from models import KINDS, fit, predict
from predict import MIN_PROBES

parser = argparse.ArgumentParser()
parser.add_argument("--dataset", required=True)
parser.add_argument("--test-session", required=True, nargs="+")
parser.add_argument("--out", required=True)
parser.add_argument("--final", action="store_true", help="open the test set")
args = parser.parse_args()

path, out = Path(args.dataset), Path(args.out)
raw = pd.read_csv(path, keep_default_na=False, na_values=[""], dtype={"schema_version": str})
names = " ".join([path.name, *raw["session_id"].astype(str), *raw["run_id"].astype(str)]).lower()
if any(word in names for word in ["fake", "mock", "fixture", "synthetic"]):
    raise SystemExit("Refused: this looks like synthetic or mock data")
if set(raw["schema_version"]) != {"0.2"}:
    raise SystemExit("Refused: every row must use schema 0.2")
if (raw.groupby("run_id")["session_id"].nunique() > 1).any():
    raise SystemExit("Refused: one run_id appears in several sessions")

steady = load(path)
data = steady[steady["e2e_probes"] >= MIN_PROBES].reset_index(drop=True)
print(f"Steady windows: {len(steady)} | insufficient data: {len(steady) - len(data)}")
print(data.groupby(["session_id", "state"])["run_id"].nunique().unstack(fill_value=0))

missing = set(args.test_session) - set(data["session_id"])
if missing:
    raise SystemExit(f"Unknown test session(s): {missing}")
is_test = data["session_id"].isin(args.test_session)
dev, test = data[~is_test], data[is_test]
if dev["session_id"].nunique() < 2:
    raise SystemExit("Need at least 2 development sessions")
for session, group in data.groupby("session_id"):
    if set(group["state"]) != set(STATES):
        raise SystemExit(f"Session {session} does not contain all three states")


def ml_method(kind):
    return lambda train, valid: predict(fit(train, kind), valid)


methods = {"majority": majority, "rules": rules}
methods.update({kind: ml_method(kind) for kind in KINDS})

results = {}
for name, method in methods.items():
    folds = []
    for train_i, valid_i in LeaveOneGroupOut().split(dev, groups=dev["session_id"]):
        train, valid = dev.iloc[train_i], dev.iloc[valid_i]
        folds.append(scores(valid, *method(train, valid)))
    results[name] = {k: round(float(np.mean([f[k] for f in folds])), 3) for k in folds[0]}
    print("DEV", name, results[name])

# highest score; within 0.02 the first (simplest) model in KINDS wins
best = max(results[k]["macro_f1"] for k in KINDS)
chosen = next(k for k in KINDS if results[k]["macro_f1"] >= best - 0.02)
print("Chosen on development data:", chosen)

digest = hashlib.sha256(path.read_bytes()).hexdigest()
out.mkdir(parents=True, exist_ok=True)
record = {"dataset_sha256": digest, "test_sessions": args.test_session,
          "dev_sessions": sorted(dev["session_id"].unique().tolist()),
          "chosen": chosen, "dev_results": results}
(out / "selection.json").write_text(json.dumps(record, indent=2))

if not args.final:
    print("Test set still locked. Add --final once the choice is agreed.")
    raise SystemExit(0)
if (out / "metrics.json").exists():
    raise SystemExit("The test set was already opened for this output folder")

final = {}
for name, method in methods.items():
    states, links = method(dev, test)
    final[name] = {k: round(float(v), 3) for k, v in scores(test, states, links).items()}
    print("TEST", name, final[name])
    if name == chosen:
        chosen_states, chosen_links = states, links

print(classification_report(test["state"], chosen_states, labels=STATES, zero_division=0))
matrix = confusion_matrix(test["state"], chosen_states, labels=STATES).tolist()
(out / "metrics.json").write_text(json.dumps(
    {"test_results": final, "confusion_matrix": matrix, "labels": STATES,
     "test_windows": len(test), "test_runs": int(test["run_id"].nunique())}, indent=2))
test.assign(predicted_state=chosen_states, predicted_link=chosen_links).to_csv(
    out / "test_predictions.csv", index=False)

bundle = {"models": fit(dev, chosen), "features": FEATURES, "schema_version": "0.2",
          "model_version": f"nd-{chosen}-{digest[:8]}", "sklearn_version": sklearn.__version__}
joblib.dump(bundle, out / "netdoctor_model.joblib")
print("Saved", out / "netdoctor_model.joblib", bundle["model_version"])