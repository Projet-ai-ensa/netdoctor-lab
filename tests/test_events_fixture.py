"""Contract checks for the sample event log and its join with the sample windows."""
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

from data.schema import LINKS, STATES, WINDOW_SECONDS

FIX = Path("data/fixtures")
MIN_FAULT_SECONDS = 90   # verified effect -> restore started
GUARD_SECONDS = 10       # excluded after verified effect and before restore started


def read(name):
    with (FIX / name).open(newline="") as f:
        return list(csv.DictReader(f))


def utc(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


EVENTS = read("events_sample.csv")
WINDOWS = read("windows_sample.csv")
FAULTS = [e for e in EVENTS if e["fault_type"] != "healthy"]


def test_fault_and_target_values_are_valid():
    for e in EVENTS:
        assert e["fault_type"] in STATES
        assert e["target_link_id"] in LINKS + ["none"]
        assert (e["fault_type"] == "healthy") == (e["target_link_id"] == "none")


def test_faults_last_at_least_90_seconds_and_duration_matches_times():
    assert FAULTS
    for e in FAULTS:
        seconds = (utc(e["restore_started_utc"]) - utc(e["effect_verified_utc"])).total_seconds()
        assert seconds >= MIN_FAULT_SECONDS, e["run_id"]
        assert int(e["observed_duration_seconds"]) == seconds, e["run_id"]
        assert utc(e["fault_start_utc"]) <= utc(e["effect_verified_utc"]) < utc(e["restore_started_utc"]) <= utc(e["fault_restore_utc"])


def test_sessions_are_shared_across_runs():
    sessions = {e["session_id"] for e in EVENTS}
    assert len(sessions) < len(EVENTS)


def test_every_run_is_accepted_and_recovered():
    for e in EVENTS:
        assert e["status"] == "accepted"
        assert e["injection_ok"] == "true" and e["recovery_verified"] == "true"


def test_windows_and_events_agree_on_run_session_and_label():
    by_run = {e["run_id"]: e for e in EVENTS}
    for w in WINDOWS:
        e = by_run[w["run_id"]]
        assert w["session_id"] == e["session_id"]
        assert w["state"] == e["fault_type"] and w["link_id"] == e["target_link_id"]


def test_steady_fault_windows_lie_inside_the_safe_interval():
    by_run = {e["run_id"]: e for e in FAULTS}
    for w in WINDOWS:
        if w["run_id"] not in by_run or w["phase"] != "steady":
            continue
        e = by_run[w["run_id"]]
        start = utc(w["window_start_utc"])
        end = start + timedelta(seconds=WINDOW_SECONDS)
        assert start >= utc(e["effect_verified_utc"]) + timedelta(seconds=GUARD_SECONDS), w["run_id"]
        assert end <= utc(e["restore_started_utc"]) - timedelta(seconds=GUARD_SECONDS), w["run_id"]
