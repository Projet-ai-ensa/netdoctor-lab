import numpy as np
import pandas as pd

rng = np.random.default_rng(42)          # same random numbers every time
LINKS = ["r1_r2", "r1_r3", "r2_r3"]

# 9 runs per session: 3 healthy, then each fault on each link
cases = [("healthy", "none")] * 3
cases += [(s, l) for s in ["packet_loss", "link_down"] for l in LINKS]

rows = []
for session in range(1, 6):
    for number, (state, bad_link) in enumerate(cases, start=1):
        for window in range(7):
            row = {"schema_version": "0.1",
                   "session_id": f"s{session}",
                   "run_id": f"s{session}_run{number}",
                   "window_start_utc": pd.Timestamp("2000-01-01", tz="UTC")
                                       + pd.Timedelta(seconds=10 * window),
                   "phase": "steady",
                   "e2e_probes": 30,
                   "e2e_loss_pct": 0.0,
                   "e2e_rtt_ms": rng.normal(2.0, 0.2),
                   "throughput_mbps": rng.normal(5.0, 0.1)}

            for link in LINKS:
                loss, rtt, up = 0.0, rng.normal(1.0, 0.1), 1
                if link == bad_link and state == "packet_loss":
                    loss = rng.uniform(5, 30)
                if link == bad_link and state == "link_down":
                    loss, rtt, up = 100.0, np.nan, 0
                row[f"{link}_loss_pct"] = loss
                row[f"{link}_rtt_ms"] = rtt
                row[f"{link}_neighbor_up"] = up

            # r1_r3 is the path used by client traffic
            if bad_link == "r1_r3" and state == "packet_loss":
                row["e2e_loss_pct"] = row["r1_r3_loss_pct"]
                row["throughput_mbps"] *= 1 - row["e2e_loss_pct"] / 100
            if bad_link == "r1_r3" and state == "link_down":
                row["e2e_rtt_ms"] += 1.0      # longer path through R2

            row["state"] = state
            row["link_id"] = bad_link
            rows.append(row)

data = pd.DataFrame(rows)
data.to_csv("ml/fake_windows.csv", index=False)
print(data.shape)
print(data["state"].value_counts())