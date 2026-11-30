import joblib
import pandas as pd


class TrainedModel:
    """Makes our saved bundle usable by the API."""

    def __init__(self, path):
        bundle = joblib.load(path)
        if bundle["schema_version"] != "0.1":
            raise ValueError("Model uses another schema version")
        self.state_model, self.link_model = bundle["models"]
        self.features = bundle["features"]
        self.version = bundle["model_version"]

    def _best(self, model, row):
        scores = model.predict_proba(row)[0]
        i = scores.argmax()
        return str(model.classes_[i]), float(scores[i])

    def predict(self, features):
        row = pd.DataFrame([{n: features.get(n) for n in self.features}])
        row = row.astype(float)
        state, confidence = self._best(self.state_model, row)
        if state == "healthy":
            return state, None, confidence
        link, link_score = self._best(self.link_model, row)
        return state, link, confidence * link_score