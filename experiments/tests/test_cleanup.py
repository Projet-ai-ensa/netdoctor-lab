
import pytest

from experiments.runner.cleanup import cleanup


def create_network_state(faults):
    """Create a simulated network state."""
    return {
        "active_faults": list(faults),
        "network_healthy": len(faults) == 0
    }


def test_cleanup_restores_all_faults():
    """All active faults must be restored."""
    state = create_network_state(
        ["packet_loss", "link_down"]
    )

    calls = []

    def mock_remove_fault(fault):
        calls.append(fault)
        return True

    result = cleanup(state, mock_remove_fault)

    assert result["success"] is True
    assert result["restored"] == [
        "packet_loss", "link_down"
    ]
    assert result["failed"] == []
    assert result["remaining_faults"] == []
    assert result["network_healthy"] is True
    assert len(calls) == 2


def test_cleanup_is_idempotent():
    """A second cleanup must not restore faults again."""
    state = create_network_state(["packet_loss"])

    calls = []

    def mock_remove_fault(fault):
        calls.append(fault)
        return True

    first_result = cleanup(state, mock_remove_fault)
    second_result = cleanup(state, mock_remove_fault)

    assert first_result["success"] is True
    assert second_result["success"] is True
    assert second_result["restored"] == []
    assert second_result["remaining_faults"] == []
    assert len(calls) == 1


def test_cleanup_continues_after_restoration_error():
    """One failed restoration must not prevent other restorations."""
    state = create_network_state(
        ["packet_loss", "link_down"]
    )

    def mock_remove_fault(fault):
        if fault == "packet_loss":
            raise RuntimeError("Simulated restoration error")
        return True

    result = cleanup(state, mock_remove_fault)

    assert result["success"] is False
    assert result["restored"] == ["link_down"]
    assert len(result["failed"]) == 1
    assert result["failed"][0]["fault"] == "packet_loss"
    assert result["remaining_faults"] == ["packet_loss"]
    assert result["network_healthy"] is False


def test_cleanup_runs_after_exception():
    """Cleanup must run even if an operation raises an exception."""
    state = create_network_state(["packet_loss"])

    calls = []

    def mock_remove_fault(fault):
        calls.append(fault)
        return True

    with pytest.raises(RuntimeError, match="Simulated interruption"):
        try:
            raise RuntimeError("Simulated interruption")
        finally:
            result = cleanup(state, mock_remove_fault)

    assert result["success"] is True
    assert result["restored"] == ["packet_loss"]
    assert state["active_faults"] == []
    assert state["network_healthy"] is True
    assert calls == ["packet_loss"]
