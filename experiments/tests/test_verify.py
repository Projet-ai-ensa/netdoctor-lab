import pytest

from experiments.runner.verify import (
    verify_state,
    verify_preconditions,
    verify_injection,
    verify_recovery
)


# 1. Normal cases

def test_verify_state_success():
    expected = {"connectivity": True, "ospf_neighbors": 2}
    observed = {"connectivity": True, "ospf_neighbors": 2}

    result = verify_state(expected, observed, "test")

    assert result["success"] is True
    assert result["mismatches"] == {}


def test_verify_state_detects_mismatch():
    expected = {"ospf_neighbors": 2}
    observed = {"ospf_neighbors": 1}

    result = verify_state(expected, observed, "test")

    assert result["success"] is False
    assert result["mismatches"]["ospf_neighbors"] == {
        "expected": 2,
        "observed": 1
    }


def test_verify_preconditions():
    state = {"connectivity": True}

    result = verify_preconditions(state, state.copy())

    assert result["check"] == "preconditions"
    assert result["success"] is True


def test_verify_injection():
    expected = {"packet_loss": True}
    observed = {"packet_loss": True}

    result = verify_injection(expected, observed)

    assert result["check"] == "injection"
    assert result["success"] is True


def test_verify_recovery():
    state = {"connectivity": True, "interface_up": True}

    result = verify_recovery(state, state.copy())

    assert result["check"] == "recovery"
    assert result["success"] is True


# 2. Error cases

def test_expected_must_be_dictionary():
    with pytest.raises(TypeError, match="expected must be a dictionary"):
        verify_state(["invalid"], {}, "test")


def test_expected_cannot_be_empty():
    with pytest.raises(ValueError, match="expected cannot be empty"):
        verify_state({}, {}, "test")


def test_observed_must_be_dictionary():
    with pytest.raises(TypeError, match="observed must be a dictionary"):
        verify_state({"connectivity": True}, ["invalid"], "test")


def test_check_name_must_be_non_empty_string():
    with pytest.raises(ValueError, match="check_name must be a non-empty string"):
        verify_state({"connectivity": True}, {}, "")


def test_missing_observed_key_is_detected():
    result = verify_recovery(
        {"connectivity": True},
        {}
    )

    assert result["success"] is False
    assert "connectivity" in result["mismatches"]