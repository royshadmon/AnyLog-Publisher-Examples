#!/usr/bin/env python3
"""Insert bottling_plant UNS and relationship policies through Node A.

Usage:
    python uns/publish_plant.py
    python uns/publish_plant.py http://127.0.0.1:32149
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from anylog_rest import RestError, drop_policy, insert_policy, post_command, replace_policy  # noqa: E402
from config_loader import load_config  # noqa: E402
from policies import PLANT_JSON  # noqa: E402
from scenario import SOURCES  # noqa: E402


def blockchain_get(conn: str, command: str) -> str:
    body = post_command(conn, command)
    if body in ("", "[]"):
        return ""
    return body


def _one_id(body: str) -> str | None:
    text = body.strip()
    if not text or text == "[]":
        return None
    if text[:1] in "[{":
        parsed = json.loads(text)
        if isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], str):
            text = parsed[0]
        elif isinstance(parsed, str):
            text = parsed
        else:
            return None
    found = text.strip().strip('"')
    if len(found) == 32 and all(char in "0123456789abcdef" for char in found):
        return found
    return None


def object_id(conn: str, reference: str) -> str:
    """Resolve an object by name, then by description.

    Leaf UNS entries name the data object MQTT ingestion creates
    ("object for MQTT <topic>"). When that object is not on the ledger yet,
    the measurement object this demo defines (meas_<source>) is used instead.
    """
    for field in ("name", "description"):
        found = _one_id(
            blockchain_get(
                conn,
                f'blockchain get object where {field}="{reference}" bring [*][id]',
            )
        )
        if found:
            return found
    for source in SOURCES.values():
        if reference != f"object for MQTT {source.topic}":
            continue
        found = _one_id(
            blockchain_get(
                conn,
                f'blockchain get object where name="meas_{source.name}" bring [*][id]',
            )
        )
        if found:
            return found
    raise SystemExit(f"No single object id for {reference}")


def _stored_policy(conn: str, command: str) -> dict | None:
    body = blockchain_get(conn, command)
    if not body:
        return None
    parsed = json.loads(body)
    if isinstance(parsed, list):
        if not parsed:
            return None
        if len(parsed) != 1:
            raise SystemExit(f"Expected one policy from {command}: {body[:200]!r}")
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        raise SystemExit(f"Unexpected policy payload from {command}: {body[:200]!r}")
    return parsed


def _apply(stored: dict, key: str, updates: dict) -> bool:
    body = stored[key]
    changed = False
    for field, value in updates.items():
        if body.get(field) != value:
            body[field] = value
            changed = True
    return changed


def _drop_policy(conn: str, master: str, kind: str, field: str, value: str) -> None:
    stored = _stored_policy(conn, f'blockchain get {kind} where {field}="{value}"')
    if not stored:
        return
    policy_id = stored[kind]["id"]
    drop_policy(conn, policy_id, master)
    print(f"dropped {kind} {value}")


def insert_object(conn: str, master: str, policy: dict) -> None:
    name = policy["object"]["name"]
    stored = _stored_policy(conn, f'blockchain get object where name="{name}"')
    if stored:
        description = policy["object"].get("description")
        if description and _apply(stored, "object", {"description": description}):
            replace_policy(conn, stored["object"]["id"], stored, master)
            print(f"updated object {name}")
        else:
            print(f"exists object {name}")
        return
    insert_policy(conn, policy, master)
    print(f"published object {name}")


def publish(conn: str, master: str, policies: list) -> None:
    assets = []
    relations = []
    namespaces = []
    for policy in policies:
        if "object" in policy and "relation" in policy["object"]:
            relations.append(policy)
        elif "object" in policy:
            assets.append(policy)
        elif "uns" in policy:
            namespaces.append(policy)
        else:
            raise SystemExit("policy is neither object nor uns")

    for policy in assets:
        insert_object(conn, master, policy)

    for policy in relations:
        body = dict(policy["object"])
        name = body["name"]
        subject_name = body["subject"]
        target_name = body["target"]
        resolved = {
            "description": body["description"],
            "subject_name": subject_name,
            "target_name": target_name,
            "subject": object_id(conn, subject_name),
            "target": object_id(conn, target_name),
        }
        stored = _stored_policy(conn, f'blockchain get object where name="{name}"')
        if stored:
            if _apply(stored, "object", resolved):
                replace_policy(conn, stored["object"]["id"], stored, master)
                print(f"updated object {name}")
            else:
                print(f"exists object {name}")
            continue
        body.update(resolved)
        insert_policy(conn, {"object": body}, master)
        print(f"published object {name}")

    for policy in namespaces:
        uns = dict(policy["uns"])
        namespace = uns["namespace"]
        reference = uns.get("object_id")
        if reference:
            uns["object_id"] = object_id(conn, reference)
        stored = _stored_policy(conn, f'blockchain get uns where namespace="{namespace}"')
        if stored:
            updates = {
                field: uns[field]
                for field in ("object_id", "dbms", "table", "where")
                if field in uns
            }
            if _apply(stored, "uns", updates):
                replace_policy(conn, stored["uns"]["id"], stored, master)
                print(f"updated {namespace}")
            else:
                print(f"exists {namespace}")
            continue
        if "/" in namespace:
            parent = namespace.rsplit("/", 1)[0]
            parent_id = _one_id(
                blockchain_get(
                    conn,
                    f'blockchain get uns where namespace="{parent}" bring [*][id]',
                )
            )
            if not parent_id:
                raise SystemExit(f"No parent policy for {parent}")
            uns["parent"] = parent_id
        insert_policy(conn, {"uns": uns}, master)
        print(f"published {namespace}")

    # Namespace nodes that name an asset but never reach a table.
    for namespace in (
        "bottling_plant/line_2/filler",
        "bottling_plant/line_3/equipment",
    ):
        _drop_policy(conn, master, "uns", "namespace", namespace)
    _drop_policy(conn, master, "object", "name", "asset_line_3_equipment")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish the bottling plant UNS and relationships.")
    parser.add_argument("conn", nargs="?", help="Node A REST URL. Defaults to nodes.a.rest in config.yaml.")
    parser.add_argument("--config", type=Path, default=None)
    args = parser.parse_args(argv)
    config = load_config(args.config)
    conn = args.conn or str(config["nodes"]["a"]["rest"])
    if not conn.startswith("http"):
        conn = "http://" + conn
    with PLANT_JSON.open(encoding="utf-8") as handle:
        policies = json.load(handle)
    try:
        publish(conn, str(config["master_node"]), policies)
    except RestError as exc:
        print(exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
