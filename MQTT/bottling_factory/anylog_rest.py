#!/usr/bin/env python3
"""POST a command to an AnyLog REST port.

Authorization comes from ANYLOG_AUTHORIZATION when the node requires it.
The value is never written to disk by these scripts.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class RestError(RuntimeError):
    def __init__(self, url: str, detail: str) -> None:
        super().__init__(f"{url}: {detail}")
        self.url = url
        self.detail = detail


def rest_target(url: str) -> str:
    text = url.strip()
    if not text.startswith("http"):
        text = "http://" + text
    return text.rstrip("/")


def rest_command(command: str) -> str:
    """One physical line, without the CLI <...> wrapper."""
    text = " ".join(command.split())
    if text.startswith("<") and text.endswith(">"):
        text = text[1:-1].strip()
    return text


def _json_body_command(command: str) -> bool:
    # This node accepts get/help/blockchain in a JSON body. run, drop, and
    # exit are recognized only when the command is the HTTP command header.
    word = command.split(None, 1)[0].lower()
    return word in {"get", "help", "blockchain"}


def _error_detail(exc: urllib.error.HTTPError) -> str:
    # AnyLog often puts the JSON error in the HTTP reason phrase and then
    # closes a chunked body early. Reading that body raises IncompleteRead.
    reason = getattr(exc, "reason", "") or ""
    try:
        body = exc.read().decode(errors="replace").strip()
    except Exception:
        body = ""
    detail = body or str(reason).strip() or str(exc)
    return f"HTTP {exc.code} {detail}"


def post_command(url: str, command: str, timeout: float = 60) -> str:
    target = rest_target(url)
    command = rest_command(command)
    headers = {
        "User-Agent": "AnyLog/1.23",
        "AnyLog-Agent": "AnyLog/1.23",
    }
    authorization = os.environ.get("ANYLOG_AUTHORIZATION", "").strip()
    if authorization:
        headers["Authorization"] = authorization
    if _json_body_command(command):
        headers["Content-Type"] = "application/json"
        payload = json.dumps({"command": command, "AnyLog-Agent": "AnyLog/1.23"}).encode()
    else:
        headers["command"] = command
        payload = b""
    request = urllib.request.Request(target, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode().strip()
    except urllib.error.HTTPError as exc:
        raise RestError(target, _error_detail(exc)) from exc
    except urllib.error.URLError as exc:
        raise RestError(target, str(exc.reason)) from exc


def _policy_request(url: str, command: str, policy: dict, master: str) -> str:
    target = rest_target(url)
    ledger = master.strip() or "!ledger_conn"
    payload = f"new_policy={json.dumps(policy)}\n".encode()
    headers = {
        "User-Agent": "AnyLog/1.23",
        "AnyLog-Agent": "AnyLog/1.23",
        "command": f"{command} and local=true and master={ledger}",
        "Content-Type": "text/plain",
    }
    authorization = os.environ.get("ANYLOG_AUTHORIZATION", "").strip()
    if authorization:
        headers["Authorization"] = authorization
    request = urllib.request.Request(target, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read().decode().strip()
    except urllib.error.HTTPError as exc:
        raise RestError(target, _error_detail(exc)) from exc
    except urllib.error.URLError as exc:
        raise RestError(target, str(exc.reason)) from exc


def drop_policy(url: str, policy_id: str, master: str = "!ledger_conn") -> str:
    target = rest_target(url)
    ledger = master.strip() or "!ledger_conn"
    headers = {
        "User-Agent": "AnyLog/1.23",
        "AnyLog-Agent": "AnyLog/1.23",
        "command": (
            f"blockchain drop policy where id = {policy_id} "
            f"and local=true and master={ledger}"
        ),
        "Content-Type": "text/plain",
    }
    authorization = os.environ.get("ANYLOG_AUTHORIZATION", "").strip()
    if authorization:
        headers["Authorization"] = authorization
    request = urllib.request.Request(target, data=b"", headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read().decode().strip()
    except urllib.error.HTTPError as exc:
        raise RestError(target, _error_detail(exc)) from exc
    except urllib.error.URLError as exc:
        raise RestError(target, str(exc.reason)) from exc


def insert_policy(url: str, policy: dict, master: str = "!ledger_conn") -> str:
    return _policy_request(
        url,
        "blockchain insert where policy=!new_policy",
        policy,
        master,
    )


def replace_policy(url: str, policy_id: str, policy: dict, master: str = "!ledger_conn") -> str:
    target = rest_target(url)
    _ = master
    payload = f"new_policy={json.dumps(policy)}\n".encode()
    headers = {
        "User-Agent": "AnyLog/1.23",
        "AnyLog-Agent": "AnyLog/1.23",
        "command": f"blockchain replace policy {policy_id} with !new_policy",
        "Content-Type": "text/plain",
    }
    authorization = os.environ.get("ANYLOG_AUTHORIZATION", "").strip()
    if authorization:
        headers["Authorization"] = authorization
    request = urllib.request.Request(target, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read().decode().strip()
    except urllib.error.HTTPError as exc:
        raise RestError(target, _error_detail(exc)) from exc
    except urllib.error.URLError as exc:
        raise RestError(target, str(exc.reason)) from exc
