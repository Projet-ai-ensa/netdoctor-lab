import pandas as pd

LINKS = ["r1_r2", "r1_r3", "r2_r3"]

# The only columns the model is allowed to see
FEATURES = ["e2e_loss_pct", "e2e_rtt_ms", "throughput_mbps"]
FEATURES += [f"{link}_{m}" for link in LINKS
             for m in ["loss_pct", "rtt_ms", "neighbor_up"]]

STATES = ["healthy", "packet_loss", "link_down"]


def load(path="ml/fake_windows.csv"):
    # only an empty cell means "missing"; the text "none" is a real label
    data = pd.read_csv(path, keep_default_na=False, na_values=[""])

    needed = FEATURES + ["session_id", "run_id", "phase", "state", "link_id"]
    missing = [c for c in needed if c not in data.columns]
    assert not missing, f"Missing columns: {missing}"

    # transition windows have no label, so keep steady windows before checking
    data = data[data["phase"] == "steady"].reset_index(drop=True)
    assert len(data), "No steady windows in this file"

    assert data["state"].isin(STATES).all(), "Unknown state"
    assert data["link_id"].isin(LINKS + ["none"]).all(), "Unknown link_id"
    healthy = data["state"] == "healthy"
    no_link = data["link_id"] == "none"
    assert (healthy == no_link).all(), "state and link_id disagree"

    return data


def split(data, test_session="s5"):
    dev = data[data["session_id"] != test_session]
    test = data[data["session_id"] == test_session]
    assert len(dev) and len(test), "One side of the split is empty"
    assert not set(dev["run_id"]) & set(test["run_id"]), "A run is on both sides"
    return dev, test


if __name__ == "__main__":
    dev, test = split(load())
    print("Features:", len(FEATURES))
    print("Development rows:", len(dev), "| Test rows:", len(test))
    print("Missing values in development:")
    print(dev[FEATURES].isna().sum())