import pytest

from experiments.runner.injectors import (
    inject_packet_loss,
    inject_link_down,
    remove_fault
)

from experiments.runner.cleanup import cleanup


@pytest.fixture
def network_state():
    return {
        "network_status": "healthy",
        "link_status": "up",
        "packet_loss_percent": 0,
        "active_faults": [],
        "fault_snapshots": {}
    }


def test_inject_packet_loss(network_state):
    result = inject_packet_loss(network_state, 20)

    assert result["success"] is True
    assert result["fault"] == "packet_loss"
    assert network_state["network_status"] == "degraded"
    assert network_state["packet_loss_percent"] == 20
    assert "packet_loss" in network_state["active_faults"]


def test_inject_packet_loss_invalid_value(network_state):
    with pytest.raises(ValueError):
        inject_packet_loss(network_state, 0)


def test_inject_packet_loss_duplicate(network_state):
    inject_packet_loss(network_state, 20)

    with pytest.raises(ValueError):
        inject_packet_loss(network_state, 30)


def test_inject_link_down(network_state):
    result = inject_link_down(network_state, "link_test_01")

    assert result["success"] is True
    assert result["fault"] == "link_down"
    assert network_state["link_status"] == "down"
    assert network_state["network_status"] == "degraded"
    assert "link_down" in network_state["active_faults"]


def test_inject_link_down_invalid_id(network_state):
    with pytest.raises(ValueError):
        inject_link_down(network_state, "")


def test_inject_link_down_duplicate(network_state):
    inject_link_down(network_state, "link_test_01")

    with pytest.raises(ValueError):
        inject_link_down(network_state, "link_test_02")


def test_remove_packet_loss(network_state):
    inject_packet_loss(network_state, 20)

    result = cleanup(
        network_state,
        lambda fault: remove_fault(fault, network_state)
    )

    assert result["success"] is True
    assert network_state["packet_loss_percent"] == 0
    assert network_state["network_status"] == "healthy"
    assert network_state["active_faults"] == []


def test_remove_link_down(network_state):
    inject_link_down(network_state, "link_test_01")

    result = cleanup(
        network_state,
        lambda fault: remove_fault(fault, network_state)
    )

    assert result["success"] is True
    assert network_state["link_status"] == "up"
    assert network_state["network_status"] == "healthy"
    assert network_state["active_faults"] == []