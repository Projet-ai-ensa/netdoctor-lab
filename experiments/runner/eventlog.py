"""
Event logging for NetDoctor Lab experiments.

Records experiment events with UTC timestamps.
Failed events are preserved in the event log.
"""

from datetime import datetime, timezone


def log_event(event_log, event_type, run_id, details=None):
    """
    Record an experiment event with a UTC timestamp.

    Parameters
    ----------
    event_log : list
        Event log where events are stored.

    event_type : str
        Type of the event.

    run_id : str
        Unique experiment run identifier.

    details : dict, optional
        Additional event information.

    Returns
    -------
    dict
        Recorded event.
    """

    # 1. Validate inputs
    if not isinstance(event_log, list):
        raise TypeError("event_log must be a list")

    if not isinstance(event_type, str) or not event_type:
        raise ValueError("event_type must be a non-empty string")

    if not isinstance(run_id, str) or not run_id:
        raise ValueError("run_id must be a non-empty string")

    if details is None:
        details = {}

    if not isinstance(details, dict):
        raise TypeError("details must be a dictionary")

    # 2. Generate UTC timestamp
    timestamp = (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )

    # 3. Build event
    event = {
        "event_type": event_type,
        "run_id": run_id,
        "timestamp_utc": timestamp,
        "details": details.copy()
    }

    # 4. Append event to log
    event_log.append(event)

    return event