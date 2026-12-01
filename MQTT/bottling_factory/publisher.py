#!/usr/bin/env python3
"""Publish the bottling plant to the two node brokers.

    python publisher.py
    python publisher.py --sleep 60
    python publisher.py --once
    python publisher.py --dry-run

The default run stays up and stamps every row with the current time. The
shift runs from 06:00 to 18:00, the Line 3 air incident repeats every morning,
and the plant is idle overnight. Ctrl-C stops it. `--once` is the original
08:40–09:50 replay, which keeps that scenario clock, drops this demo's tables,
and exits.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

from anylog_rest import RestError, post_command
from config_loader import load_config
from scenario import NODE_TABLES, SOURCES, Reading, generate, minute_readings, utc_stamp, zone

LOGGER = logging.getLogger("bottling")


def _local_tables(body: str) -> set[str]:
    """Table names whose local file is present.

    After a drop, AnyLog still lists the table with local DBMS `-` while the
    blockchain policy remains. Dropping that row again returns err 3.
    """
    names: set[str] = set()
    for line in body.splitlines():
        if "|" not in line:
            continue
        cells = [cell.strip() for cell in line.split("|")]
        if len(cells) < 3:
            continue
        name = cells[1]
        local = cells[2]
        if not name or name.lower() == "table name" or set(name) <= {"-"}:
            continue
        if local in {"", "-"}:
            continue
        names.add(name)
    return names


def _database_names(body: str) -> set[str]:
    names: set[str] = set()
    for line in body.splitlines():
        if "|" not in line:
            continue
        name = line.split("|", 1)[0].strip()
        if not name or name.lower().startswith("logical") or set(name) <= {"-"}:
            continue
        names.add(name)
    return names


def _ensure_database(url: str, dbms: str) -> None:
    listed = _database_names(post_command(url, "get databases"))
    if dbms in listed:
        return
    command = f"connect dbms {dbms} where type = sqlite"
    LOGGER.info("%s", command)
    post_command(url, command)


def _drop_tables(config: dict) -> None:
    dbms = config["dbms"]
    tables = [table for group in NODE_TABLES.values() for table in group]
    owned = {table: node for node, group in NODE_TABLES.items() for table in group}
    for node in ("a", "b"):
        url = str(config["nodes"][node]["rest"])
        try:
            _ensure_database(url, dbms)
            listed = _local_tables(post_command(url, f"get tables where dbms = {dbms}"))
        except RestError as exc:
            raise SystemExit(str(exc)) from exc
        for table in tables:
            if table not in listed:
                if owned[table] == node:
                    LOGGER.info("node %s %s.%s is not on the node; nothing to drop", node, dbms, table)
                continue
            command = f"drop table {table} where dbms = {dbms}"
            LOGGER.info("node %s %s", node, command)
            try:
                body = post_command(url, command)
            except RestError as exc:
                raise SystemExit(str(exc)) from exc
            if body:
                LOGGER.info("%s", body)


def _print_summary(config: dict, readings: list[Reading]) -> None:
    timezone_name = config["timezone"]
    print(f"scenario {config['scenario_date']} timezone {timezone_name} events {len(readings)}")
    counts: dict[str, int] = {}
    for reading in readings:
        counts[reading.topic] = counts.get(reading.topic, 0) + 1
    for topic, count in counts.items():
        source = next(item for item in readings if item.topic == topic)
        print(f"{source.node} {config['nodes'][source.node]['broker_host']}:{config['nodes'][source.node]['broker_port']} {topic} -> {source.uns} rows {count}")
    interesting = {"09:11", "09:12", "09:13", "09:16", "09:20", "09:34", "09:38"}
    for reading in readings:
        local = reading.when.strftime("%H:%M")
        if local not in interesting:
            continue
        if reading.source not in {
            "line3_run_state",
            "air_supply_pressure",
            "capper_inlet_pressure",
            "capper_torque",
            "inspection_counts",
            "capper_settings",
            "line1_bottle_format",
        }:
            continue
        print(
            f"{reading.when.strftime('%H:%M')} {timezone_name} {utc_stamp(reading.when)} UTC "
            f"{reading.source} {json.dumps(reading.payload, separators=(',', ':'))}"
        )


class Broker:
    def __init__(self, node: str, host: str, port: int, qos: int, retain: bool) -> None:
        import paho.mqtt.client as mqtt

        self.node = node
        self.label = f"{host}:{port}"
        self.qos = qos
        self.retain = retain
        self.connected = False
        self._mqtt = mqtt
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"bottling-node-{node}",
            protocol=mqtt.MQTTv311,
        )
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self._host = host
        self._port = port

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            self.connected = False
            LOGGER.error("%s connect failed: %s", self.label, reason_code)
            return
        self.connected = True
        LOGGER.info("connected node %s %s", self.node, self.label)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        self.connected = False
        LOGGER.warning("disconnected %s: %s", self.label, reason_code)

    def connect(self) -> bool:
        try:
            self.client.connect(self._host, self._port, keepalive=60)
        except OSError as exc:
            LOGGER.error("cannot reach %s (%s)", self.label, exc)
            return False
        self.client.loop_start()
        return True

    def close(self) -> None:
        try:
            self.client.disconnect()
        except Exception:
            LOGGER.debug("disconnect failed for %s", self.label, exc_info=True)
        finally:
            self.client.loop_stop()

    def publish(self, topic: str, payload: dict) -> None:
        encoded = json.dumps(payload, separators=(",", ":"))
        result = self.client.publish(topic, payload=encoded, qos=self.qos, retain=self.retain)
        if result.rc != self._mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"publish to {self.label} {topic} failed rc={result.rc}")
        # QoS 0 only queues the packet. Disconnecting before the network loop
        # writes it drops the replay, and the node still shows zero messages.
        result.wait_for_publish(timeout=10)
        if not result.is_published():
            raise RuntimeError(f"publish to {self.label} {topic} was not written")


def _minute_line(moment: datetime, readings: list[Reading]) -> str:
    by_source = {reading.source: reading.payload for reading in readings}
    return (
        f"{moment.strftime('%Y-%m-%d %H:%M:%S %Z')} "
        f"line3={by_source['line3_run_state']['run_state']} "
        f"supply={by_source['air_supply_pressure']['pressure_kpa']} "
        f"inlet={by_source['capper_inlet_pressure']['pressure_kpa']} "
        f"torque={by_source['capper_torque']['torque_nm']} "
        f"inspected={by_source['inspection_counts']['bottles_inspected']} "
        f"rejected={by_source['inspection_counts']['bottles_rejected_improper_cap']}"
    )


def _open_brokers(config: dict) -> list[Broker] | None:
    publish_settings = config.get("publish") or {}
    qos = int(publish_settings.get("qos", 0))
    retain = bool(publish_settings.get("retain", False))
    brokers = {
        node: Broker(
            node,
            str(config["nodes"][node]["broker_host"]),
            int(config["nodes"][node]["broker_port"]),
            qos,
            retain,
        )
        for node in ("a", "b")
    }
    opened = [broker for broker in brokers.values() if broker.connect()]
    if len(opened) != 2:
        for broker in opened:
            broker.close()
        LOGGER.error("both brokers must connect before any rows are published")
        return None
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not all(broker.connected for broker in opened):
        time.sleep(0.05)
    if not all(broker.connected for broker in opened):
        for broker in opened:
            broker.close()
        LOGGER.error("both brokers must finish the handshake")
        return None
    return opened


def _broker_for(opened: list[Broker]) -> dict[str, Broker]:
    return {broker.node: broker for broker in opened}


def publish(config: dict, readings: list[Reading], replace: bool, sleep_seconds: float) -> int:
    opened = _open_brokers(config)
    if opened is None:
        return 1
    brokers = _broker_for(opened)

    if replace:
        try:
            _drop_tables(config)
        except SystemExit:
            for broker in opened:
                broker.close()
            raise

    sent = 0
    previous = None
    try:
        for reading in readings:
            if previous is not None and reading.when != previous and sleep_seconds > 0:
                time.sleep(sleep_seconds)
            brokers[reading.node].publish(reading.topic, reading.payload)
            sent += 1
            previous = reading.when
    finally:
        for broker in opened:
            broker.close()
    LOGGER.info("published %s messages", sent)
    return 0


def _current_plant_time(config: dict) -> datetime:
    return datetime.now(zone(config)).replace(microsecond=0)


def _scale_inspection(readings: list[Reading], interval_seconds: int, carry: list[float]) -> None:
    """Turn the per-minute counts into the bottles for this real interval.

    Fractional bottles carry into the next sample so a one-second publish
    still adds up to the minute rate instead of rounding every row to zero.
    """
    inspection = next(reading for reading in readings if reading.source == "inspection_counts")
    per_minute_inspected = int(inspection.payload["bottles_inspected"])
    per_minute_rejected = int(inspection.payload["bottles_rejected_improper_cap"])
    scale = interval_seconds / 60.0
    carry[0] += per_minute_inspected * scale
    carry[1] += per_minute_rejected * scale
    inspected = int(carry[0])
    rejected = int(carry[1])
    carry[0] -= inspected
    carry[1] -= rejected
    if rejected > inspected:
        rejected = inspected
        carry[1] = 0.0
    inspection.payload["interval_seconds"] = interval_seconds
    inspection.payload["bottles_inspected"] = inspected
    inspection.payload["bottles_rejected_improper_cap"] = rejected


def run_live(config: dict, sleep_seconds: float) -> int:
    opened = _open_brokers(config)
    if opened is None:
        return 1
    brokers = _broker_for(opened)
    LOGGER.info(
        "live %s using the current time; sample every %.3gs; shift %s-%s; ctrl-c to stop",
        config["timezone"],
        sleep_seconds,
        str((config.get("shift") or {}).get("start", "06:00")),
        str((config.get("shift") or {}).get("end", "18:00")),
    )
    sent = 0
    previous: datetime | None = None
    carry = [0.0, 0.0]
    try:
        while True:
            moment = _current_plant_time(config)
            if previous is not None and moment <= previous:
                remaining = (previous + timedelta(seconds=1) - datetime.now(zone(config))).total_seconds()
                if remaining > 0:
                    time.sleep(remaining)
                continue
            interval = max(1, int(round(sleep_seconds or 1)))
            if previous is not None:
                interval = max(1, int((moment - previous).total_seconds()))
            batch = minute_readings(config, moment)
            _scale_inspection(batch, interval, carry)
            for reading in batch:
                brokers[reading.node].publish(reading.topic, reading.payload)
                sent += 1
            LOGGER.info("%s", _minute_line(moment, batch))
            previous = moment
            if sleep_seconds > 0:
                time.sleep(sleep_seconds)
    except KeyboardInterrupt:
        LOGGER.info("stopping after %s messages", sent)
        return 0
    finally:
        for broker in opened:
            broker.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish the bottling plant to two AnyLog brokers.")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true", help="Print the one-shift scenario. Do not connect.")
    parser.add_argument("--once", action="store_true", help="Publish the 08:40-09:50 shift and exit.")
    parser.add_argument("--no-replace", action="store_true", help="With --once, publish without dropping this demo's tables.")
    parser.add_argument("--sleep", type=float, default=None, help="Seconds between samples. Live rows use the current time.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = load_config(args.config)
    if args.dry_run:
        _print_summary(config, generate(config))
        return 0
    if args.once:
        sleep_seconds = args.sleep
        if sleep_seconds is None:
            sleep_seconds = float((config.get("publish") or {}).get("replay_sleep_seconds", 0))
        if args.no_replace:
            LOGGER.warning("publishing without dropping %s tables; a second run can duplicate event_id values", config["dbms"])
        return publish(config, generate(config), replace=not args.no_replace, sleep_seconds=sleep_seconds)
    sleep_seconds = args.sleep
    if sleep_seconds is None:
        sleep_seconds = float((config.get("publish") or {}).get("live_sleep_seconds", 1))
    return run_live(config, sleep_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
