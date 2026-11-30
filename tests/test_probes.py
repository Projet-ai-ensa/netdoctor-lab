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
