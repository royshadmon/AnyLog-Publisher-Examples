#!/usr/bin/env python3
"""Smoke test through Node A. Reads Line 2 locally and Node B through the network.

Prints values returned by the node. The expected interpretation lives in
README.md and is not compared with an agent transcript here.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import timedelta

from anylog_rest import RestError, post_command
from config_loader import load_config
from scenario import (
    SOURCES,
    local_clock,
    parse_stamp,
    phase_bounds,
    reject_rate,
    scenario_id,
    stdev,
)

UNVERIFIED = (
    "MQTT ingestion is installed on Node A and Node B",
    "each source table is stored on the node that received it",
    "a query through Node A returns Node B rows",
    "stored reject rates, format match, capper settings, and event order",
    "Node A metadata contains the shared-air draws_from relationship",
    "a fresh MCP conversation, given only the operator question, answers from that evidence",
)


def sql(config: dict, statement: str) -> str:
    command = (
        f'run client () sql {config["dbms"]} format=json:list and stat=false and timezone=utc "{statement}"'
    )
    return post_command(str(config["nodes"]["a"]["rest"]), command, timeout=120)


def as_rows(body: str) -> list[dict]:
    if not body or body == "[]":
        return []
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"response is not JSON: {body[:600]}") from exc
    if isinstance(parsed, list):
        if not parsed:
            return []
        if all(isinstance(item, dict) for item in parsed):
            return parsed
    if isinstance(parsed, dict):
        for value in parsed.values():
            if isinstance(value, list) and all(isinstance(item, dict) for item in value):
                return value
    raise RuntimeError(f"response is not a list of rows: {body[:600]}")


def query_rows(config: dict, statement: str) -> list[dict]:
    body = sql(config, statement)
    print(statement)
    print(body[:2000])
    return as_rows(body)


def local_of(config: dict, row: dict):
    return parse_stamp(str(row["timestamp"])).astimezone(local_clock(config, "00:00").tzinfo)


def window_rows(config: dict, rows: list[dict], phase: str) -> list[dict]:
    bounds = phase_bounds(config)[phase]
    selected = []
    for row in rows:
        moment = local_of(config, row)
        if bounds[0] <= moment < bounds[1]:
            selected.append(row)
    return selected


def require(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


def print_unreachable() -> int:
    print("Node A did not accept a REST call. Live checks were not run.")
    print("Unverified:")
    for item in UNVERIFIED:
        print(f"- {item}")
    print("The local generator checks are python validate_scenario.py.")
    return 2


def check_relationship(config: dict, name: str, relation: str, subject: str, target: str, errors: list[str]) -> None:
    command = f'blockchain get object where name="{name}"'
    body = post_command(str(config["nodes"]["a"]["rest"]), command)
    print(command)
    print(body[:2000])
    rows = as_rows(body)
    require(len(rows) == 1, f"{name} was not found once on Node A", errors)
    if len(rows) != 1:
        return
    body_object = rows[0].get("object", rows[0])
    print(
        f"{name} relation={body_object.get('relation')} "
        f"subject_name={body_object.get('subject_name')} target_name={body_object.get('target_name')}"
    )
    require(body_object.get("relation") == relation, f"{name} relation is not {relation}", errors)
    require(body_object.get("subject_name") == subject, f"{name} subject_name is not {subject}", errors)
    require(body_object.get("target_name") == target, f"{name} target_name is not {target}", errors)


def main() -> int:
    config = load_config()
    rest = str(config["nodes"]["a"]["rest"])
    sid = scenario_id(config)
    try:
        status = post_command(rest, "get status", timeout=10)
    except RestError as exc:
        print(exc)
        return print_unreachable()
    print("Node A status:")
    print(status[:500])

    errors: list[str] = []
    dbms = config["dbms"]
    for table in (
        "inspection_counts",
        "capper_settings",
        "capper_torque",
        "capper_inlet_pressure",
        "line1_bottle_format",
        "line3_run_state",
        "air_supply_pressure",
    ):
        command = f"get data nodes where dbms = {dbms} and table = {table}"
        try:
            body = post_command(rest, command)
        except RestError as exc:
            errors.append(str(exc))
            continue
        print(command)
        print(body[:1500])

    try:
        inspection = query_rows(
            config,
            "SELECT timestamp, event_id, bottles_inspected, bottles_rejected_improper_cap "
            f"FROM inspection_counts WHERE scenario_id = '{sid}' ORDER BY timestamp",
        )
        settings = query_rows(
            config,
            "SELECT timestamp, bottle_format, torque_setpoint_nm, inlet_pressure_min_kpa "
            f"FROM capper_settings WHERE scenario_id = '{sid}' ORDER BY timestamp",
        )
        torque = query_rows(
            config,
            "SELECT timestamp, torque_nm "
            f"FROM capper_torque WHERE scenario_id = '{sid}' ORDER BY timestamp",
        )
        inlet = query_rows(
            config,
            "SELECT timestamp, sensor_id, pressure_kpa "
            f"FROM capper_inlet_pressure WHERE scenario_id = '{sid}' ORDER BY timestamp",
        )
        formats = query_rows(
            config,
            "SELECT timestamp, bottle_format, batch_id, effective_time "
            f"FROM line1_bottle_format WHERE scenario_id = '{sid}' ORDER BY timestamp",
        )
        states = query_rows(
            config,
            "SELECT timestamp, run_state "
            f"FROM line3_run_state WHERE scenario_id = '{sid}' ORDER BY timestamp",
        )
        supply = query_rows(
            config,
            "SELECT timestamp, sensor_id, pressure_kpa "
            f"FROM air_supply_pressure WHERE scenario_id = '{sid}' ORDER BY timestamp",
        )
    except (RestError, RuntimeError) as exc:
        print(exc)
        errors.append(str(exc))
        print("Stored-row checks did not finish.")
        for item in errors:
            print(f"- {item}")
        return 1

    for name, rows in (
        ("inspection_counts", inspection),
        ("line1_bottle_format", formats),
        ("line3_run_state", states),
        ("air_supply_pressure", supply),
    ):
        require(len(rows) > 0, f"{name} returned no rows through Node A", errors)
        counts = defaultdict(int)
        for row in rows:
            counts[str(row.get("event_id"))] += 1
        duplicates = {key: value for key, value in counts.items() if key != "None" and value > 1}
        require(not duplicates, f"{name} has duplicate event_id values {list(duplicates)[:3]}", errors)

    if inspection:
        for phase in ("baseline", "incident", "recovery"):
            selected = window_rows(config, inspection, phase)
            if not selected:
                errors.append(f"{phase} inspection window is empty")
                continue
            rejected, inspected, rate = reject_rate(selected)
            print(f"stored {phase} rejected={rejected} inspected={inspected} rate={rate:.6f}")
            if phase == "baseline":
                require(rate < 0.02, f"stored baseline rate is {rate:.6f}", errors)
            elif phase == "incident":
                require(rate > 0.05, f"stored incident rate is {rate:.6f}", errors)
            else:
                require(rate < 0.02, f"stored recovery rate is {rate:.6f}", errors)

    if settings:
        require(len({row["bottle_format"] for row in settings}) == 1, "capper bottle_format changes", errors)
        require(len({row["torque_setpoint_nm"] for row in settings}) == 1, "torque setpoint changes", errors)
        require(
            len({row["inlet_pressure_min_kpa"] for row in settings}) == 1,
            "configured inlet minimum changes",
            errors,
        )
        print(
            "capper settings "
            f"format={settings[0]['bottle_format']} "
            f"torque_setpoint_nm={settings[0]['torque_setpoint_nm']} "
            f"inlet_pressure_min_kpa={settings[0]['inlet_pressure_min_kpa']}"
        )
    if formats and settings:
        require(
            {row["bottle_format"] for row in formats} == {row["bottle_format"] for row in settings},
            "Line 1 format does not match the capper format",
            errors,
        )
        print(
            "line 1 format "
            f"bottle_format={formats[0]['bottle_format']} "
            f"batch_id={formats[0]['batch_id']} "
            f"effective_time={formats[0]['effective_time']}"
        )

    minimum = float(config["signals"]["inlet_pressure_min_kpa"])
    if inlet and supply and states and inspection and torque:
        inlet_by = {local_of(config, row): row for row in inlet}
        supply_by = {local_of(config, row): row for row in supply}
        state_by = {local_of(config, row): row for row in states}
        inspect_by = {local_of(config, row): row for row in inspection}
        torque_by = {local_of(config, row): row for row in torque}
        restart = local_clock(config, str(config["timeline"]["line3_restart"]))
        below_rows = [moment for moment, row in inlet_by.items() if float(row["pressure_kpa"]) < minimum]
        require(bool(below_rows), "stored inlet pressure never goes below the configured minimum", errors)
        if below_rows:
            first_below = min(below_rows)
            last_below = max(below_rows)
            restart_supply = float(supply_by[restart]["pressure_kpa"])
            drops = [
                moment
                for moment, row in supply_by.items()
                if moment > restart and restart_supply - float(row["pressure_kpa"]) >= 40
            ]
            require(bool(drops), "stored supply pressure does not fall by 40 kPa after the restart", errors)
            supply_drop = min(drops) if drops else restart
            bad_inspect = [
                moment
                for moment, row in inspect_by.items()
                if int(row["bottles_inspected"]) and int(row["bottles_rejected_improper_cap"]) / int(row["bottles_inspected"]) >= 0.03
            ]
            require(bool(bad_inspect), "stored inspection rate does not rise", errors)
            reject_rise = min(bad_inspect) if bad_inspect else first_below
            recover_inlet = last_below + timedelta(minutes=1)
            delay = timedelta(minutes=int(config["timeline"]["inspection_delay_minutes"]))
            print(f"stored line 3 at {restart.strftime('%H:%M')}: {state_by[restart]['run_state']}")
            print(
                f"stored supply at {supply_drop.strftime('%H:%M')}: {float(supply_by[supply_drop]['pressure_kpa']):.1f} kPa "
                f"(restart minute {restart_supply:.1f} kPa, sensor {supply_by[supply_drop]['sensor_id']})"
            )
            print(
                f"stored inlet at {first_below.strftime('%H:%M')}: {float(inlet_by[first_below]['pressure_kpa']):.1f} kPa "
                f"minimum {minimum:.1f} sensor {inlet_by[first_below]['sensor_id']}"
            )
            print(
                f"stored supply at that minute: {float(supply_by[first_below]['pressure_kpa']):.1f} kPa"
            )
            baseline_torque = [float(torque_by[moment]["torque_nm"]) for moment in torque_by if moment < first_below]
            incident_torque = [
                float(torque_by[moment]["torque_nm"])
                for moment in torque_by
                if first_below <= moment <= last_below
            ]
            if len(baseline_torque) >= 2 and len(incident_torque) >= 2:
                print(
                    f"stored torque stdev baseline={stdev(baseline_torque):.4f} "
                    f"incident={stdev(incident_torque):.4f} N·m"
                )
                require(
                    stdev(incident_torque) > stdev(baseline_torque) * 3,
                    "stored torque does not become more variable",
                    errors,
                )
            print(
                f"stored rejects rise at {reject_rise.strftime('%H:%M')}: "
                f"{inspect_by[reject_rise]['bottles_rejected_improper_cap']}/"
                f"{inspect_by[reject_rise]['bottles_inspected']}"
            )
            print(f"stored inlet back above minimum at {recover_inlet.strftime('%H:%M')}")
            recover_rejects = recover_inlet + delay
            if recover_rejects in inspect_by:
                print(
                    f"stored rejects at {recover_rejects.strftime('%H:%M')}: "
                    f"{inspect_by[recover_rejects]['bottles_rejected_improper_cap']}/"
                    f"{inspect_by[recover_rejects]['bottles_inspected']}"
                )
            require(state_by[restart]["run_state"] == "starting", "stored Line 3 state at restart is not starting", errors)
            require(restart < supply_drop <= first_below < reject_rise, "stored event order is wrong", errors)
            require(reject_rise - first_below == delay, "stored reject lag is not the inspection delay", errors)
            require(
                inlet_by[first_below]["sensor_id"] != supply_by[first_below]["sensor_id"],
                "pressure rows use the same sensor id",
                errors,
            )

    for namespace in (
        SOURCES["line3_run_state"].uns,
        SOURCES["air_supply_pressure"].uns,
        SOURCES["inspection_counts"].uns,
    ):
        command = f'blockchain get uns where namespace="{namespace}"'
        try:
            body = post_command(rest, command)
        except RestError as exc:
            errors.append(str(exc))
            continue
        print(command)
        print(body[:1500])
        found = as_rows(body)
        require(len(found) == 1, f"UNS path {namespace} was not found on Node A", errors)

    try:
        check_relationship(
            config,
            "rel_line2_capper_draws_from_air",
            "draws_from",
            "asset_line_2_capper",
            "asset_compressed_air_supply",
            errors,
        )
        check_relationship(
            config,
            "rel_line3_equipment_draws_from_air",
            "draws_from",
            "asset_line_3",
            "asset_compressed_air_supply",
            errors,
        )
    except (RestError, RuntimeError) as exc:
        errors.append(str(exc))

    print("No agent transcript was collected. The expected interpretation is in README.md.")
    if errors:
        print(f"{len(errors)} live check(s) failed:")
        for item in errors:
            print(f"- {item}")
        return 1
    print("live checks through Node A passed")
    print("Still unverified: a fresh MCP conversation that receives only the operator question.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
