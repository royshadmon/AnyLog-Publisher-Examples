#!/usr/bin/env python3
"""Deterministic bottling-line incident.

The simulated cause is local to this module and to validate_scenario.py.
Payloads, MQTT topics, and metadata policies do not carry it.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

# Generator-only. validate_scenario.py checks that this string is not published.
SIMULATED_CAUSE = "shared_compressed_air_pressure_drop"

LEAK_KEYS = ("root_cause", "fault_injected", "affected_by_line_3")

COMMON_COLUMNS: tuple[tuple[str, str], ...] = (
    ("timestamp", "timestamp"),
    ("scenario_id", "str"),
    ("event_id", "str"),
    ("data_label", "str"),
    ("plant_timezone", "str"),
    ("site", "str"),
    ("line", "str"),
    ("asset", "str"),
)


@dataclass(frozen=True)
class Source:
    name: str
    node: str
    topic: str
    table: str
    uns: str
    asset: str
    line: str
    columns: tuple[tuple[str, str], ...]

    @property
    def where(self) -> str:
        return f"line = '{self.line}' and asset = '{self.asset}'"


def _cols(*extra: tuple[str, str]) -> tuple[tuple[str, str], ...]:
    return COMMON_COLUMNS + extra


SOURCES: dict[str, Source] = {
    "capper_settings": Source(
        name="capper_settings",
        node="a",
        topic="mqtt/node_a/src/capper_settings",
        table="capper_settings",
        uns="bottling_plant/line_2/capper/settings",
        asset="capper",
        line="line_2",
        columns=_cols(
            ("bottle_format", "str"),
            ("torque_setpoint_nm", "float"),
            ("inlet_pressure_min_kpa", "float"),
        ),
    ),
    "capper_torque": Source(
        name="capper_torque",
        node="a",
        topic="mqtt/node_a/src/capper_torque",
        table="capper_torque",
        uns="bottling_plant/line_2/capper/torque_nm",
        asset="capper",
        line="line_2",
        columns=_cols(
            ("sensor_id", "str"),
            ("torque_nm", "float"),
        ),
    ),
    "capper_inlet_pressure": Source(
        name="capper_inlet_pressure",
        node="a",
        topic="mqtt/node_a/src/capper_inlet_pressure",
        table="capper_inlet_pressure",
        uns="bottling_plant/line_2/capper/inlet_pressure_kpa",
        asset="capper_inlet",
        line="line_2",
        columns=_cols(
            ("sensor_id", "str"),
            ("pressure_kpa", "float"),
        ),
    ),
    "inspection_counts": Source(
        name="inspection_counts",
        node="a",
        topic="mqtt/node_a/src/inspection_counts",
        table="inspection_counts",
        uns="bottling_plant/line_2/inspection/counts",
        asset="inspection",
        line="line_2",
        columns=_cols(
            ("sensor_id", "str"),
            ("interval_seconds", "int"),
            ("bottles_inspected", "int"),
            ("bottles_rejected_improper_cap", "int"),
        ),
    ),
    "line1_bottle_format": Source(
        name="line1_bottle_format",
        node="b",
        topic="mqtt/node_b/src/line1_bottle_format",
        table="line1_bottle_format",
        uns="bottling_plant/line_1/production/bottle_format",
        asset="bottle_supply",
        line="line_1",
        columns=_cols(
            ("bottle_format", "str"),
            ("batch_id", "str"),
            ("effective_time", "timestamp"),
        ),
    ),
    "line3_run_state": Source(
        name="line3_run_state",
        node="b",
        topic="mqtt/node_b/src/line3_run_state",
        table="line3_run_state",
        uns="bottling_plant/line_3/run_state",
        asset="line",
        line="line_3",
        columns=_cols(("run_state", "str")),
    ),
    "air_supply_pressure": Source(
        name="air_supply_pressure",
        node="b",
        topic="mqtt/node_b/src/air_supply_pressure",
        table="air_supply_pressure",
        uns="bottling_plant/utilities/compressed_air/supply_pressure_kpa",
        asset="compressed_air_supply",
        line="utilities",
        columns=_cols(
            ("sensor_id", "str"),
            ("pressure_kpa", "float"),
        ),
    ),
}

SENSOR_IDS = {
    "capper_torque": "TQ-L2-CAPPER",
    "capper_inlet_pressure": "PT-L2-CAPPER-INLET",
    "inspection_counts": "VIS-L2-CAPS",
    "air_supply_pressure": "PT-AIR-SUPPLY",
}

NODE_TABLES = {
    "a": (
        "capper_settings",
        "capper_torque",
        "capper_inlet_pressure",
        "inspection_counts",
    ),
    "b": (
        "line1_bottle_format",
        "line3_run_state",
        "air_supply_pressure",
    ),
}


@dataclass(frozen=True)
class Reading:
    source: str
    node: str
    topic: str
    table: str
    uns: str
    when: datetime
    payload: dict[str, Any]


def zone(config: dict[str, Any]) -> ZoneInfo:
    return ZoneInfo(str(config["timezone"]))


def scenario_id(config: dict[str, Any]) -> str:
    return "bottling-" + str(config["scenario_date"]).replace("-", "")


def batch_id(config: dict[str, Any]) -> str:
    override = (config.get("production") or {}).get("batch_id")
    if override:
        return str(override)
    return "L1-" + str(config["scenario_date"]).replace("-", "") + "-A"


def bottle_format(config: dict[str, Any]) -> str:
    return str((config.get("production") or {}).get("bottle_format") or "BTL-500ML")


def local_clock(config: dict[str, Any], clock: str) -> datetime:
    year, month, day = (int(part) for part in str(config["scenario_date"]).split("-"))
    hour, minute = (int(part) for part in clock.split(":"))
    return datetime(year, month, day, hour, minute, tzinfo=zone(config))


def utc_stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def parse_stamp(value: str) -> datetime:
    text = str(value).strip().replace("T", " ")
    if text.endswith("Z"):
        text = text[:-1]
    text = text[:19]
    parsed = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    return parsed.replace(tzinfo=timezone.utc)


def minutes_between(start: datetime, end: datetime) -> list[datetime]:
    cursor = start
    stamps: list[datetime] = []
    while cursor <= end:
        stamps.append(cursor)
        cursor += timedelta(minutes=1)
    return stamps


def _lerp(moment: datetime, frames: list[tuple[datetime, float]]) -> float:
    if moment <= frames[0][0]:
        return frames[0][1]
    if moment >= frames[-1][0]:
        return frames[-1][1]
    for (left_time, left_value), (right_time, right_value) in zip(frames, frames[1:]):
        if left_time <= moment <= right_time:
            span = (right_time - left_time).total_seconds()
            if span == 0:
                return left_value
            pos = (moment - left_time).total_seconds() / span
            return left_value + (right_value - left_value) * pos
    raise RuntimeError(f"no pressure frame covers {moment.isoformat()}")


def _jitter(seed: int, source: str, stamp: str, amplitude: float) -> float:
    if amplitude == 0:
        return 0.0
    generator = random.Random(f"{seed}|{source}|{stamp}")
    return generator.uniform(-amplitude, amplitude)


def _clock_on(day: datetime, clock: str) -> datetime:
    hour, minute = (int(part) for part in clock.split(":"))
    local = day.astimezone(day.tzinfo)
    return datetime(local.year, local.month, local.day, hour, minute, tzinfo=day.tzinfo)


def _marks_for(config: dict[str, Any], day: datetime) -> dict[str, Any]:
    clocks = config["timeline"]
    aware = day if day.tzinfo else day.replace(tzinfo=zone(config))
    keys = (
        "start",
        "end",
        "line3_restart",
        "line3_running",
        "supply_decline_end",
        "supply_low_end",
        "inlet_below_min",
        "inlet_above_min",
        "supply_recovered",
    )
    marks: dict[str, Any] = {key: _clock_on(aware, str(clocks[key])) for key in keys}
    marks["delay"] = timedelta(minutes=int(clocks["inspection_delay_minutes"]))
    return marks


def _timeline(config: dict[str, Any]) -> dict[str, Any]:
    return _marks_for(config, local_clock(config, "00:00"))


def _shift_bounds(config: dict[str, Any], moment: datetime) -> tuple[datetime, datetime]:
    shift = config.get("shift") or {}
    local = moment.astimezone(zone(config))
    start = _clock_on(local, str(shift.get("start", "06:00")))
    end = _clock_on(local, str(shift.get("end", "18:00")))
    return start, end


def scenario_id_for(config: dict[str, Any], moment: datetime) -> str:
    day = moment.astimezone(zone(config)).date().isoformat()
    return "bottling-" + day.replace("-", "")


def batch_for(config: dict[str, Any], moment: datetime) -> str:
    override = (config.get("production") or {}).get("batch_id")
    if override:
        return str(override)
    day = moment.astimezone(zone(config)).date().isoformat()
    return "L1-" + day.replace("-", "") + "-A"


def effective_for(config: dict[str, Any], moment: datetime) -> str:
    clock = str((config.get("production") or {}).get("effective_local") or "06:00")
    local = moment.astimezone(zone(config))
    return utc_stamp(_clock_on(local, clock))


def _supply_frames(config: dict[str, Any], marks: dict[str, Any]) -> list[tuple[datetime, float]]:
    signals = config["signals"]
    normal = float(signals["supply_normal_kpa"])
    low = float(signals["supply_low_kpa"])
    return [
        (marks["start"], normal),
        (marks["line3_restart"], normal),
        (marks["supply_decline_end"], low + 15),
        (marks["supply_low_end"], low),
        (marks["inlet_above_min"] - timedelta(minutes=1), low + 60),
        (marks["supply_recovered"], normal - 15),
        (marks["end"], normal),
    ]


def _inlet_frames(config: dict[str, Any], marks: dict[str, Any]) -> list[tuple[datetime, float]]:
    signals = config["signals"]
    normal = float(signals["inlet_normal_kpa"])
    low = float(signals["inlet_low_kpa"])
    minimum = float(signals["inlet_pressure_min_kpa"])
    below = marks["inlet_below_min"]
    above = marks["inlet_above_min"]
    midpoint = below + (above - below) / 2
    return [
        (marks["start"], normal),
        (marks["line3_restart"], normal - 6),
        (below - timedelta(minutes=1), minimum + 12),
        (below, minimum - 14),
        (midpoint, low),
        (above - timedelta(minutes=1), minimum - 16),
        (above, minimum + 16),
        (marks["supply_recovered"], normal - 8),
        (marks["end"], normal),
    ]


def _line3_state(moment: datetime, marks: dict[str, Any]) -> str:
    if moment < marks["line3_restart"]:
        return "stopped"
    if moment < marks["line3_running"]:
        return "starting"
    return "running"


def _reading(
    source: Source,
    moment: datetime,
    config: dict[str, Any],
    fields: dict[str, Any],
) -> Reading:
    stamp = utc_stamp(moment)
    payload: dict[str, Any] = {
        "timestamp": stamp,
        "scenario_id": scenario_id(config),
        "event_id": f"{source.name}:{stamp}",
        "data_label": "simulated",
        "plant_timezone": str(config["timezone"]),
        "site": str(config["site"]),
        "line": source.line,
        "asset": source.asset,
    }
    payload.update(fields)
    expected = {name for name, _kind in source.columns}
    if set(payload) != expected:
        missing = sorted(expected - set(payload))
        extra = sorted(set(payload) - expected)
        raise RuntimeError(f"{source.name} payload keys missing={missing} extra={extra}")
    return Reading(
        source=source.name,
        node=source.node,
        topic=source.topic,
        table=source.table,
        uns=source.uns,
        when=moment,
        payload=payload,
    )


def minute_readings(config: dict[str, Any], moment: datetime) -> list[Reading]:
    """Seven readings for one plant minute.

    During the shift the clock follows the incident timeline, so each day
    repeats the Line 3 restart and the shared-air drop. Outside the shift the
    line is idle: Line 3 is stopped, inspection counts are zero, and the air
    header stays at its normal pressure.
    """
    if moment.tzinfo is None:
        raise RuntimeError("plant minute must be timezone-aware")
    moment = moment.astimezone(zone(config)).replace(microsecond=0)
    marks = _marks_for(config, moment)
    signals = config["signals"]
    seed = int(config["seed"])
    noise = float(signals["pressure_noise_kpa"])
    minimum = float(signals["inlet_pressure_min_kpa"])
    setpoint = float(signals["torque_setpoint_nm"])
    baseline_band = float(signals["torque_baseline_band_nm"])
    incident_band = float(signals["torque_incident_band_nm"])
    incident_offset = float(signals["torque_incident_offset_nm"])
    delay: timedelta = marks["delay"]
    supply_frames = _supply_frames(config, marks)
    inlet_frames = _inlet_frames(config, marks)
    stamp = utc_stamp(moment)
    shift_start, shift_end = _shift_bounds(config, moment)
    running = shift_start <= moment < shift_end

    # The one-shot scenario calls this with config["scenario_date"]. Using the
    # minute's own date keeps those rows identical and gives each live day its
    # own batch.
    active_format = bottle_format(config)
    active_batch = batch_for(config, moment)
    effective = effective_for(config, moment)
    # scenario_id is attached inside _reading from config. Override by writing
    # the payload date through a shallow copy when the minute is not the
    # configured scenario date.
    reading_config = config
    dated = scenario_id_for(config, moment)
    if dated != scenario_id(config):
        reading_config = dict(config)
        reading_config["scenario_date"] = moment.astimezone(zone(config)).date().isoformat()

    if running:
        supply = _lerp(moment, supply_frames) + _jitter(seed, "supply", stamp, noise)
        inlet = _lerp(moment, inlet_frames) + _jitter(seed, "inlet", stamp, noise)
        incident_torque = marks["inlet_below_min"] <= moment < marks["inlet_above_min"]
        if incident_torque:
            torque = setpoint + incident_offset + _jitter(seed, "torque", stamp, incident_band)
        else:
            torque = setpoint + _jitter(seed, "torque", stamp, baseline_band)
        inspected_rng = random.Random(f"{seed}|inspected|{stamp}")
        inspected = inspected_rng.randint(int(signals["inspected_min"]), int(signals["inspected_max"]))
        capped_at = moment - delay
        inlet_was_low = capped_at >= marks["start"] and _lerp(capped_at, inlet_frames) < minimum
        fraction = float(signals["incident_reject_fraction"] if inlet_was_low else signals["baseline_reject_fraction"])
        rejected = int(round(inspected * fraction))
        run_state = _line3_state(moment, marks)
    else:
        normal_supply = float(signals["supply_normal_kpa"])
        normal_inlet = float(signals["inlet_normal_kpa"])
        supply = normal_supply + _jitter(seed, "supply", stamp, noise)
        inlet = normal_inlet + _jitter(seed, "inlet", stamp, noise)
        torque = setpoint + _jitter(seed, "torque", stamp, baseline_band)
        inspected = 0
        rejected = 0
        run_state = "stopped"

    return [
        _reading(
            SOURCES["capper_settings"],
            moment,
            reading_config,
            {
                "bottle_format": active_format,
                "torque_setpoint_nm": round(setpoint, 3),
                "inlet_pressure_min_kpa": round(minimum, 3),
            },
        ),
        _reading(
            SOURCES["capper_torque"],
            moment,
            reading_config,
            {"sensor_id": SENSOR_IDS["capper_torque"], "torque_nm": round(torque, 3)},
        ),
        _reading(
            SOURCES["capper_inlet_pressure"],
            moment,
            reading_config,
            {"sensor_id": SENSOR_IDS["capper_inlet_pressure"], "pressure_kpa": round(inlet, 3)},
        ),
        _reading(
            SOURCES["inspection_counts"],
            moment,
            reading_config,
            {
                "sensor_id": SENSOR_IDS["inspection_counts"],
                "interval_seconds": 60,
                "bottles_inspected": inspected,
                "bottles_rejected_improper_cap": rejected,
            },
        ),
        _reading(
            SOURCES["line1_bottle_format"],
            moment,
            reading_config,
            {
                "bottle_format": active_format,
                "batch_id": active_batch,
                "effective_time": effective,
            },
        ),
        _reading(
            SOURCES["line3_run_state"],
            moment,
            reading_config,
            {"run_state": run_state},
        ),
        _reading(
            SOURCES["air_supply_pressure"],
            moment,
            reading_config,
            {"sensor_id": SENSOR_IDS["air_supply_pressure"], "pressure_kpa": round(supply, 3)},
        ),
    ]


def generate(config: dict[str, Any]) -> list[Reading]:
    marks = _timeline(config)
    readings: list[Reading] = []
    for moment in minutes_between(marks["start"], marks["end"]):
        readings.extend(minute_readings(config, moment))
    return readings


def by_source(readings: list[Reading]) -> dict[str, list[Reading]]:
    grouped: dict[str, list[Reading]] = {name: [] for name in SOURCES}
    for reading in readings:
        grouped[reading.source].append(reading)
    return grouped


def reject_rate(rows: list[dict[str, Any]]) -> tuple[int, int, float]:
    inspected = sum(int(row["bottles_inspected"]) for row in rows)
    rejected = sum(int(row["bottles_rejected_improper_cap"]) for row in rows)
    if inspected <= 0:
        raise RuntimeError("inspection window has no bottles_inspected")
    return rejected, inspected, rejected / inspected


def phase_bounds(config: dict[str, Any]) -> dict[str, tuple[datetime, datetime]]:
    marks = _timeline(config)
    delay: timedelta = marks["delay"]
    rise = marks["inlet_below_min"] + delay
    recover = marks["inlet_above_min"] + delay
    return {
        "baseline": (marks["start"], rise),
        "incident": (rise, recover),
        "recovery": (recover, marks["end"] + timedelta(minutes=1)),
    }


def in_phase(moment: datetime, bounds: tuple[datetime, datetime]) -> bool:
    return bounds[0] <= moment < bounds[1]


def stdev(values: list[float]) -> float:
    count = len(values)
    if count < 2:
        raise RuntimeError("need at least two values for stdev")
    mean = sum(values) / count
    return (sum((value - mean) ** 2 for value in values) / (count - 1)) ** 0.5
