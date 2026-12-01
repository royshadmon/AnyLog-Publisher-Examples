#!/usr/bin/env python3
"""Install or print the MQTT ingestion commands for both nodes.

    python install_ingestion.py --print
    python install_ingestion.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

from anylog_rest import RestError, post_command
from commands import http_command, render_node
from config_loader import ROOT, load_config
from scenario import SOURCES


def write_commands(config: dict) -> None:
    destination = ROOT / "ingestion"
    destination.mkdir(exist_ok=True)
    for node, filename in (("a", "node_a.anylog"), ("b", "node_b.anylog")):
        path = destination / filename
        path.write_text(render_node(config, node), encoding="utf-8")
        print(path)


def install(config: dict) -> int:
    failures = 0
    for source in SOURCES.values():
        url = str(config["nodes"][source.node]["rest"])
        print(f"node {source.node} {source.topic}")
        try:
            current = post_command(url, "get msg client")
        except RestError as exc:
            print(exc)
            failures += 1
            continue
        if source.topic in current:
            print("already subscribed")
            continue
        try:
            body = post_command(url, http_command(config, source))
        except RestError as exc:
            print(exc)
            failures += 1
            continue
        if body:
            print(body)
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Install AnyLog MQTT clients for the bottling demo.")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--print", action="store_true", help="Print the CLI commands and do not contact the nodes.")
    parser.add_argument("--write", action="store_true", help="Rewrite ingestion/node_a.anylog and ingestion/node_b.anylog.")
    args = parser.parse_args()
    config = load_config(args.config)
    if args.write:
        write_commands(config)
    if args.print or args.write:
        print(render_node(config, "a"))
        print(render_node(config, "b"))
        return 0
    return install(config)


if __name__ == "__main__":
    raise SystemExit(main())
