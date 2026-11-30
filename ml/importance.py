from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import f1_score
from sklearn.model_selection import LeaveOneGroupOut
from load_data import FEATURES, LINKS, STATES, load, split
from models import build

E2E = FEATURES[:3]
GROUPS = {"end_to_end": E2E,
          "link_loss": [f"{link}_loss_pct" for link in LINKS],
          "link_rtt": [f"{link}_rtt_ms" for link in LINKS],
          "neighbor_state": [f"{link}_neighbor_up" for link in LINKS]}


def macro_f1(model, data, columns):
    return f1_score(data["state"], model.predict(data[columns]),
                    labels=STATES, average="macro", zero_division=0)


dev, _ = split(load())               # the test set is not used
rng = np.random.default_rng(42)
drops = {name: [] for name in GROUPS}
full_scores, e2e_scores = [], []

folds = LeaveOneGroupOut().split(dev, groups=dev["session_id"])
for train_i, valid_i in folds:
    train, valid = dev.iloc[train_i], dev.iloc[valid_i]
    model = build("random_forest").fit(train[FEATURES], train["state"])
    base = macro_f1(model, valid, FEATURES)
    full_scores.append(base)

    small = build("random_forest").fit(train[E2E], train["state"])
    e2e_scores.append(macro_f1(small, valid, E2E))

    # shuffle one family of measurements and see how much the score drops
    for name, columns in GROUPS.items():
        for _ in range(10):
            shuffled = valid.copy()
            order = rng.permutation(len(valid))
            shuffled[columns] = valid[columns].to_numpy()[order]
            drops[name].append(base - macro_f1(model, shuffled, FEATURES))

means = {name: float(np.mean(values)) for name, values in drops.items()}
print("Drop in macro-F1 when shuffled:")
for name, value in means.items():
    print(f"  {name}: {value:.3f}")
print(f"All 12 features: {np.mean(full_scores):.3f}")
print(f"End-to-end only: {np.mean(e2e_scores):.3f}")

out = Path("ml/results")
out.mkdir(exist_ok=True)
plt.barh(list(means), list(means.values()))
plt.xlabel("Drop in macro-F1")
plt.title("Feature importance (synthetic data)")
plt.tight_layout()
plt.savefig(out / "feature_importance.png", dpi=200)