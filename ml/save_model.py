import joblib
import sklearn
from load_data import FEATURES, STATES, load, split
from models import fit
from predict import PATH, diagnose

dev, _ = split(load())
bundle = {"models": fit(dev, "random_forest"),
          "features": FEATURES,
          "schema_version": "0.1",
          "model_version": "0.1-fake-data",
          "sklearn_version": sklearn.__version__}
joblib.dump(bundle, PATH)
print("Saved", PATH)

loaded = joblib.load(PATH)
for state in STATES:
    row = dev[dev["state"] == state].iloc[0].to_dict()
    print("expected", state, "->", diagnose(row, loaded))

row["e2e_probes"] = 3
print("too few probes ->", diagnose(row, loaded))