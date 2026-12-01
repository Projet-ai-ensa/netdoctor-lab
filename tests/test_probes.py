from telemetry.probes import parse_dig, parse_iperf, parse_ping, run_detailed

PING_OK = """10 packets transmitted, 9 received, 10% packet loss, time 1803ms
rtt min/avg/max/mdev = 0.045/0.060/0.092/0.015 ms"""
PING_DEAD = "10 packets transmitted, 0 received, 100% packet loss, time 9210ms"


def test_ping_ok():
    result = parse_ping(PING_OK)
    assert result["packet_loss_pct"] == 10.0
    assert result["rtt_mean_ms"] == 0.060
    assert result["rtt_max_ms"] == 0.092
    assert result["rtt_std_ms"] == 0.015
    assert result["packets_sent"] == 10
    assert result["packets_received"] == 9


def test_ping_total_loss_is_known_loss_with_null_rtt():
    result = parse_ping(PING_DEAD)
    assert result["packet_loss_pct"] == 100.0
    assert result["rtt_mean_ms"] is None
    assert result["packets_sent"] == 10
    assert result["packets_received"] == 0


def test_iperf_ok_and_broken():
    assert parse_iperf('{"end":{"sum_received":{"bits_per_second":94000000.0}}}')["throughput_mbps"] == 94.0
    assert parse_iperf("")["throughput_mbps"] is None


def test_dig():
    assert parse_dig(";; Query time: 12 msec")["dns_response_ms"] == 12.0
    assert parse_dig("")["dns_response_ms"] is None


def test_process_launch_failure_is_not_packet_loss():
    result = run_detailed(["/definitely/not/a/real/program"], timeout=1)
    assert result["status"] == "error"
    assert result["returncode"] is None
    assert result["error"]


# --- per-link probes run in the FRR router containers, whose ping is BusyBox, not iputils ---
BUSYBOX_OK = """PING 10.0.13.2 (10.0.13.2): 56 data bytes
64 bytes from 10.0.13.2: seq=0 ttl=64 time=0.081 ms

--- 10.0.13.2 ping statistics ---
1 packets transmitted, 1 packets received, 0% packet loss
round-trip min/avg/max = 0.081/0.081/0.081 ms
"""
BUSYBOX_LOST = """PING 10.0.13.2 (10.0.13.2): 56 data bytes

--- 10.0.13.2 ping statistics ---
1 packets transmitted, 0 packets received, 100% packet loss
"""
IPUTILS_ONE = """64 bytes from 10.10.3.10: icmp_seq=1 ttl=62 time=0.091 ms

--- 10.10.3.10 ping statistics ---
1 packets transmitted, 1 received, 0% packet loss, time 0ms
rtt min/avg/max/mdev = 0.091/0.091/0.091/0.000 ms
"""
MACOS = "round-trip min/avg/max/stddev = 0.040/0.050/0.060/0.008 ms"


def test_busybox_ping_gives_rtt_loss_and_counts():
    r = parse_ping(BUSYBOX_OK)
    assert r["rtt_mean_ms"] == 0.081 and r["rtt_max_ms"] == 0.081
    assert r["rtt_std_ms"] is None  # BusyBox prints no deviation: unknown, not zero
    assert (r["packet_loss_pct"], r["packets_sent"], r["packets_received"]) == (0.0, 1, 1)


def test_busybox_total_loss_has_no_rtt():
    r = parse_ping(BUSYBOX_LOST)
    assert r["packet_loss_pct"] == 100.0 and r["rtt_mean_ms"] is None and r["packets_received"] == 0


def test_iputils_and_macos_formats_still_parse():
    assert parse_ping(IPUTILS_ONE)["rtt_mean_ms"] == 0.091 and parse_ping(IPUTILS_ONE)["rtt_std_ms"] == 0.0
    r = parse_ping(MACOS)
    assert (r["rtt_mean_ms"], r["rtt_max_ms"], r["rtt_std_ms"]) == (0.05, 0.06, 0.008)


def test_a_downed_interface_has_no_counts_and_stays_unknown():
    r = parse_ping("ping: sendto: Network is unreachable\n")
    assert r["packet_loss_pct"] is None and r["packets_sent"] is None and r["rtt_mean_ms"] is None


def test_link_probe_from_a_busybox_router_records_its_rtt(monkeypatch):
    from telemetry import collector

    def fake(node, command, timeout):
        return {"status": "completed", "returncode": 0, "stdout": BUSYBOX_OK, "stderr": "",
                "finished_at_utc": "2026-12-02T09:00:00.000Z"}
    monkeypatch.setattr(collector, "docker_exec", fake)
    probe = collector.ping_job("r1_r3", "r1", "eth2", "10.0.13.2")
    assert probe["outcome_known"] is True and probe["success"] is True and probe["rtt_ms"] == 0.081
