SCHEMA_VERSION = "0.2"
WINDOW_SECONDS = 30
STRIDE_SECONDS = 10

LINKS = ["r1_r2", "r1_r3", "r2_r3"]
STATES = ["healthy", "packet_loss", "link_down"]
LINK_LABELS = LINKS + ["none"]

METADATA_COLUMNS = ["schema_version", "run_id", "session_id", "window_start_utc", "phase"]
E2E_FEATURES = ["e2e_loss_pct", "e2e_rtt_ms", "throughput_mbps"]
QUALITY_COLUMNS = ["e2e_probes"]  # data-sufficiency indicator, never a predictor
LINK_FEATURES = [f"{link}_{m}" for link in LINKS for m in ("loss_pct", "rtt_ms", "neighbor_up")]
FEATURE_COLUMNS = E2E_FEATURES + LINK_FEATURES
LABEL_COLUMNS = ["state", "link_id"]
ALL_COLUMNS = METADATA_COLUMNS + FEATURE_COLUMNS + QUALITY_COLUMNS + LABEL_COLUMNS