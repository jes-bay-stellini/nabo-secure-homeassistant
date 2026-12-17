"""Ren logik uden netværk: hvilke Home Assistant-enheder er sensorer, og
hvordan oversættes deres tilstand til Nabo Secure-hændelser."""

from __future__ import annotations

from dataclasses import dataclass

OPENING_CLASSES = {"door", "window", "opening", "garage_door"}
MOTION_CLASSES = {"motion", "occupancy", "presence"}
SENSOR_CLASSES = OPENING_CLASSES | MOTION_CLASSES

# Tilstande hvor sensoren ikke ved noget — sendes aldrig som hændelse
NO_STATE = {"unavailable", "unknown", "", None}


@dataclass
class Sensor:
    entity_id: str
    kind: str
    name: str | None = None
    area: str | None = None
    device_id: str | None = None


def device_class_of(entity: dict | None, state: dict | None) -> str | None:
    """device_class fra tilstanden, ellers fra entity-registret."""
    if state:
        dc = (state.get("attributes") or {}).get("device_class")
        if dc:
            return dc
    if entity:
        return entity.get("device_class") or entity.get("original_device_class")
    return None


def is_sensor(entity_id: str, device_class: str | None) -> bool:
    return entity_id.startswith("binary_sensor.") and device_class in SENSOR_CLASSES


def event_for(kind: str, ha_state: str | None) -> str | None:
    """'on'/'off' → open/closed eller motion/clear. None hvis ukendt."""
    if ha_state not in ("on", "off"):
        return None
    triggered = ha_state == "on"
    if kind in MOTION_CLASSES:
        return "motion" if triggered else "clear"
    return "open" if triggered else "closed"


def event_for_change(kind: str, old_state: str | None, new_state: str | None) -> str | None:
    """Kun ægte skift mellem on og off giver en hændelse.

    Når en sensor kommer tilbage fra 'unavailable' (genstart, svagt signal),
    sendes intet — ellers kunne en genstart af Home Assistant udløse alarmen.
    """
    if old_state in NO_STATE or new_state in NO_STATE or old_state == new_state:
        return None
    return event_for(kind, new_state)


def battery_value(state: str | None) -> int | None:
    try:
        n = round(float(state))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= 100 else None


def build_sensors(
    entities: list[dict],
    devices: list[dict],
    areas: list[dict],
    states: list[dict],
) -> tuple[dict[str, Sensor], dict[str, str]]:
    """Returnerer (sensorer pr. entity_id, batteri-entity_id pr. device_id)."""
    area_names = {a["area_id"]: a.get("name") for a in areas}
    device_by_id = {d["id"]: d for d in devices}
    entity_by_id = {e["entity_id"]: e for e in entities}
    state_by_id = {s["entity_id"]: s for s in states}

    battery_by_device: dict[str, str] = {}
    for e in entities:
        if e.get("disabled_by") or not e.get("device_id"):
            continue
        if not e["entity_id"].startswith("sensor."):
            continue
        if device_class_of(e, state_by_id.get(e["entity_id"])) == "battery":
            battery_by_device.setdefault(e["device_id"], e["entity_id"])

    sensors: dict[str, Sensor] = {}
    for entity_id in set(entity_by_id) | set(state_by_id):
        entity = entity_by_id.get(entity_id)
        state = state_by_id.get(entity_id)
        if entity and entity.get("disabled_by"):
            continue
        kind = device_class_of(entity, state)
        if not is_sensor(entity_id, kind):
            continue

        device_id = entity.get("device_id") if entity else None
        device = device_by_id.get(device_id) if device_id else None
        area_id = (entity or {}).get("area_id") or (device or {}).get("area_id")

        name = (state or {}).get("attributes", {}).get("friendly_name")
        if not name and entity:
            name = entity.get("name") or entity.get("original_name")
        if not name and device:
            name = device.get("name_by_user") or device.get("name")

        sensors[entity_id] = Sensor(
            entity_id=entity_id,
            kind=kind,  # type: ignore[arg-type]
            name=name,
            area=area_names.get(area_id) if area_id else None,
            device_id=device_id,
        )
    return sensors, battery_by_device
