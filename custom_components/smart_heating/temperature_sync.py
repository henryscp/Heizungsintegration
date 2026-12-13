"""Validation helpers for writing a room sensor to a thermostat input."""


def supports_external_temperature_source(entity_id: str, options, name: str = "") -> bool:
    """Recognize thermostat sensor selectors without matching unrelated external-mode selects."""
    available = {str(option) for option in (options or [])}
    if "remote_temperature" in available:
        return True
    label = f"{entity_id} {name}".lower()
    return "external" in available and "temperature" in label and (
        "sensor" in label or "source" in label
    )


def prepare_temperature_sync(sensor, target) -> tuple[str, float | None]:
    """Return a safe rounded Celsius value, or a status explaining why not."""
    if sensor is None or sensor.state in ("unknown", "unavailable"):
        return "sensor_unavailable", None
    if target is None or target.state in ("unknown", "unavailable"):
        return "target_unavailable", None

    sensor_attrs = sensor.attributes
    target_attrs = target.attributes
    if sensor_attrs.get("unit_of_measurement") not in ("°C", "C", "℃"):
        return "sensor_unit_invalid", None
    if target_attrs.get("unit_of_measurement") not in ("°C", "C", "℃"):
        return "target_unit_invalid", None
    target_class = target_attrs.get("device_class")
    if target.entity_id.startswith("number.") and target_class != "temperature":
        return "target_not_temperature", None
    if target.entity_id.startswith("input_number.") and target_class not in (None, "temperature"):
        return "target_not_temperature", None
    if not target.entity_id.startswith(("number.", "input_number.")):
        return "target_not_temperature", None

    try:
        temperature = float(sensor.state)
        current_target = float(target.state)
        minimum = float(target_attrs.get("min", 0))
        maximum = float(target_attrs.get("max", 100))
        step = float(target_attrs.get("step", 0.1))
    except (TypeError, ValueError):
        return "value_invalid", None
    if not -60 <= temperature <= 70 or step <= 0 or minimum > maximum:
        return "value_invalid", None
    if not minimum <= temperature <= maximum:
        return "outside_target_range", None

    rounded = round(temperature / step) * step
    precision = max(0, min(4, len(str(step).partition(".")[2].rstrip("0"))))
    rounded = round(rounded, precision)
    tolerance = max(step / 2, 0.05)
    if abs(current_target - rounded) < tolerance:
        return "already_current", rounded
    return "ready", rounded
