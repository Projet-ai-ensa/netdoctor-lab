import numpy as np
from sklearn.metrics import f1_score
from sklearn.model_selection import LeaveOneGroupOut
from load_data import LINKS, STATES, load, split

THRESHOLDS = [0, 1, 2, 5, 10]        # loss percentages to try


def majority(train, valid):
    """Always answer the most common state and its most common link."""
    state = train["state"].mode()[0]
    link = train[train["state"] == state]["link_id"].mode()[0]
    return [state] * len(valid), [link] * len(valid)


def rule_row(row, threshold):
    for link in LINKS:
        if row[f"{link}_neighbor_up"] == 0:
            return "link_down", link
    losses = row[[f"{l}_loss_pct" for l in LINKS]].astype(float).fillna(-1)
    if losses.max() > threshold:
        return "packet_loss", losses.idxmax().replace("_loss_pct", "")
    return "healthy", "none"


def apply_rules(data, threshold):
    answers = [rule_row(row, threshold) for _, row in data.iterrows()]
    return [a[0] for a in answers], [a[1] for a in answers]


def scores(data, states, links):
    states, links = np.array(states), np.array(links)
    true_s = data["state"].to_numpy()
    true_l = data["link_id"].to_numpy()
    healthy = true_s == "healthy"
    faulty = ~healthy
    both_right = (states == true_s) & (links == true_l)
    return {
        "macro_f1": f1_score(true_s, states, labels=STATES,
                             average="macro", zero_division=0),
        "false_alarm_rate": (states[healthy] != "healthy").mean(),
        "link_accuracy": (links[faulty] == true_l[faulty]).mean(),
        "joint_accuracy": both_right[faulty].mean(),
    }


def rules(train, valid):
    # choose the threshold on the training sessions only
    best = max(THRESHOLDS, key=lambda t:
               scores(train, *apply_rules(train, t))["macro_f1"])
    return apply_rules(valid, best)


if __name__ == "__main__":
    dev, _ = split(load())           # the test set is not used here
    for method in [majority, rules]:
        results = []
        folds = LeaveOneGroupOut().split(dev, groups=dev["session_id"])
        for train_i, valid_i in folds:
            train, valid = dev.iloc[train_i], dev.iloc[valid_i]
            results.append(scores(valid, *method(train, valid)))
        print("\n" + method.__name__)
        for name in results[0]:
            print(f"  {name}: {np.mean([r[name] for r in results]):.3f}")