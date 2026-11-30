import pytest

from experiments.runner import scenario_loader


def test_load_healthy_scenario():
    scenario = scenario_loader.load_scenario("healthy.yaml")

    assert scenario["scenario_id"] == "healthy"
    assert scenario["fault"]["type"] == "none"


def test_load_packet_loss_scenario():
    scenario = scenario_loader.load_scenario("packet_loss.yaml")

    assert scenario["scenario_id"] == "packet_loss"
    assert scenario["fault"]["type"] == "packet_loss"
    assert scenario["fault"]["parameters"]["loss_percent"] in {2, 5, 10, 20}
    assert scenario["fault"]["parameters"]["target_link_id"] in {
        "r1_r2", "r1_r3", "r2_r3"
    }


def test_link_down_without_target_is_rejected():
    from experiments.runner.scenario_loader import validate_scenario_rules

    scenario = {
        "scenario_id": "link_down",
        "fault": {
            "type": "link_down",
            "parameters": {}
        },
        "expected_state": {
            "network_status": "degraded",
            "link_status": "down"
        },
        "expected_recovery": {},
        "cleanup": {
            "required": True
        }
    }

    valid, message = validate_scenario_rules(scenario)

    assert valid is False
    assert message == "Invalid or missing target_link_id"

def test_missing_file_is_rejected():
    with pytest.raises(FileNotFoundError):
        scenario_loader.load_scenario("inexistant.yaml")


def test_invalid_yaml_is_rejected(tmp_path):
    scenario_file = tmp_path / "invalid.yaml"
    scenario_file.write_text("scenario_id: [invalid", encoding="utf-8")

    with pytest.raises(ValueError):
        scenario_loader.load_scenario(scenario_file)


def test_invalid_structure_is_rejected(tmp_path):
    scenario_file = tmp_path / "invalid_structure.yaml"
    scenario_file.write_text("scenario_id: test", encoding="utf-8")

    with pytest.raises(ValueError):
        scenario_loader.load_scenario(scenario_file)


def test_invalid_packet_loss_value_is_rejected(tmp_path):
    scenario_file = tmp_path / "invalid_loss.yaml"
    scenario_file.write_text(
        """
scenario_id: packet_loss
mode: simulated
fault:
  type: packet_loss
  parameters:
    loss_percent: -20
    target_link_id: r1_r3
expected_state:
  network_status: degraded
  link_status: up
cleanup:
  required: true
""",
        encoding="utf-8"
    )

    with pytest.raises(ValueError):
        scenario_loader.load_scenario(scenario_file)