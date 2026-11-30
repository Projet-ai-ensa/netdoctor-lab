from pathlib import Path

import yaml


SCENARIOS_DIR = Path(__file__).resolve().parents[1] / "scenarios"

SIMULATION_LINKS = {"r1_r2", "r1_r3", "r2_r3"}
SIMULATION_LOSS_LEVELS = {2, 5, 10, 20}


def validate_scenario(scenario):
    """Validate the general structure of a scenario."""

    if not isinstance(scenario, dict):
        return False, "Scenario must be a dictionary"

    required_fields = [
        "scenario_id",
        "description",
        "mode",
        "fault",
        "expected_state",
        "cleanup",
        "expected_recovery",
    ]

    for field in required_fields:
        if field not in scenario:
            return False, f"Missing field: {field}"

    if scenario["mode"] != "simulated":
        return False, "Unsupported mode"

    if not isinstance(scenario["fault"], dict):
        return False, "fault must be a dictionary"

    if not isinstance(scenario["expected_state"], dict):
        return False, "expected_state must be a dictionary"

    if not isinstance(scenario["cleanup"], dict):
        return False, "cleanup must be a dictionary"

    if not isinstance(scenario["cleanup"].get("required"), bool):
        return False, "cleanup.required must be boolean"

    if not isinstance(scenario["expected_recovery"], dict):
        return False, "expected_recovery must be a dictionary"

    return True, "Scenario structure is valid"


def validate_scenario_rules(scenario):
    """Validate scenario-specific business rules."""

    scenario_id = scenario["scenario_id"]
    fault_type = scenario["fault"]["type"]
    expected_state = scenario["expected_state"]
    recovery = scenario["expected_recovery"]

    if scenario_id == "healthy":

        if fault_type != "none":
            return False, "Healthy scenario must have no fault"

        if scenario["fault"].get("parameters", {}) not in ({}, None):
            return False, "Healthy scenario must not define fault parameters"

        if expected_state.get("network_status") != "healthy":
            return False, "Healthy network expected"

        if expected_state.get("link_status") != "up":
            return False, "Link must be up"

        if expected_state.get("packet_loss_percent") != 0:
            return False, "Packet loss must be 0"

        if scenario["cleanup"]["required"] is not False:
            return False, "Cleanup must not be required"

    elif scenario_id == "packet_loss":

        if fault_type != "packet_loss":
            return False, "Invalid fault type"

        parameters = scenario["fault"].get("parameters")

        if not isinstance(parameters, dict):
            return False, "fault.parameters must be a dictionary"

        loss = parameters.get("loss_percent")

        if type(loss) is not int or loss not in SIMULATION_LOSS_LEVELS:
            return False, "loss_percent must be one of 2, 5, 10, 20"

        target = parameters.get("target_link_id")

        if target not in SIMULATION_LINKS:
            return False, "Invalid or missing target_link_id"

        if expected_state.get("network_status") != "degraded":
            return False, "Network must be degraded"

        if expected_state.get("link_status") != "up":
            return False, "Link must remain up"

        if expected_state.get("packet_loss_percent") != loss:
            return False, "Expected packet loss does not match injected loss"

        if scenario["cleanup"]["required"] is not True:
            return False, "Cleanup must be required"

    elif scenario_id == "link_down":

        if fault_type != "link_down":
            return False, "Invalid fault type"

        parameters = scenario["fault"].get("parameters")

        if not isinstance(parameters, dict):
            return False, "fault.parameters must be a dictionary"

        target = parameters.get("target_link_id")

        if target not in SIMULATION_LINKS:
            return False, "Invalid or missing target_link_id"

        if expected_state.get("network_status") != "degraded":
            return False, "Network must be degraded"

        if expected_state.get("link_status") != "down":
            return False, "Link must be down"

        if scenario["cleanup"]["required"] is not True:
            return False, "Cleanup must be required"

    else:
        return False, "Unknown scenario_id"

    if recovery.get("network_status") != "healthy":
        return False, "Recovery must restore healthy network"

    if recovery.get("link_status") != "up":
        return False, "Recovery must restore link"

    if scenario_id == "packet_loss":
        if recovery.get("packet_loss_percent") != 0:
            return False, "Recovery must restore packet loss to 0"

    return True, "Scenario rules are valid"


def load_scenario(filename):
    """Load and validate a YAML experiment scenario."""

    if not isinstance(filename, str) or not filename:
        raise ValueError("filename must be a non-empty string")

    if Path(filename).name != filename:
        raise ValueError("Only scenario filenames are allowed")

    file_path = SCENARIOS_DIR / filename

    if not file_path.is_file():
        raise FileNotFoundError(f"Scenario file not found: {filename}")

    with open(file_path, "r", encoding="utf-8") as file:
        scenario = yaml.safe_load(file)

    valid, message = validate_scenario(scenario)

    if not valid:
        raise ValueError(message)

    valid, message = validate_scenario_rules(scenario)

    if not valid:
        raise ValueError(message)

    return scenario