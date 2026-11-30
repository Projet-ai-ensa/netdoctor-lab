import pytest

from datetime import datetime, timezone

from experiments.runner.eventlog import log_event


# 1. Normal cases

def test_log_event_success():
    event_log = []

    result = log_event(
        event_log,
        "run_started",
        "run_001",
        {"scenario": "healthy"}
    )

    assert len(event_log) == 1
    assert result["event_type"] == "run_started"
    assert result["run_id"] == "run_001"
    assert result["details"] == {"scenario": "healthy"}


def test_timestamp_is_valid_utc():
    result = log_event([], "run_started", "run_001")

    timestamp = result["timestamp_utc"]

    assert timestamp.endswith("Z")

    parsed_timestamp = datetime.fromisoformat(
        timestamp.replace("Z", "+00:00")
    )

    assert parsed_timestamp.tzinfo == timezone.utc


def test_failed_event_is_preserved():
    event_log = []

    log_event(event_log, "run_started", "run_001")

    log_event(
        event_log,
        "injection_failed",
        "run_001",
        {"reason": "Expected effect not observed"}
    )

    assert len(event_log) == 2
    assert event_log[1]["event_type"] == "injection_failed"
    assert event_log[1]["details"]["reason"] == (
        "Expected effect not observed"
    )


def test_multiple_events_share_same_run_id():
    event_log = []

    log_event(event_log, "run_started", "run_001")
    log_event(event_log, "cleanup_completed", "run_001")

    assert all(event["run_id"] == "run_001" for event in event_log)


def test_default_details_is_empty_dictionary():
    result = log_event([], "run_started", "run_001")

    assert result["details"] == {}


# 2. Error cases

def test_event_log_must_be_a_list():
    with pytest.raises(TypeError, match="event_log must be a list"):
        log_event({}, "run_started", "run_001")


def test_event_type_must_be_non_empty():
    with pytest.raises(ValueError, match="event_type must be a non-empty string"):
        log_event([], "", "run_001")


def test_run_id_must_be_non_empty():
    with pytest.raises(ValueError, match="run_id must be a non-empty string"):
        log_event([], "run_started", "")


def test_details_must_be_a_dictionary():
    with pytest.raises(TypeError, match="details must be a dictionary"):
        log_event([], "run_started", "run_001", ["invalid"])