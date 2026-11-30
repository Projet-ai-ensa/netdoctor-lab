def inject_packet_loss(network_state, loss_percent):
    if not isinstance(network_state, dict):
        raise TypeError("network_state must be a dictionary")

    if (
        not isinstance(loss_percent, (int, float))
        or isinstance(loss_percent, bool)
        or not 0 < loss_percent <= 100
    ):
        raise ValueError("loss_percent must be between 0 and 100")

    if "active_faults" not in network_state:
        raise ValueError("Missing active_faults")

    if "fault_snapshots" not in network_state:
        raise ValueError("Missing fault_snapshots")

    if "packet_loss" in network_state["active_faults"]:
        raise ValueError("Packet loss is already active")

    network_state["fault_snapshots"]["packet_loss"] = {
        "network_status": network_state["network_status"],
        "packet_loss_percent": network_state["packet_loss_percent"]
    }

    network_state["packet_loss_percent"] = loss_percent
    network_state["network_status"] = "degraded"
    network_state["active_faults"].append("packet_loss")

    return {
        "success": True,
        "fault": "packet_loss",
        "loss_percent": loss_percent
    }


def inject_link_down(network_state, target_link_id):
    if not isinstance(network_state, dict):
        raise TypeError("network_state must be a dictionary")

    if not isinstance(target_link_id, str) or not target_link_id.strip():
        raise ValueError("target_link_id must be a non-empty string")

    if "active_faults" not in network_state:
        raise ValueError("Missing active_faults")

    if "fault_snapshots" not in network_state:
        raise ValueError("Missing fault_snapshots")

    if "link_down" in network_state["active_faults"]:
        raise ValueError("Link down fault is already active")

    network_state["fault_snapshots"]["link_down"] = {
        "network_status": network_state["network_status"],
        "link_status": network_state["link_status"],
        "target_link_id": target_link_id
    }

    network_state["link_status"] = "down"
    network_state["network_status"] = "degraded"
    network_state["active_faults"].append("link_down")

    return {
        "success": True,
        "fault": "link_down",
        "target_link_id": target_link_id
    }


def remove_fault(fault, network_state):
    if not isinstance(network_state, dict):
        raise TypeError("network_state must be a dictionary")

    snapshots = network_state.get("fault_snapshots")

    if not isinstance(snapshots, dict):
        raise ValueError("Missing or invalid fault_snapshots")

    if fault not in snapshots:
        return False

    snapshot = snapshots[fault]

    if fault == "packet_loss":
        network_state["packet_loss_percent"] = snapshot["packet_loss_percent"]
        network_state["network_status"] = snapshot["network_status"]

    elif fault == "link_down":
        network_state["link_status"] = snapshot["link_status"]
        network_state["network_status"] = snapshot["network_status"]

    else:
        return False

    del snapshots[fault]

    return True