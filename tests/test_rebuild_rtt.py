"""scripts/build_real_dataset.py recomputes per-link RTT from the ping text stored in raw.jsonl.

Captures made before the parser read BusyBox ping have rtt_ms empty on every router-side probe even though
the ping text is stored. Rebuilding the CSV must recover it, so older sessions match newer ones.
"""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
T0 = datetime(2026, 12, 2, 9, 0, 0, tzinfo=timezone.utc)

BUSYBOX = """PING 10.0.13.2 (10.0.13.2): 56 data bytes
64 bytes from 10.0.13.2: seq=0 ttl=64 time=0.081 ms

--- 10.0.13.2 ping statistics ---
1 packets transmitted, 1 packets received, 0% packet loss
round-trip min/avg/max = 0.081/0.081/0.081 ms
"""
IPUTILS = """64 bytes from 10.10.3.10: icmp_seq=1 ttl=62 time=0.091 ms

--- 10.10.3.10 ping statistics ---
1 packets transmitted, 1 received, 0% packet loss, time 0ms
rtt min/avg/max/mdev = 0.091/0.091/0.091/0.000 ms
"""
LOST = """PING 10.0.13.2 (10.0.13.2): 56 data bytes

--- 10.0.13.2 ping statistics ---
1 packets transmitted, 0 packets received, 100% packet loss
"""
UNREACHABLE = "ping: sendto: Network is unreachable\n"


def builder():
    spec = importlib.util.spec_from_file_location("build_real_dataset", ROOT / "scripts" / "build_real_dataset.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def z(s):
    return (T0 + timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%SZ")


def probe(stream, s, stdout, stored_rtt, known=True, success=True, status="completed"):
    return {"kind": "probe", "stream": stream, "timestamp_utc": z(s), "outcome_known": known, "success": success,
            "rtt_ms": stored_rtt, "command": {"status": status, "returncode": 0, "stdout": stdout, "stderr": ""}}


def capture(tmp_path, link_outputs):
    """link_outputs: {stream: (stdout, stored_rtt, known, success)}; every stream probed once a second."""
    folder = tmp_path / "captures" / "session_01" / "run_x"
    folder.mkdir(parents=True)
    with (folder / "raw.jsonl").open("w", encoding="utf-8") as f:
        for s in range(70):
            f.write(json.dumps(probe("e2e", s, IPUTILS, 0.091)) + "\n")
            for stream, (out, rtt, known, success) in link_outputs.items():
                f.write(json.dumps(probe(stream, s, out, rtt, known, success)) + "\n")
    (folder / "manifest.json").write_text(json.dumps({"run_id": "run_x", "session_id": "session_01",
                                                      "started_at": z(0), "stopped_at": z(70)}))
    return folder


def test_router_side_rtt_is_recovered_from_the_stored_ping_text(tmp_path):
    """The old parser stored rtt_ms = None for BusyBox output: rebuilding must not keep that."""
    folder = capture(tmp_path, {"r1_r2": (BUSYBOX, None, True, True), "r1_r3": (BUSYBOX, None, True, True),
                                "r2_r3": (BUSYBOX, None, True, True)})
    _, windows = builder().capture_windows(folder)
    assert windows
    for w in windows:
        f = w["features"]
        assert f["r1_r2_rtt_ms"] == f["r1_r3_rtt_ms"] == f["r2_r3_rtt_ms"] == 0.081
        assert f["e2e_rtt_ms"] == 0.091
        assert f["r1_r3_loss_pct"] == 0.0


def test_lost_probes_still_have_no_rtt_and_count_as_loss(tmp_path):
    folder = capture(tmp_path, {"r1_r2": (BUSYBOX, None, True, True), "r1_r3": (LOST, None, True, False),
                                "r2_r3": (BUSYBOX, None, True, True)})
    _, windows = builder().capture_windows(folder)
    f = windows[0]["features"]
    assert f["r1_r3_loss_pct"] == 100.0 and f["r1_r3_rtt_ms"] is None
    assert f["r1_r2_rtt_ms"] == 0.081


def test_a_downed_interface_stays_unknown_not_loss_and_not_rtt(tmp_path):
    folder = capture(tmp_path, {"r1_r2": (BUSYBOX, None, True, True),
                                "r1_r3": (UNREACHABLE, None, False, False), "r2_r3": (BUSYBOX, None, True, True)})
    _, windows = builder().capture_windows(folder)
    f = windows[0]["features"]
    assert f["r1_r3_loss_pct"] is None and f["r1_r3_rtt_ms"] is None


def test_a_stored_rtt_is_never_replaced_by_a_missing_one():
    b = builder()
    row = probe("r1_r2", 0, "garbage output", 0.5)
    b.fill_rtt_from_output(row)
    assert row["rtt_ms"] == 0.5


def test_rows_without_stored_output_or_with_failed_commands_are_left_alone():
    b = builder()
    for row in ({"kind": "probe", "rtt_ms": None}, probe("r1_r2", 0, BUSYBOX, None, status="timeout")):
        b.fill_rtt_from_output(row)
        assert row["rtt_ms"] is None


def test_the_rebuilt_window_is_valid_for_the_api(tmp_path):
    from api.contract import FeatureWindow

    folder = capture(tmp_path, {"r1_r2": (BUSYBOX, None, True, True), "r1_r3": (BUSYBOX, None, True, True),
                                "r2_r3": (BUSYBOX, None, True, True)})
    _, windows = builder().capture_windows(folder)
    FeatureWindow.model_validate(windows[0])
