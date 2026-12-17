import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nabo_secure" / "app"))

from mapping import battery_value, build_sensors, event_for, event_for_change  # noqa: E402


def test_event_for_door_and_motion():
    assert event_for("door", "on") == "open"
    assert event_for("window", "off") == "closed"
    assert event_for("motion", "on") == "motion"
    assert event_for("occupancy", "off") == "clear"
    assert event_for("door", "unavailable") is None


def test_change_ignores_unavailable_and_repeats():
    assert event_for_change("door", "off", "on") == "open"
    assert event_for_change("door", "unavailable", "on") is None
    assert event_for_change("door", "on", "unavailable") is None
    assert event_for_change("door", None, "on") is None
    assert event_for_change("door", "on", "on") is None


def test_battery_value():
    assert battery_value("87.4") == 87
    assert battery_value("unavailable") is None
    assert battery_value("140") is None


def test_build_sensors_names_areas_and_battery():
    areas = [{"area_id": "entre", "name": "Entré"}, {"area_id": "stue", "name": "Stue"}]
    devices = [{"id": "dev1", "name": "Eve Door", "name_by_user": None, "area_id": "entre"}]
    entities = [
        {"entity_id": "binary_sensor.eve_door", "device_id": "dev1", "area_id": None,
         "original_device_class": "door", "disabled_by": None},
        {"entity_id": "sensor.eve_door_battery", "device_id": "dev1", "area_id": None,
         "original_device_class": "battery", "disabled_by": None},
        {"entity_id": "binary_sensor.motion", "device_id": None, "area_id": "stue",
         "original_device_class": "motion", "disabled_by": None},
        {"entity_id": "binary_sensor.off_one", "device_id": None, "area_id": None,
         "original_device_class": "door", "disabled_by": "user"},
        {"entity_id": "binary_sensor.problem", "device_id": "dev1", "area_id": None,
         "original_device_class": "problem", "disabled_by": None},
    ]
    states = [
        {"entity_id": "binary_sensor.eve_door", "state": "off",
         "attributes": {"device_class": "door", "friendly_name": "Hoveddør"}},
        {"entity_id": "sensor.eve_door_battery", "state": "92", "attributes": {"device_class": "battery"}},
        {"entity_id": "binary_sensor.motion", "state": "off",
         "attributes": {"device_class": "motion", "friendly_name": "Bevægelse stue"}},
        {"entity_id": "binary_sensor.window_no_registry", "state": "off",
         "attributes": {"device_class": "window", "friendly_name": "Vindue"}},
    ]
    sensors, battery = build_sensors(entities, devices, areas, states)
    assert set(sensors) == {"binary_sensor.eve_door", "binary_sensor.motion", "binary_sensor.window_no_registry"}
    door = sensors["binary_sensor.eve_door"]
    assert (door.name, door.area, door.kind) == ("Hoveddør", "Entré", "door")
    assert sensors["binary_sensor.motion"].area == "Stue"
    assert battery == {"dev1": "sensor.eve_door_battery"}
