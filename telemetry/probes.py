import json
import re
import subprocess

PING_LOSS = re.compile(r"(\d+(?:\.\d+)?)% packet loss")
PING_RTT = re.compile(r"=\s*([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+)\s*ms")
DIG_TIME = re.compile(r"Query time:\s*(\d+)\s*msec")


def parse_ping(text: str) -> dict:
    loss = PING_LOSS.search(text)
    rtt = PING_RTT.search(text)
    return {
        "packet_loss_pct": float(loss.group(1)) if loss else None,
        "rtt_mean_ms": float(rtt.group(2)) if rtt else None,
        "rtt_max_ms": float(rtt.group(3)) if rtt else None,
        "rtt_std_ms": float(rtt.group(4)) if rtt else None,
    }


def parse_iperf(text: str) -> dict:
    try:
        bps = json.loads(text)["end"]["sum_received"]["bits_per_second"]
    except (ValueError, KeyError, TypeError):
        return {"throughput_mbps": None}
    return {"throughput_mbps": bps / 1e6}


def parse_dig(text: str) -> dict:
    m = DIG_TIME.search(text)
    return {"dns_response_ms": float(m.group(1)) if m else None}


def run(cmd: list[str], timeout: int) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except subprocess.TimeoutExpired:
        return ""