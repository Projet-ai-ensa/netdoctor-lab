import pytest

from experiments.runner.command_executor import execute_command


def mock_success(command):
    return {
        "returncode": 0,
        "stdout": "Simulated success",
        "stderr": ""
    }


def mock_failure(command):
    return {
        "returncode": 1,
        "stdout": "",
        "stderr": "Simulated failure"
    }


def test_dry_run_does_not_execute_command():
    command = ["ping", "-n", "4", "127.0.0.1"]

    result = execute_command(command, mode="dry-run")

    assert result["mode"] == "dry-run"
    assert result["command"] == command
    assert result["executed"] is False
    assert result["success"] is None
    assert result["returncode"] is None


def test_mock_success():
    command = ["ipconfig"]

    result = execute_command(
        command,
        mode="mock",
        mock_executor=mock_success
    )

    assert result["mode"] == "mock"
    assert result["executed"] is False
    assert result["success"] is True
    assert result["returncode"] == 0
    assert result["stdout"] == "Simulated success"
    assert result["stderr"] == ""


def test_mock_failure():
    command = ["tracert", "127.0.0.1"]

    result = execute_command(
        command,
        mode="mock",
        mock_executor=mock_failure
    )

    assert result["success"] is False
    assert result["returncode"] == 1
    assert result["stderr"] == "Simulated failure"


def test_empty_command():
    with pytest.raises(ValueError, match="command cannot be empty"):
        execute_command([], mode="dry-run")


def test_command_must_be_a_list():
    with pytest.raises(TypeError, match="command must be a list"):
        execute_command("ipconfig", mode="dry-run")


def test_unsupported_mode():
    with pytest.raises(ValueError, match="Unsupported execution mode"):
        execute_command(["ipconfig"], mode="unknown")


def test_real_mode_is_blocked():
    with pytest.raises(PermissionError, match="Real execution is disabled"):
        execute_command(["ipconfig"], mode="real")


def test_mock_executor_is_required():
    with pytest.raises(TypeError, match="mock_executor must be callable"):
        execute_command(["ipconfig"], mode="mock")


def test_mock_result_must_be_a_dictionary():
    def invalid_mock(command):
        return "Invalid result"

    with pytest.raises(TypeError, match="must return a dictionary"):
        execute_command(
            ["ipconfig"],
            mode="mock",
            mock_executor=invalid_mock
        )


def test_mock_result_must_contain_required_fields():
    def incomplete_mock(command):
        return {"returncode": 0, "stdout": "Success"}

    with pytest.raises(ValueError, match="Invalid mock result"):
        execute_command(
            ["ipconfig"],
            mode="mock",
            mock_executor=incomplete_mock
        )


def test_mock_exception_is_propagated():
    def failing_mock(command):
        raise RuntimeError("Simulated execution error")

    with pytest.raises(RuntimeError, match="Simulated execution error"):
        execute_command(
            ["ipconfig"],
            mode="mock",
            mock_executor=failing_mock
        )