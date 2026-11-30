import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from baselines import scores
from load_data import FEATURES, load, split

KINDS = ["logistic_regression", "random_forest", "boosting"]


def build(kind):
    if kind not in KINDS:
        raise ValueError(f"Unknown model '{kind}'. Choose one of {KINDS}")
    fill = SimpleImputer(strategy="median", add_indicator=True,
                         keep_empty_features=True)
    if kind == "logistic_regression":
        return make_pipeline(fill, StandardScaler(),
                             LogisticRegression(max_iter=2000))
    if kind == "random_forest":
        return make_pipeline(fill, RandomForestClassifier(n_estimators=200,
                                                          random_state=42))
    return make_pipeline(fill, HistGradientBoostingClassifier(random_state=42))


def fit(train, kind):
    # Model A: what is the state?
    state_model = build(kind).fit(train[FEATURES], train["state"])
    # Model B: which link? (learns from faulty rows only)
    faulty = train[train["state"] != "healthy"]
    link_model = build(kind).fit(faulty[FEATURES], faulty["link_id"])
    return state_model, link_model


def predict(models, data):
    state_model, link_model = models
    states = state_model.predict(data[FEATURES])
    links = np.where(states == "healthy", "none",
                     link_model.predict(data[FEATURES]))
    return states, links


if __name__ == "__main__":
    dev, _ = split(load())           # the test set stays locked
    for kind in KINDS:
        results = []
        folds = LeaveOneGroupOut().split(dev, groups=dev["session_id"])
        for train_i, valid_i in folds:
            train, valid = dev.iloc[train_i], dev.iloc[valid_i]
            models = fit(train, kind)
            results.append(scores(valid, *predict(models, valid)))
        print("\n" + kind)
        for name in results[0]:
            print(f"  {name}: {np.mean([r[name] for r in results]):.3f}")