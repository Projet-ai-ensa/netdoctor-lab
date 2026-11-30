from experiments.runner.cleanup import cleanup
from experiments.runner.command_executor import execute_command
from experiments.runner.verify import (
    verify_preconditions,
    verify_injection,
    verify_recovery
)
from experiments.runner.eventlog import log_event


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
    mock_executor=None
):
    """
    Orchestrate a simulated network experiment.

    Real command execution remains disabled.
    """

    event_log = []
    injection_result = None
    injection_verified = False
    cleanup_result = None
    recovery_result = None

    # 1. Start experiment
    log_event(event_log, "run_started", run_id)

    # 2. Verify preconditions
    try:
        observed = observe_preconditions()

        precondition_result = verify_preconditions(
            expected_preconditions,
            observed
        )

        log_event(
            event_log,
            "preconditions_verified",
            run_id,
            precondition_result
        )

        if not precondition_result["success"]:
            log_event(
                event_log,
                "run_rejected_preconditions",
                run_id,
                precondition_result
            )

            return {
                "success": False,
                "status": "rejected_preconditions",
                "injection": None,
                "cleanup": None,
                "recovery": None,
                "event_log": event_log
            }

    except Exception as error:
        log_event(
            event_log,
            "preconditions_failed",
            run_id,
            {"reason": str(error)}
        )

        return {
            "success": False,
            "status": "rejected_preconditions",
            "injection": None,
            "cleanup": None,
            "recovery": None,
            "event_log": event_log
        }

    # 3. Execute injection and verify its effect
    try:
        injection_result = execute_command(
            command,
            mode=mode,
            mock_executor=mock_executor
        )

        log_event(
            event_log,
            "injection_completed",
            run_id,
            injection_result
        )

        if injection_result["success"] is not True:
            raise RuntimeError("Injection command failed")

        observed = observe_injection()

        injection_verification = verify_injection(
            expected_injection,
            observed
        )

        log_event(
            event_log,
            "injection_effect_verified",
            run_id,
            injection_verification
        )

        injection_verified = injection_verification["success"]

        if not injection_verified:
            raise RuntimeError("Injection effect not observed")

    except Exception as error:
        log_event(
            event_log,
            "injection_failed",
            run_id,
            {"reason": str(error)}
        )

    # 4. Always attempt cleanup after accepted preconditions
    try:
        cleanup_result = cleanup(
            network_state,
            remove_fault
        )

    except Exception as error:
        cleanup_result = {
            "success": False,
            "error": str(error),
            "network_healthy": False
        }

    log_event(
        event_log,
        "cleanup_completed",
        run_id,
        cleanup_result
    )

    # 5. Verify recovery
    try:
        if cleanup_result["success"] is True:
            observed = observe_recovery()

            recovery_result = verify_recovery(
                expected_recovery,
                observed
            )
        else:
            recovery_result = {
                "check": "recovery",
                "success": False,
                "mismatches": {
                    "cleanup": {
                        "expected": "success",
                        "observed": "failure"
                    }
                }
            }

        log_event(
            event_log,
            "recovery_verified",
            run_id,
            recovery_result
        )

    except Exception as error:
        recovery_result = {
            "check": "recovery",
            "success": False,
            "error": str(error)
        }

        log_event(
            event_log,
            "recovery_failed",
            run_id,
            recovery_result
        )

    # 6. Determine final status
    if (
        cleanup_result["success"] is not True
        or recovery_result["success"] is not True
    ):
        status = "rejected_no_recovery"

    elif (
        injection_result is None
        or injection_result["success"] is not True
        or injection_verified is not True
    ):
        status = "rejected_injection_failed"

    else:
        status = "accepted"

    # 7. Record final status
    log_event(
        event_log,
        "run_completed",
        run_id,
        {"status": status}
    )

    return {
        "success": status == "accepted",
        "status": status,
        "injection": injection_result,
        "cleanup": cleanup_result,
        "recovery": recovery_result,
        "event_log": event_log
    }
