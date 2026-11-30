
import pytest
import yaml

from experiments.runner import scenario_loader


def test_load_healthy_scenario():
    scenario = scenario_loader.load_scenario("healthy.yaml")

    assert scenario["scenario_id"] == "healthy"
    assert scenario["fault"]["type"] == "none"
    assert scenario["cleanup"]["required"] is False


def test_load_packet_loss_scenario():
    scenario = scenario_loader.load_scenario("packet_loss.yaml")

    assert scenario["scenario_id"] == "packet_loss"
    assert scenario["fault"]["type"] == "packet_loss"
    assert scenario["fault"]["parameters"]["loss_percent"] == 20


def test_link_down_without_target_is_rejected():
    with pytest.raises(ValueError, match="target_link_id is not defined"):
        scenario_loader.load_scenario("link_down.yaml")


def test_missing_file_is_rejected():
    with pytest.raises(FileNotFoundError):
        scenario_loader.load_scenario("unknown.yaml")


def test_invalid_yaml_is_rejected(tmp_path, monkeypatch):
    invalid_file = tmp_path / "invalid.yaml"
    invalid_file.write_text(
        "scenario_id: invalid\n  fault: [",
        encoding="utf-8"
    )

    monkeypatch.setattr(
        scenario_loader,
        "SCENARIOS_DIR",
        tmp_path
    )

    with pytest.raises(yaml.YAMLError):
        scenario_loader.load_scenario("invalid.yaml")


def test_invalid_structure_is_rejected(tmp_path, monkeypatch):
    invalid_file = tmp_path / "invalid.yaml"
    invalid_file.write_text(
        "scenario_id: invalid\n",
        encoding="utf-8"
    )

    monkeypatch.setattr(
        scenario_loader,
        "SCENARIOS_DIR",
        tmp_path
    )

    with pytest.raises(ValueError, match="Missing field"):
        scenario_loader.load_scenario("invalid.yaml")


def test_invalid_packet_loss_value_is_rejected(tmp_path, monkeypatch):
    invalid_file = tmp_path / "packet_loss.yaml"

    invalid_file.write_text(
        """
scenario_id: packet_loss
description: Invalid packet loss
mode: simulated
fault:
  type: packet_loss
  parameters:
    loss_percent: -20
expected_state:
  network_status: degraded
  link_status: up
  packet_loss_percent: -20
cleanup:
  required: true
expected_recovery:
  network_status: healthy
  link_status: up
  packet_loss_percent: 0
""",
        encoding="utf-8"
    )

    monkeypatch.setattr(
        scenario_loader,
        "SCENARIOS_DIR",
        tmp_path
    )

    with pytest.raises(ValueError, match="loss_percent"):
        scenario_loader.load_scenario("packet_loss.yaml")
