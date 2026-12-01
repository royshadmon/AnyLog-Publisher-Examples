#!/usr/bin/env python3
"""AnyLog message-client commands for the two bottling nodes."""

from __future__ import annotations

from typing import Any

from scenario import SOURCES, Source


def _local_broker(host: str) -> bool:
    return host.strip().lower() in {"127.0.0.1", "localhost"}


def _column_clause(name: str, kind: str) -> str:
    return f'column.{name}.{kind}="bring [{name}]"'


def command_lines(config: dict[str, Any], source: Source) -> list[str]:
    node = config["nodes"][source.node]
    host = str(node["broker_host"]).strip()
    broker = ["broker=local"] if _local_broker(host) else [f"broker={host}", f"port={int(node['broker_port'])}"]
    columns = [_column_clause(name, kind) for name, kind in source.columns]
    topic_body = " and\n    ".join(
        [
            f"name={source.topic}",
            f'dbms="{config["dbms"]}"',
            f'table="{source.table}"',
            "dynamic=true",
            *columns,
        ]
    )
    preamble = " and\n  ".join(
        [
            *broker,
            "user-agent=anylog",
            "master_node=!ledger_conn",
            "log=false",
        ]
    )
    return [
        "<run msg client where",
        f"  {preamble} and",
        "  topic=(",
        f"    {topic_body}",
        "  )>",
    ]


def render_node(config: dict[str, Any], node: str) -> str:
    blocks = ["\n".join(command_lines(config, source)) for source in SOURCES.values() if source.node == node]
    return "\n\n".join(blocks) + "\n"


def http_command(config: dict[str, Any], source: Source) -> str:
    # The CLI block is wrapped in <...> and broken across lines. REST wants
    # one line and does not use that wrapper.
    text = " ".join(" ".join(command_lines(config, source)).split())
    if text.startswith("<") and text.endswith(">"):
        text = text[1:-1].strip()
    return text
