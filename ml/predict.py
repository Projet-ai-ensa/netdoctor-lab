import joblib
import pandas as pd
from models import predict

MIN_PROBES = 20          # provisional: agree on this with Saad
PATH = "ml/netdoctor_model.joblib"


def diagnose(window, bundle):
    """window: dictionary holding one row of measurements."""
    if str(window["schema_version"]) != bundle["schema_version"]:
        raise ValueError("Wrong schema version")

    answer = {"model_version": bundle["model_version"],
              "state": None, "link_id": None}

    probes = window.get("e2e_probes")
    if probes is None or not probes >= MIN_PROBES:
        answer["status"] = "insufficient_data"
        return answer

    table = pd.DataFrame([window])[bundle["features"]].astype(float)
    states, links = predict(bundle["models"], table)
    answer.update(status="ok", state=str(states[0]), link_id=str(links[0]))
    return answer