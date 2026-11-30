def cleanup(network_state, remove_fault):
    """
    Restore all active network faults.

    Parameters
    ----------
    network_state : dict
        Simulated network state.

    remove_fault : callable
        Function that restores one fault.
        Must return True when restoration succeeds.

    Returns
    -------
    dict
        Cleanup execution report.
    """

    # 1. Validate inputs
    if not isinstance(network_state, dict):
        raise TypeError("network_state must be a dictionary")

    if not callable(remove_fault):
        raise TypeError("remove_fault must be callable")

    if "active_faults" not in network_state:
        raise ValueError("Missing active_faults")

    active_faults = network_state["active_faults"]

    if not isinstance(active_faults, list):
        raise TypeError("active_faults must be a list")

    if any(not isinstance(fault, str) or not fault
           for fault in active_faults):
        raise ValueError("Each fault must be a non-empty string")

    # 2. Initialize report
    restored = []
    failed = []

    # 3. Restore active faults
    for fault in list(active_faults):

        try:
            success = remove_fault(fault)

            if success is not True:
                raise RuntimeError(
                    f"Restoration not confirmed for {fault}"
                )

            active_faults.remove(fault)
            restored.append(fault)

        except Exception as error:

            failed.append({
                "fault": fault,
                "error": str(error)
            })

    # 4. Update network state
    network_healthy = len(active_faults) == 0

    network_state["network_healthy"] = network_healthy

    # 5. Return execution report
    return {
        "success": len(failed) == 0,
        "restored": restored,
        "failed": failed,
        "remaining_faults": list(active_faults),
        "network_healthy": network_healthy
    }