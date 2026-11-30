import sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")                 # save charts without opening a window
import matplotlib.pyplot as plt
from sklearn.metrics import ConfusionMatrixDisplay, classification_report
from baselines import majority, rules, scores
from load_data import STATES, load, split
from models import fit, predict


def ml_method(kind):
    return lambda train, test: predict(fit(train, kind), test)


METHODS = {"majority": majority, "rules": rules,
           "logistic_regression": ml_method("logistic_regression"),
           "random_forest": ml_method("random_forest")}

if __name__ == "__main__":
    chosen = sys.argv[1]              # model picked BEFORE seeing test results
    path = sys.argv[2] if len(sys.argv) > 2 else "ml/fake_windows.csv"
    assert chosen in METHODS, f"Choose one of {list(METHODS)}"

    dev, test = split(load(path))
    print("Test windows:", len(test), "| Test runs:", test["run_id"].nunique())
    for name, method in METHODS.items():
        states, links = method(dev, test)
        values = scores(test, states, links)
        print(name, {k: round(float(v), 3) for k, v in values.items()})
        if name == chosen:
            best_states, best_links = states, links

    out = Path("ml/results")
    out.mkdir(exist_ok=True)

    print(classification_report(test["state"], best_states,
                                labels=STATES, zero_division=0))
    ConfusionMatrixDisplay.from_predictions(test["state"], best_states,
                                            labels=STATES)
    plt.title(chosen)
    plt.tight_layout()
    plt.savefig(out / "confusion_matrix.png", dpi=200)

    table = test[["run_id", "state", "link_id"]].assign(
        predicted_state=best_states, predicted_link=best_links)
    wrong = table[(table["state"] != table["predicted_state"]) |
                  (table["link_id"] != table["predicted_link"])]
    wrong.to_csv(out / "errors.csv", index=False)
    print("Wrong windows:", len(wrong))
    print(wrong["run_id"].value_counts())