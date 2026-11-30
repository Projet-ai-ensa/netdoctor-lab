from datetime import datetime, timezone

from experiments.runner.cleanup import cleanup
from experiments.runner.command_executor import execute_command
from experiments.runner.verify import (
    verify_preconditions,
    verify_injection,
    verify_recovery,
)
from experiments.runner.eventlog import log_event


def utc_now():
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def run_experiment(
    run_id,
    command,
    mode,
    expected_preconditions,
    observe_preconditions,
    expected_injection,
    observe_injection,
    expected_recovery,
    observe_recovery,
    network_state,
    remove_fault,
    mock_executor=None,
    *,
    session_id=None,
    topology_revision=None,
    seed=None,
    workload=None,
    fault_type=None,
    target_link_id=None,
    severity_pct=None,
    planned_duration_seconds=None,
):
    """
    Orchestrate a simulated experiment.

    Real network execution remains disabled.
    This function does not claim real network recovery.
    """

    if mode == "real":
        raise PermissionError(
            "Real execution requires the separately reviewed Linux lab runner"
        )

    event_log = []
    injection_result = None
    injection_verified = False
    cleanup_result = None
    recovery_result = None

    fault_start_utc = None
    fault_restore_utc = None
    restored_at = None
    observed_duration_seconds = None

    log_event(event_log, "run_started", run_id)

    # 1. Preconditions
    try:
        observed = observe_preconditions()

        precondition_result = verify_preconditions(
            expected_preconditions,
            observed,
        )

        log_event(
            event_log,
            "preconditions_verified",
            run_id,
            precondition_result,
        )

        if not precondition_result["success"]:
            log_event(
                event_log,
                "run_rejected_preconditions",
                run_id,
                precondition_result,
            )

            return {
                "success": False,
                "status": "rejected_preconditions",
                "injection": None,
                "injection_ok": False,
                "recovery": None,
                "recovery_verified": False,
                "cleanup": None,
                "event_log": event_log,
                "fault_start_utc": None,
                "fault_restore_utc": None,
                "restored_at": None,
                "observed_duration_seconds": None,
            }

    except Exception as error:
        log_event(
            event_log,
            "preconditions_failed",
            run_id,
            {"reason": str(error)},
        )

        return {
            "success": False,
            "status": "rejected_preconditions",
            "injection": None,
            "injection_ok": False,
            "recovery": None,
            "recovery_verified": False,
            "cleanup": None,
            "event_log": event_log,
            "fault_start_utc": None,
            "fault_restore_utc": None,
            "restored_at": None,
            "observed_duration_seconds": None,
        }

    # 2. Injection and independent effect observation
    try:
        injection_result = execute_command(
            command,
            mode=mode,
            mock_executor=mock_executor,
        )

        log_event(
            event_log,
            "injection_completed",
            run_id,
            injection_result,
        )

        if injection_result["success"] is not True:
            raise RuntimeError("Injection command failed")

        observed = observe_injection()

        injection_verification = verify_injection(
            expected_injection,
            observed,
        )

        log_event(
            event_log,
            "injection_effect_verified",
            run_id,
            injection_verification,
        )

        injection_verified = injection_verification["success"]

        if not injection_verified:
            raise RuntimeError("Injection effect not observed")

        fault_start_utc = utc_now()

        log_event(
            event_log,
            "fault_verified",
            run_id,
            {"fault_start_utc": fault_start_utc},
        )

    except Exception as error:
        log_event(
            event_log,
            "injection_failed",
            run_id,
            {"reason": str(error)},
        )

    # 3. Cleanup is attempted after accepted preconditions
    fault_restore_utc = utc_now() if fault_start_utc else None

    if fault_restore_utc:
        log_event(
            event_log,
            "restore_started",
            run_id,
            {"fault_restore_utc": fault_restore_utc},
        )

        try:
            start = datetime.fromisoformat(
                fault_start_utc.replace("Z", "+00:00")
            )
            end = datetime.fromisoformat(
                fault_restore_utc.replace("Z", "+00:00")
            )
            observed_duration_seconds = max(
                0,
                int((end - start).total_seconds()),
            )
        except (TypeError, ValueError):
            observed_duration_seconds = None

    try:
        cleanup_result = cleanup(network_state, remove_fault)

    except Exception as error:
        cleanup_result = {
            "success": False,
            "error": str(error),
            "network_healthy": False,
        }

    log_event(
        event_log,
        "cleanup_completed",
        run_id,
        cleanup_result,
    )

    if cleanup_result.get("success") is True:
        restored_at = utc_now()

    # 4. Recovery verification
    try:
        if cleanup_result.get("success") is True:
            observed = observe_recovery()

            recovery_result = verify_recovery(
                expected_recovery,
                observed,
            )
        else:
            recovery_result = {
                "check": "recovery",
                "success": False,
                "mismatches": {
                    "cleanup": {
                        "expected": "success",
                        "observed": "failure",
                    }
                },
            }

        log_event(
            event_log,
            "recovery_verified",
            run_id,
            recovery_result,
        )

    except Exception as error:
        recovery_result = {
            "check": "recovery",
            "success": False,
            "error": str(error),
        }

        log_event(
            event_log,
            "recovery_failed",
            run_id,
            recovery_result,
        )

    # 5. Final status
    if (
        cleanup_result.get("success") is not True
        or recovery_result.get("success") is not True
    ):
        status = "rejected_no_recovery"

    elif (
        injection_result is None
        or injection_result.get("success") is not True
        or injection_verified is not True
    ):
        status = "rejected_injection_failed"

    else:
        status = "accepted"

    log_event(
        event_log,
        "run_completed",
        run_id,
        {"status": status},
    )

    return {
        "success": status == "accepted",
        "status": status,
        "injection": injection_result,
        "injection_ok": (
            injection_result is not None
            and injection_result.get("success") is True
            and injection_verified
        ),
        "cleanup": cleanup_result,
        "recovery": recovery_result,
        "recovery_verified": recovery_result.get("success") is True,
        "event_log": event_log,
        "session_id": session_id,
        "topology_revision": topology_revision,
        "seed": seed,
        "workload": workload,
        "fault_type": fault_type,
        "target_link_id": target_link_id,
        "severity_pct": severity_pct,
        "planned_duration_seconds": planned_duration_seconds,
        "fault_start_utc": fault_start_utc,
        "fault_restore_utc": fault_restore_utc,
        "restored_at": restored_at,
        "observed_duration_seconds": observed_duration_seconds,
    }