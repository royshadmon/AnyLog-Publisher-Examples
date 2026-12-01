#!/usr/bin/env python3
"""Plant UNS policies and the asset relationships an agent can walk.

object_id, subject, and target in this file are object names or the description
of a data object. A data object is an object policy with a dbms and a table.
Each measurement path ends at one: the object MQTT ingestion created for that
topic, or meas_<source> when that object is not on the ledger yet.
publish_plant.py resolves the reference to the id AnyLog assigned.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scenario import SENSOR_IDS, SOURCES

ROOT = Path(__file__).resolve().parent
PLANT_JSON = ROOT / "uns" / "plant.json"
DBMS = "mydb"


def _isa(level: str, entity: str) -> dict[str, str]:
    return {"level": level, "entity": entity, "standard": "ISA-95"}


def _object(name: str, description: str, **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"name": name, "description": description}
    body.update(extra)
    return {"object": body}


def _measurement(source_name: str, description: str, unit: str, sensor: bool = False) -> dict[str, Any]:
    source = SOURCES[source_name]
    extra: dict[str, Any] = {
        "dbms": DBMS,
        "table": source.table,
        "column": [name for name, _kind in source.columns],
        "where": source.where,
        "unit": unit,
    }
    if sensor:
        extra["sensor_id"] = SENSOR_IDS[source_name]
    return _object(f"meas_{source_name}", description, **extra)


def _uns(name: str, namespace: str, object_name: str, **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": name,
        "namespace": namespace,
        "object_id": object_name,
    }
    body.update(extra)
    return {"uns": body}


def _leaf(name: str, namespace: str, source_name: str, **extra: Any) -> dict[str, Any]:
    source = SOURCES[source_name]
    # Prefer the data object MQTT ingestion already created for this topic.
    # publish_plant.py falls back to meas_<source> when that object is absent.
    return _uns(
        name,
        namespace,
        f"object for MQTT {source.topic}",
        dbms=DBMS,
        table=source.table,
        where=source.where,
        **extra,
    )


def _relation(
    name: str,
    description: str,
    relation: str,
    subject: str,
    target: str,
) -> dict[str, Any]:
    return _object(
        name,
        description,
        relation=relation,
        subject=subject,
        target=target,
    )


def build_policies(timezone_name: str = "UTC") -> list[dict[str, Any]]:
    policies: list[dict[str, Any]] = [
        _object(
            "asset_bottling_plant",
            "Bottling plant. Measurement timestamps and the plant clock are UTC.",
            timezone=timezone_name,
            site="bottling_plant",
        ),
        _uns(
            "bottling_plant",
            "bottling_plant",
            "asset_bottling_plant",
            isa95=_isa("L3", "Site"),
            timezone=timezone_name,
        ),
        _object("asset_line_1", "Line 1 produces the bottles consumed by Line 2."),
        _uns("line_1", "bottling_plant/line_1", "asset_line_1", isa95=_isa("L2", "Area")),
        _object("asset_line_1_production", "Line 1 production records, including the bottle format in effect."),
        _uns(
            "production",
            "bottling_plant/line_1/production",
            "asset_line_1_production",
            isa95=_isa("L1", "Work Center"),
        ),
        _measurement(
            "line1_bottle_format",
            "Bottle format Line 1 is supplying, with the batch id and the UTC time that batch became effective.",
            "format code",
        ),
        _leaf(
            "bottle_format",
            "bottling_plant/line_1/production/bottle_format",
            "line1_bottle_format",
            isa95=_isa("L1", "Work Unit"),
        ),
        _object("asset_line_2", "Line 2 fills, caps, and inspects bottles."),
        _uns("line_2", "bottling_plant/line_2", "asset_line_2", isa95=_isa("L2", "Area")),
        # The filler has no stored rows. It stays an object so the feeds
        # relationship has a subject, and it is not a namespace node.
        _object("asset_line_2_filler", "Line 2 filler. Filled bottles leave this machine for the capper."),
        _object("asset_line_2_capper", "Line 2 capper. It applies caps to bottles from the filler."),
        _uns("capper", "bottling_plant/line_2/capper", "asset_line_2_capper", isa95=_isa("L1", "Work Center")),
        _measurement(
            "capper_settings",
            "Active Line 2 capper settings, including bottle format, torque setpoint, and minimum inlet pressure.",
            "N·m and kPa",
        ),
        _leaf(
            "settings",
            "bottling_plant/line_2/capper/settings",
            "capper_settings",
            isa95=_isa("L1", "Work Unit"),
        ),
        _measurement(
            "capper_torque",
            "Measured capping torque on Line 2.",
            "N·m",
            sensor=True,
        ),
        _leaf(
            "torque_nm",
            "bottling_plant/line_2/capper/torque_nm",
            "capper_torque",
            isa95=_isa("L1", "Work Unit"),
            unit="N·m",
        ),
        _measurement(
            "capper_inlet_pressure",
            "Pressure at the Line 2 capper inlet.",
            "kPa",
            sensor=True,
        ),
        _leaf(
            "inlet_pressure_kpa",
            "bottling_plant/line_2/capper/inlet_pressure_kpa",
            "capper_inlet_pressure",
            isa95=_isa("L1", "Work Unit"),
            unit="kPa",
        ),
        _object(
            "asset_line_2_inspection",
            "Line 2 inspection station. It checks caps after the capper.",
        ),
        _uns(
            "inspection",
            "bottling_plant/line_2/inspection",
            "asset_line_2_inspection",
            isa95=_isa("L1", "Work Center"),
        ),
        _measurement(
            "inspection_counts",
            "Line 2 inspection counts for one interval. Reject rate is sum(bottles_rejected_improper_cap) / sum(bottles_inspected). bottles_rejected_improper_cap counts bottles rejected for improperly seated caps.",
            "count per interval",
            sensor=True,
        ),
        _leaf(
            "counts",
            "bottling_plant/line_2/inspection/counts",
            "inspection_counts",
            isa95=_isa("L1", "Work Unit"),
        ),
        _object(
            "asset_line_3",
            "Line 3. Run state is recorded for this line, and the line draws compressed air from the shared supply.",
        ),
        _uns("line_3", "bottling_plant/line_3", "asset_line_3", isa95=_isa("L2", "Area")),
        _measurement(
            "line3_run_state",
            "Line 3 run-state samples. Values are stopped, starting, and running.",
            "state",
        ),
        _leaf(
            "run_state",
            "bottling_plant/line_3/run_state",
            "line3_run_state",
            isa95=_isa("L1", "Work Unit"),
        ),
        _object("asset_utilities", "Plant utilities."),
        _uns("utilities", "bottling_plant/utilities", "asset_utilities", isa95=_isa("L2", "Area")),
        _object(
            "asset_compressed_air_supply",
            "Compressed-air supply header.",
        ),
        _uns(
            "compressed_air",
            "bottling_plant/utilities/compressed_air",
            "asset_compressed_air_supply",
            isa95=_isa("L1", "Work Center"),
        ),
        _measurement(
            "air_supply_pressure",
            "Pressure at the compressed-air supply header.",
            "kPa",
            sensor=True,
        ),
        _leaf(
            "supply_pressure_kpa",
            "bottling_plant/utilities/compressed_air/supply_pressure_kpa",
            "air_supply_pressure",
            isa95=_isa("L1", "Work Unit"),
            unit="kPa",
        ),
        _object(
            "asset_knowledge",
            "Relationships among bottling assets. Children group supplies, feeds, draws_from, and measures links.",
        ),
        _uns(
            "knowledge",
            "bottling_plant/knowledge",
            "asset_knowledge",
            description="Asset relationships that are not the parent-child equipment tree.",
        ),
        _object("group_supplies", "Which asset supplies material to which asset."),
        _uns(
            "supplies",
            "bottling_plant/knowledge/supplies",
            "group_supplies",
            description="Material supply. The subject supplies the target.",
        ),
        _relation(
            "rel_line1_supplies_line2",
            "Line 1 supplies bottles to Line 2.",
            "supplies",
            "asset_line_1",
            "asset_line_2",
        ),
        _uns(
            "line_1_to_line_2",
            "bottling_plant/knowledge/supplies/line_1_to_line_2",
            "rel_line1_supplies_line2",
            relation="supplies",
        ),
        _object("group_feeds", "Process flow. The subject feeds the target."),
        _uns(
            "feeds",
            "bottling_plant/knowledge/feeds",
            "group_feeds",
            description="On Line 2 the filler feeds the capper, and the capper feeds inspection.",
        ),
        _relation(
            "rel_filler_feeds_capper",
            "On Line 2, the filler feeds the capper.",
            "feeds",
            "asset_line_2_filler",
            "asset_line_2_capper",
        ),
        _uns(
            "filler_to_capper",
            "bottling_plant/knowledge/feeds/filler_to_capper",
            "rel_filler_feeds_capper",
            relation="feeds",
        ),
        _relation(
            "rel_capper_feeds_inspection",
            "On Line 2, the capper feeds the inspection station.",
            "feeds",
            "asset_line_2_capper",
            "asset_line_2_inspection",
        ),
        _uns(
            "capper_to_inspection",
            "bottling_plant/knowledge/feeds/capper_to_inspection",
            "rel_capper_feeds_inspection",
            relation="feeds",
        ),
        _object("group_draws_from", "Which equipment draws from a shared utility."),
        _uns(
            "draws_from",
            "bottling_plant/knowledge/draws_from",
            "group_draws_from",
            description="Utility consumers. The subject draws from the target.",
        ),
        _relation(
            "rel_line2_capper_draws_from_air",
            "The Line 2 capper draws compressed air from the shared supply.",
            "draws_from",
            "asset_line_2_capper",
            "asset_compressed_air_supply",
        ),
        _uns(
            "line_2_capper",
            "bottling_plant/knowledge/draws_from/line_2_capper",
            "rel_line2_capper_draws_from_air",
            relation="draws_from",
        ),
        _relation(
            "rel_line3_equipment_draws_from_air",
            "Line 3 draws compressed air from the shared supply.",
            "draws_from",
            "asset_line_3",
            "asset_compressed_air_supply",
        ),
        _uns(
            "line_3_equipment",
            "bottling_plant/knowledge/draws_from/line_3_equipment",
            "rel_line3_equipment_draws_from_air",
            relation="draws_from",
        ),
        _object("group_measures", "Which sensor measures which asset."),
        _uns(
            "measures",
            "bottling_plant/knowledge/measures",
            "group_measures",
            description="Sensor relationship. The subject measures the target.",
        ),
        _relation(
            "rel_supply_sensor_measures_air",
            "The supply-pressure sensor measures the shared compressed-air supply.",
            "measures",
            "object for MQTT mqtt/node_b/src/air_supply_pressure",
            "asset_compressed_air_supply",
        ),
        _uns(
            "supply_pressure",
            "bottling_plant/knowledge/measures/supply_pressure",
            "rel_supply_sensor_measures_air",
            relation="measures",
        ),
        _relation(
            "rel_inlet_sensor_measures_capper",
            "The inlet-pressure sensor measures pressure at the Line 2 capper inlet.",
            "measures",
            "object for MQTT mqtt/node_a/src/capper_inlet_pressure",
            "asset_line_2_capper",
        ),
        _uns(
            "inlet_pressure",
            "bottling_plant/knowledge/measures/inlet_pressure",
            "rel_inlet_sensor_measures_capper",
            relation="measures",
        ),
    ]
    return policies


def dump_plant_json(path: Path = PLANT_JSON, timezone_name: str = "UTC") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(build_policies(timezone_name), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    from config_loader import load_config

    dump_plant_json(timezone_name=str(load_config()["timezone"]))
    print(PLANT_JSON)
