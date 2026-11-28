SCHEMA_VERSION = "0.1"
WINDOW_SECONDS = 30
STRIDE_SECONDS = 10

TARGETS = {
    "server": "10.10.3.10",
    "r1": "10.10.1.1",
    "r2": "10.0.12.2",
    "r3": "10.10.3.1",
}
METRICS = ["loss_pct", "rtt_mean_ms", "rtt_std_ms", "rtt_max_ms", "missing_count"]

METADATA_COLUMNS = ["run_id", "session_id", "window_start_utc", "window_end_utc"]
LABEL_COLUMNS = ["fault_type", "fault_target_link"]
FEATURE_COLUMNS = [f"{t}_{m}" for t in TARGETS for m in METRICS]