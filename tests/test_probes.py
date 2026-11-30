from telemetry.probes import parse_dig, parse_iperf, parse_ping

PING_OK = """10 packets transmitted, 9 received, 10% packet loss, time 1803ms
rtt min/avg/max/mdev = 0.045/0.060/0.092/0.015 ms"""
PING_DEAD = "10 packets transmitted, 0 received, 100% packet loss, time 9210ms"


def test_ping_ok():
    r = parse_ping(PING_OK)
    assert r["packet_loss_pct"] == 10.0
    assert r["rtt_mean_ms"] == 0.060
    assert r["rtt_max_ms"] == 0.092
    assert r["rtt_std_ms"] == 0.015


def test_ping_total_loss_gives_null_rtt():
    r = parse_ping(PING_DEAD)
    assert r["packet_loss_pct"] == 100.0
    assert r["rtt_mean_ms"] is None


def test_iperf_ok_and_broken():
    assert parse_iperf('{"end":{"sum_received":{"bits_per_second":94000000.0}}}')["throughput_mbps"] == 94.0
    assert parse_iperf("")["throughput_mbps"] is None


def test_dig():
    assert parse_dig(";; Query time: 12 msec")["dns_response_ms"] == 12.0
    assert parse_dig("")["dns_response_ms"] is None