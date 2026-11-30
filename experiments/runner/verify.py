"""
State verification for NetDoctor Lab experiments.

Provides checks for:
- Initial network preconditions.
- Expected fault injection effects.
- Network recovery after cleanup.

All checks currently operate on observed dictionaries.
"""


def verify_state(expected, observed, check_name):
    """
    Compare an expected state with an observed state.

    Parameters
    ----------
    expected : dict
        Expected state values.

    observed : dict
        Observed state values.

    check_name : str
        Name of the verification being performed.

    Returns
    -------
    dict
        Verification report with success status and mismatches.
    """

    # 1. Validate inputs
    if not isinstance(expected, dict):
        raise TypeError("expected must be a dictionary")

    if not expected:
        raise ValueError("expected cannot be empty")

    if not isinstance(observed, dict):
        raise TypeError("observed must be a dictionary")

    if not isinstance(check_name, str) or not check_name:
        raise ValueError("check_name must be a non-empty string")

    # 2. Compare expected and observed states
    mismatches = {}

    for key, expected_value in expected.items():
        if key not in observed or observed[key] != expected_value:
            mismatches[key] = {
                "expected": expected_value,
                "observed": observed.get(key)
            }

    # 3. Return verification report
    return {
        "check": check_name,
        "success": len(mismatches) == 0,
        "mismatches": mismatches
    }


def verify_preconditions(expected, observed):
    """Verify the initial network state."""
    return verify_state(expected, observed, "preconditions")


def verify_injection(expected, observed):
    """Verify that the expected fault effect was observed."""
    return verify_state(expected, observed, "injection")


def verify_recovery(expected, observed):
    """Verify that the network returned to its expected state."""
    return verify_state(expected, observed, "recovery")