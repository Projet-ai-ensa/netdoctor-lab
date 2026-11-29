"""
Command executor for NetDoctor Lab.

Supports dry-run and mock execution.
Real execution is disabled until laboratory validation.
"""


def execute_command(command, mode="dry-run", mock_executor=None):
    """
    Prepare or simulate the execution of a command.

    Parameters
    ----------
    command : list
        Command and its arguments.

    mode : str
        Execution mode: dry-run, mock or real.

    mock_executor : callable, optional
        Function used to simulate command execution.

    Returns
    -------
    dict
        Standardized execution report.
    """

    # 1. Validate command
    if not isinstance(command, list):
        raise TypeError("command must be a list")

    if not command:
        raise ValueError("command cannot be empty")

    if any(not isinstance(arg, str) or not arg for arg in command):
        raise ValueError(
            "Each command argument must be a non-empty string"
        )

    # 2. Validate mode
    if mode not in ["dry-run", "mock", "real"]:
        raise ValueError("Unsupported execution mode")

    # 3. Block real execution
    if mode == "real":
        raise PermissionError(
            "Real execution is disabled until lab validation"
        )

    # 4. Handle dry-run
    if mode == "dry-run":
        return {
            "mode": "dry-run",
            "command": command.copy(),
            "executed": False,
            "success": None,
            "returncode": None,
            "stdout": "",
            "stderr": ""
        }

    # 5. Validate mock executor
    if not callable(mock_executor):
        raise TypeError("mock_executor must be callable")

    # 6. Execute mock
    mock_result = mock_executor(command.copy())

    if not isinstance(mock_result, dict):
        raise TypeError("mock_executor must return a dictionary")

    required_fields = ["returncode", "stdout", "stderr"]

    if any(field not in mock_result for field in required_fields):
        raise ValueError("Invalid mock result")

    returncode = mock_result["returncode"]
    stdout = mock_result["stdout"]
    stderr = mock_result["stderr"]

    if type(returncode) is not int:
        raise TypeError("returncode must be an integer")

    if not isinstance(stdout, str) or not isinstance(stderr, str):
        raise TypeError("stdout and stderr must be strings")

    # 7. Return standardized report
    return {
        "mode": "mock",
        "command": command.copy(),
        "executed": False,
        "success": returncode == 0,
        "returncode": returncode,
        "stdout": stdout,
        "stderr": stderr
    }