#!/usr/bin/env python3
"""Check the generated incident without AnyLog nodes."""

from __future__ import annotations

import json
from collections import Counter
from datetime import timedelta
from pathlib import Path

from commands import render_node
from config_loader import ROOT, load_config
from policies import build_policies
from scenario import (
    LEAK_KEYS,
    SIMULATED_CAUSE,
    SOURCES,
    by_source,
    generate,
    in_phase,
    local_clock,
    parse_stamp,
    phase_bounds,
    reject_rate,
    scenario_id,
    stdev,
    utc_stamp,
)

REQUIRED_RELATIONS = {
    ("supplies", "asset_line_1", "asset_line_2", "Line 1 supplies bottles to Line 2."),
    ("feeds", "asset_line_2_filler", "asset_line_2_capper", "On Line 2, the filler feeds the capper."),
    ("feeds", "asset_line_2_capper", "asset_line_2_inspection", "On Line 2, the capper feeds the inspection station."),
    (
        "draws_from",
        "asset_line_2_capper",
        "asset_compressed_air_supply",
        "The Line 2 capper draws compressed air from the shared supply.",
    ),
    (
        "draws_from",
        "asset_line_3",
        "asset_compressed_air_supply",
        "Line 3 draws compressed air from the shared supply.",
    ),
    (
        "measures",
        "object for MQTT mqtt/node_b/src/air_supply_pressure",
        "asset_compressed_air_supply",
        "The supply-pressure sensor measures the shared compressed-air supply.",
    ),
    (
        "measures",
        "object for MQTT mqtt/node_a/src/capper_inlet_pressure",
        "asset_line_2_capper",
        "The inlet-pressure sensor measures pressure at the Line 2 capper inlet.",
    ),
}


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def section(text: str, heading: str) -> str:
    marker = f"## {heading}\n"
    start = text.find(marker)
    if start < 0:
        raise ValueError(f"missing section {heading}")
    rest = text[start + len(marker) :]
    nxt = rest.find("\n## ")
    return rest if nxt < 0 else rest[:nxt]


def check_readme(config: dict, errors: list[str]) -> None:
    readme_path = ROOT / "README.md"
    topics_path = ROOT / "topics" / "README.md"
    if not readme_path.exists() or not topics_path.exists():
        fail(errors, "README.md and topics/README.md are required")
        return
    readme = readme_path.read_text(encoding="utf-8")
    topics = topics_path.read_text(encoding="utf-8")
    combined = readme + "\n" + topics
    for source in SOURCES.values():
        if source.topic not in combined:
            fail(errors, f"docs omit MQTT topic {source.topic}")
        if source.uns not in combined:
            fail(errors, f"docs omit UNS path {source.uns}")
        if source.table not in combined:
            fail(errors, f"docs omit table {source.table}")
    if str(config["timezone"]) not in readme:
        fail(errors, "README does not state the plant timezone")
    if str(config["scenario_date"]) not in readme:
        fail(errors, "README does not state the scenario date")
    try:
        prompt = section(readme, "Operator prompt")
    except ValueError as exc:
        fail(errors, str(exc))
        prompt = ""
    question = "Why did cap rejects increase on Line 2 around 9:20 a.m.?"
    if question not in prompt:
        fail(errors, "operator prompt section is missing the operator question")
    lowered = prompt.lower()
    for banned in ("line 1", "line 3", "compressed"):
        if banned in lowered:
            fail(errors, f"operator prompt mentions {banned}")
    try:
        expected = section(readme, "Expected interpretation")
    except ValueError as exc:
        fail(errors, str(exc))
        expected = ""
    for required in ("line 1", "line 3", "compressed"):
        if required not in expected.lower():
            fail(errors, f"expected interpretation does not discuss {required}")
    if SIMULATED_CAUSE in combined:
        fail(errors, "docs contain the generator cause token")
    for key in LEAK_KEYS:
        if key in combined:
            fail(errors, f"docs contain leak key {key}")
    for node in ("a", "b"):
        rendered = render_node(config, node)
        filename = "node_a.anylog" if node == "a" else "node_b.anylog"
        path = ROOT / "ingestion" / filename
        if not path.exists():
            fail(errors, f"missing {path.name}")
            continue
        if path.read_text(encoding="utf-8") != rendered:
            fail(errors, f"{filename} does not match the command renderer")
        if rendered not in topics:
            fail(errors, f"topics/README.md is missing the {filename} commands")


def check_policies(config: dict, errors: list[str]) -> None:
    policies = build_policies(str(config["timezone"]))
    path = ROOT / "uns" / "plant.json"
    if not path.exists():
        fail(errors, "uns/plant.json is missing")
        return
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    if on_disk != policies:
        fail(errors, "uns/plant.json does not match policies.build_policies()")
    text = path.read_text(encoding="utf-8")
    if SIMULATED_CAUSE in text:
        fail(errors, "plant metadata contains the generator cause token")
    for key in LEAK_KEYS:
        if key in text:
            fail(errors, f"plant metadata contains leak key {key}")
    seen: set[str] = set()
    names: set[str] = set()
    found_relations = set()
    for policy in policies:
        if "object" in policy:
            name = policy["object"]["name"]
            if name in names:
                fail(errors, f"duplicate object {name}")
            names.add(name)
            if "relation" in policy["object"]:
                body = policy["object"]
                found_relations.add((body["relation"], body["subject"], body["target"], body["description"]))
        if "uns" in policy:
            namespace = policy["uns"]["namespace"]
            if namespace in seen:
                fail(errors, f"duplicate namespace {namespace}")
            if "/" in namespace and namespace.rsplit("/", 1)[0] not in seen:
                fail(errors, f"{namespace} is missing its parent namespace")
            seen.add(namespace)
    if found_relations != REQUIRED_RELATIONS:
        fail(errors, f"relationship set mismatch: {found_relations ^ REQUIRED_RELATIONS}")
    logical = {policy["uns"]["namespace"] for policy in policies if "uns" in policy}
    for source in SOURCES.values():
        if source.uns not in logical:
            fail(errors, f"UNS path {source.uns} is not in the plant policies")
        if source.topic in logical:
            fail(errors, f"UNS path repeats MQTT topic {source.topic}")


def check_series(config: dict, errors: list[str]) -> dict[str, float]:
    readings = generate(config)
    grouped = by_source(readings)
    stamps = {reading.payload["timestamp"] for reading in readings}
    for name, rows in grouped.items():
        row_stamps = [row.payload["timestamp"] for row in rows]
        if len(row_stamps) != len(set(row_stamps)):
            fail(errors, f"{name} repeats an event timestamp")
        if set(row_stamps) != stamps:
            fail(errors, f"{name} does not use the shared event clock")
        for row in rows:
            for key in LEAK_KEYS:
                if key in row.payload:
                    fail(errors, f"{name} publishes {key}")
            if SIMULATED_CAUSE in json.dumps(row.payload):
                fail(errors, f"{name} publishes the generator cause token")
            if row.payload["data_label"] != "simulated":
                fail(errors, f"{name} is not labeled simulated")
            if row.node == "a" and not row.topic.startswith("mqtt/node_a/"):
                fail(errors, f"{name} topic is not on node A")
            if row.node == "b" and not row.topic.startswith("mqtt/node_b/"):
                fail(errors, f"{name} topic is not on node B")
    topics_a = {source.topic for source in SOURCES.values() if source.node == "a"}
    topics_b = {source.topic for source in SOURCES.values() if source.node == "b"}
    if topics_a & topics_b:
        fail(errors, "a topic is published to both nodes")

    marks_below = local_clock(config, str(config["timeline"]["inlet_below_min"]))
    marks_above = local_clock(config, str(config["timeline"]["inlet_above_min"]))
    restart = local_clock(config, str(config["timeline"]["line3_restart"]))
    running = local_clock(config, str(config["timeline"]["line3_running"]))
    minimum = float(config["signals"]["inlet_pressure_min_kpa"])
    delay = timedelta(minutes=int(config["timeline"]["inspection_delay_minutes"]))

    inlet_rows = grouped["capper_inlet_pressure"]
    supply_rows = grouped["air_supply_pressure"]
    gaps = []
    below = []
    for inlet, supply in zip(inlet_rows, supply_rows):
        gap = abs(float(inlet.payload["pressure_kpa"]) - float(supply.payload["pressure_kpa"]))
        gaps.append(gap)
        if float(inlet.payload["pressure_kpa"]) < minimum:
            below.append(inlet.when)
    if min(gaps) < 15:
        fail(errors, f"pressure sensors are not distinct; smallest gap is {min(gaps):.2f} kPa")
    if not below or below[0] != marks_below:
        first = below[0].strftime("%H:%M") if below else "none"
        fail(errors, f"inlet drops below minimum at {first}, expected {marks_below.strftime('%H:%M')}")
    if below and below[-1] != marks_above - timedelta(minutes=1):
        fail(errors, "inlet recovery minute does not match inlet_above_min")

    low_inlet = set(below)
    expected_bad = {moment + delay for moment in low_inlet}
    inspection = grouped["inspection_counts"]
    bad_inspection = []
    for row in inspection:
        inspected = int(row.payload["bottles_inspected"])
        rejected = int(row.payload["bottles_rejected_improper_cap"])
        if inspected <= 0:
            fail(errors, "inspection interval has no bottles")
        if rejected / inspected >= 0.03:
            bad_inspection.append(row.when)
    if set(bad_inspection) != expected_bad:
        fail(errors, "inspection reject window does not follow the inlet excursion by the configured delay")

    counts = [int(row.payload["bottles_inspected"]) for row in inspection]
    if min(counts) == max(counts):
        fail(errors, "throughput does not change, so a reject rate is not required")

    bounds = phase_bounds(config)
    rates = {}
    for phase, window in bounds.items():
        rows = [row.payload for row in inspection if in_phase(row.when, window)]
        rejected, inspected, rate = reject_rate(rows)
        rates[phase] = rate
        last = window[1] - timedelta(minutes=1)
        print(
            f"{phase} {window[0].strftime('%H:%M')}-{last.strftime('%H:%M')} "
            f"rejected={rejected} inspected={inspected} rate={rate:.6f}"
        )
    if rates["baseline"] >= 0.02:
        fail(errors, "baseline reject rate is not low")
    if rates["incident"] <= 0.05:
        fail(errors, "incident reject rate did not rise")
    if rates["recovery"] >= 0.02:
        fail(errors, "recovery reject rate did not return toward baseline")
    if rates["incident"] < rates["baseline"] * 4:
        fail(errors, "incident reject rate is not several times the baseline")

    settings = grouped["capper_settings"]
    formats = {row.payload["bottle_format"] for row in settings}
    setpoints = {row.payload["torque_setpoint_nm"] for row in settings}
    minimums = {row.payload["inlet_pressure_min_kpa"] for row in settings}
    if len(formats) != 1 or len(setpoints) != 1 or len(minimums) != 1:
        fail(errors, "capper settings change during the run")
    line1 = grouped["line1_bottle_format"]
    line1_formats = {row.payload["bottle_format"] for row in line1}
    batches = {row.payload["batch_id"] for row in line1}
    effective = {row.payload["effective_time"] for row in line1}
    if line1_formats != formats:
        fail(errors, "Line 1 bottle format does not match the Line 2 capper format")
    if batches != {f"L1-{str(config['scenario_date']).replace('-', '')}-A"}:
        fail(errors, f"unexpected batch ids {batches}")
    expected_effective = utc_stamp(local_clock(config, str(config["production"]["effective_local"])))
    if effective != {expected_effective}:
        fail(errors, f"effective_time {effective} is not {expected_effective}")
    incident_rows = [row for row in line1 if in_phase(row.when, bounds["incident"])]
    if not incident_rows:
        fail(errors, "Line 1 has no format record during the incident")

    states = {row.when: row.payload["run_state"] for row in grouped["line3_run_state"]}
    if states[restart] != "starting":
        fail(errors, "Line 3 does not restart at the configured minute")
    if states[running] != "running":
        fail(errors, "Line 3 does not reach running at the configured minute")
    if any(states[moment] != "stopped" for moment in states if moment < restart):
        fail(errors, "Line 3 is not stopped before the restart")

    torque_rows = grouped["capper_torque"]
    baseline_torque = [
        float(row.payload["torque_nm"]) for row in torque_rows if row.when < marks_below
    ]
    incident_torque = [
        float(row.payload["torque_nm"])
        for row in torque_rows
        if marks_below <= row.when < marks_above
    ]
    baseline_sigma = stdev(baseline_torque)
    incident_sigma = stdev(incident_torque)
    print(f"torque stdev baseline={baseline_sigma:.4f} incident={incident_sigma:.4f} N·m")
    if incident_sigma < baseline_sigma * 3:
        fail(errors, "incident torque is not more variable than the baseline")

    supply_by_time = {row.when: float(row.payload["pressure_kpa"]) for row in supply_rows}
    restart_supply = supply_by_time[restart]
    later = [moment for moment, value in supply_by_time.items() if moment > restart and restart_supply - value >= 40]
    supply_drop = min(later) if later else restart
    if not later:
        fail(errors, "supply pressure does not decline after the Line 3 restart")
    reject_rise = min(bad_inspection) if bad_inspection else marks_below
    inlet_at_below = next(row for row in inlet_rows if row.when == below[0])
    print(
        "order "
        f"restart={restart.strftime('%H:%M')} "
        f"supply_drop={supply_drop.strftime('%H:%M')} ({supply_by_time[supply_drop]:.1f} kPa, was {restart_supply:.1f}) "
        f"inlet_below={below[0].strftime('%H:%M')} ({float(inlet_at_below.payload['pressure_kpa']):.1f} kPa) "
        f"reject_rise={reject_rise.strftime('%H:%M')} "
        f"inlet_recover={marks_above.strftime('%H:%M')} "
        f"reject_recover={(marks_above + delay).strftime('%H:%M')}"
    )
    if not (restart < supply_drop <= marks_below < reject_rise):
        fail(errors, "event order is not restart, supply drop, inlet below minimum, then rejects")
    if reject_rise - below[0] != delay:
        fail(errors, "reject increase does not preserve the inspection delay")

    same_clock = Counter(reading.payload["timestamp"] for reading in readings)
    if any(count != len(SOURCES) for count in same_clock.values()):
        fail(errors, "sources do not share one timestamp per minute")
    if scenario_id(config) not in readings[0].payload["scenario_id"]:
        fail(errors, "scenario_id does not follow the scenario date")

    nine_twenty = local_clock(config, "09:20")
    offset_hours = nine_twenty.utcoffset().total_seconds() / 3600
    print(f"09:20 plant = {utc_stamp(nine_twenty)} UTC offset {offset_hours:+.0f} hours")
    if str(config["timezone"]) == "UTC" and str(config["scenario_date"]) == "2026-03-18":
        if utc_stamp(nine_twenty) != "2026-03-18 09:20:00":
            fail(errors, "2026-03-18 09:20 UTC is not stored as 2026-03-18 09:20:00")
    return rates


def main() -> int:
    config = load_config()
    errors: list[str] = []
    check_policies(config, errors)
    rates = check_series(config, errors)
    check_readme(config, errors)
    if errors:
        print(f"{len(errors)} check(s) failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print(
        "local scenario checks passed "
        f"(baseline {rates['baseline']:.4%}, incident {rates['incident']:.4%}, recovery {rates['recovery']:.4%})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
