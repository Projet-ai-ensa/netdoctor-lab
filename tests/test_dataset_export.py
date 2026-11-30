from telemetry.dataset import _label_window


def sample_window(start="2026-11-30T12:00:30Z"):
    return {
        "schema_version": "0.2",
        "window_start_utc": start,
        "run_id": "run_real_1",
        "e2e_probes": 30,
        "features": {
            "e2e_loss_pct": 0.0, "e2e_rtt_ms": 1.0, "throughput_mbps": None,
            "r1_r2_loss_pct": 0.0, "r1_r2_rtt_ms": 0.2, "r1_r2_neighbor_up": 1,
            "r1_r3_loss_pct": 0.0, "r1_r3_rtt_ms": 0.3, "r1_r3_neighbor_up": 1,
            "r2_r3_loss_pct": 0.0, "r2_r3_rtt_ms": 0.2, "r2_r3_neighbor_up": 1,
        },
    }


def test_fault_window_label_uses_whole_window_and_verified_interval():
    manifest = {
        "run_id": "run_real_1", "session_id": "session_1",
        "fault_type": "packet_loss", "target_link_id": "r1_r3",
        "fault_start_utc": "2026-11-30T12:00:20Z",
        "fault_restore_utc": "2026-11-30T12:02:00Z",
        "injection_ok": True, "recovery_verified": True,
    }
    row = _label_window(sample_window(), manifest)
    assert row["phase"] == "steady"
    assert row["state"] == "packet_loss"
    assert row["link_id"] == "r1_r3"
    assert row["e2e_probes"] == 30


def test_healthy_manifest_without_explicit_interval_is_not_labeled():
    manifest = {"run_id": "run_real_1", "session_id": "session_1", "fault_type": "healthy"}
    row = _label_window(sample_window(), manifest)
    assert row["phase"] == "transition"
    assert row["state"] is None and row["link_id"] is None


def test_incomplete_fault_window_is_transition():
    manifest = {
        "run_id": "run_real_1", "session_id": "session_1",
        "fault_type": "link_down", "target_link_id": "r1_r3",
        "fault_start_utc": "2026-11-30T12:00:20Z",
        "fault_restore_utc": "2026-11-30T12:00:55Z",
        "injection_ok": True, "recovery_verified": True,
    }
    row = _label_window(sample_window(), manifest)
    assert row["phase"] == "transition" and row["state"] is None
