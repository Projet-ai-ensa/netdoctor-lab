import pytest

from experiments.runner.run import run_experiment


def create_common_inputs():
    network_state = {
        "active_faults": [],
        "network_healthy": True
    }

    expected_preconditions = {
        "network_healthy": True,
        "active_faults": []
    }

    expected_injection = {
        "network_healthy": False,
        "active_faults": ["packet_loss"]
    }

    expected_recovery = {
        "network_healthy": True,
        "active_faults": []
    }

    def observe_preconditions():
        return {
            "network_healthy": True,
            "active_faults": []
        }

    def observe_injection():
        return {
            "network_healthy": False,
            "active_faults": ["packet_loss"]
        }

    def observe_recovery():
        return {
            "network_healthy": True,
            "active_faults": []
        }

    def mock_injector(command):
        network_state["active_faults"] = ["packet_loss"]
        network_state["network_healthy"] = False

        return {
            "returncode": 0,
            "stdout": "Packet loss simulated",
            "stderr": ""
        }

    def mock_remove_fault(fault):
        return True

    return {
        "network_state": network_state,
        "expected_preconditions": expected_preconditions,
        "expected_injection": expected_injection,
        "expected_recovery": expected_recovery,
        "observe_preconditions": observe_preconditions,
        "observe_injection": observe_injection,
        "observe_recovery": observe_recovery,
        "mock_injector": mock_injector,
        "mock_remove_fault": mock_remove_fault
    }


def execute_test_experiment(inputs, **overrides):
    arguments = {
        "run_id": "test_run",
        "command": ["simulate", "packet_loss", "link_1"],
        "mode": "mock",
        "expected_preconditions": inputs["expected_preconditions"],
        "observe_preconditions": inputs["observe_preconditions"],
        "expected_injection": inputs["expected_injection"],
        "observe_injection": inputs["observe_injection"],
        "expected_recovery": inputs["expected_recovery"],
        "observe_recovery": inputs["observe_recovery"],
        "network_state": inputs["network_state"],
        "remove_fault": inputs["mock_remove_fault"],
        "mock_executor": inputs["mock_injector"]
    }

    arguments.update(overrides)

    return run_experiment(**arguments)


def test_successful_experiment():
    inputs = create_common_inputs()

    result = execute_test_experiment(inputs)

    assert result["success"] is True
    assert result["status"] == "accepted"
    assert result["cleanup"]["success"] is True
    assert result["recovery"]["success"] is True
    assert inputs["network_state"]["active_faults"] == []


def test_preconditions_failure():
    inputs = create_common_inputs()
    injection_called = False

    def observe_bad_preconditions():
        return {
            "network_healthy": False,
            "active_faults": []
        }

    def injector(command):
        nonlocal injection_called
        injection_called = True
        return {"returncode": 0, "stdout": "", "stderr": ""}

    result = execute_test_experiment(
        inputs,
        observe_preconditions=observe_bad_preconditions,
        mock_executor=injector
    )

    assert result["status"] == "rejected_preconditions"
    assert result["success"] is False
    assert injection_called is False
    assert result["cleanup"] is None


def test_injection_command_failure():
    inputs = create_common_inputs()

    def failed_injector(command):
        return {
            "returncode": 1,
            "stdout": "",
            "stderr": "Simulated injection failure"
        }

    result = execute_test_experiment(
        inputs,
        mock_executor=failed_injector
    )

    assert result["status"] == "rejected_injection_failed"
    assert result["success"] is False
    assert result["cleanup"]["success"] is True
    assert result["recovery"]["success"] is True


def test_injection_effect_not_observed():
    inputs = create_common_inputs()

    def observe_no_effect():
        return {
            "network_healthy": True,
            "active_faults": []
        }

    def injector(command):
        return {
            "returncode": 0,
            "stdout": "Command executed",
            "stderr": ""
        }

    result = execute_test_experiment(
        inputs,
        observe_injection=observe_no_effect,
        mock_executor=injector
    )

    assert result["status"] == "rejected_injection_failed"
    assert result["success"] is False
    assert result["injection"]["success"] is True
    assert result["cleanup"]["success"] is True
    assert result["recovery"]["success"] is True


def test_cleanup_failure():
    inputs = create_common_inputs()

    def failed_cleanup(fault):
        return False

    result = execute_test_experiment(
        inputs,
        remove_fault=failed_cleanup
    )

    assert result["status"] == "rejected_no_recovery"
    assert result["success"] is False
    assert result["cleanup"]["success"] is False
    assert result["recovery"]["success"] is False
    assert "packet_loss" in inputs["network_state"]["active_faults"]


def test_recovery_observation_error():
    inputs = create_common_inputs()

    def failed_observation():
        raise RuntimeError("Simulated recovery observation error")

    result = execute_test_experiment(
        inputs,
        observe_recovery=failed_observation
    )

    assert result["status"] == "rejected_no_recovery"
    assert result["success"] is False
    assert result["cleanup"]["success"] is True
    assert result["recovery"]["success"] is False
    assert "error" in result["recovery"]
    assert inputs["network_state"]["active_faults"] == []