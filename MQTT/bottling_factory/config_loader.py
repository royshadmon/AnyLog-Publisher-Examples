#!/usr/bin/env python3
"""Load bottling_factory/config.yaml and apply environment overrides."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT / "config.yaml"

_OVERRIDES = {
    "BOTTLING_MASTER_NODE": ("master_node",),
    "BOTTLING_NODE_A_BROKER_HOST": ("nodes", "a", "broker_host"),
    "BOTTLING_NODE_A_BROKER_PORT": ("nodes", "a", "broker_port"),
    "BOTTLING_NODE_B_BROKER_HOST": ("nodes", "b", "broker_host"),
    "BOTTLING_NODE_B_BROKER_PORT": ("nodes", "b", "broker_port"),
    "BOTTLING_NODE_A_REST": ("nodes", "a", "rest"),
    "BOTTLING_NODE_B_REST": ("nodes", "b", "rest"),
}


def _mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SystemExit(f"{name} must be a mapping")
    return value


def _set_path(config: dict[str, Any], path: tuple[str, ...], raw: str) -> None:
    cursor: dict[str, Any] = config
    for key in path[:-1]:
        cursor = _mapping(cursor.get(key), ".".join(path))
    leaf = path[-1]
    current = cursor.get(leaf)
    if isinstance(current, int) and not isinstance(current, bool):
        try:
            cursor[leaf] = int(raw)
        except ValueError as exc:
            raise SystemExit(f"{path[-1]} override must be an integer") from exc
        return
    cursor[leaf] = raw


def load_config(path: Path | None = None) -> dict[str, Any]:
    config_path = path or DEFAULT_CONFIG
    if not config_path.exists():
        raise SystemExit(f"configuration file not found: {config_path}")
    with config_path.open("r", encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle) or {}
    if not isinstance(loaded, dict):
        raise SystemExit(f"configuration root must be a mapping: {config_path}")
    for env_name, key_path in _OVERRIDES.items():
        raw = os.environ.get(env_name)
        if raw is None or raw.strip() == "":
            continue
        _set_path(loaded, key_path, raw.strip())
    _require(loaded)
    return loaded


def _require(config: dict[str, Any]) -> None:
    for key in ("scenario_date", "timezone", "seed", "dbms", "site", "master_node"):
        if not config.get(key) and config.get(key) != 0:
            raise SystemExit(f"config.{key} is required")
    nodes = _mapping(config.get("nodes"), "nodes")
    for name in ("a", "b"):
        node = _mapping(nodes.get(name), f"nodes.{name}")
        if not str(node.get("broker_host", "")).strip():
            raise SystemExit(f"nodes.{name}.broker_host is required")
        if not str(node.get("rest", "")).strip():
            raise SystemExit(f"nodes.{name}.rest is required")
        try:
            port = int(node["broker_port"])
        except (KeyError, TypeError, ValueError) as exc:
            raise SystemExit(f"nodes.{name}.broker_port must be an integer") from exc
        if not 1 <= port <= 65535:
            raise SystemExit(f"nodes.{name}.broker_port is out of range")
    timeline = _mapping(config.get("timeline"), "timeline")
    for key in (
        "start",
        "end",
        "line3_restart",
        "line3_running",
        "supply_decline_end",
        "supply_low_end",
        "inlet_below_min",
        "inlet_above_min",
        "supply_recovered",
        "inspection_delay_minutes",
    ):
        if key not in timeline:
            raise SystemExit(f"timeline.{key} is required")
    signals = _mapping(config.get("signals"), "signals")
    for key in (
        "supply_normal_kpa",
        "supply_low_kpa",
        "inlet_normal_kpa",
        "inlet_low_kpa",
        "pressure_noise_kpa",
        "inlet_pressure_min_kpa",
        "torque_setpoint_nm",
        "torque_baseline_band_nm",
        "torque_incident_band_nm",
        "torque_incident_offset_nm",
        "inspected_min",
        "inspected_max",
        "baseline_reject_fraction",
        "incident_reject_fraction",
    ):
        if key not in signals:
            raise SystemExit(f"signals.{key} is required")
