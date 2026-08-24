from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

from .discovery import discover_files, DiscoveredFile


@dataclass(slots=True)
class SchemaProbeResult:
    path: str
    host: str
    kind: str
    shape: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def probe_schemas(source_roots: list[Path] | None = None, sample_limit: int = 3) -> list[SchemaProbeResult]:
    results: list[SchemaProbeResult] = []
    seen_signatures: set[str] = set()

    for item in discover_files(source_roots):
        signature = f"{item.kind}:{item.summary}"
        if signature in seen_signatures and item.kind != "json":
            continue
        seen_signatures.add(signature)

        try:
            if item.kind == "chat_session":
                results.append(_probe_chat_session(item))
            elif item.kind == "agent_transcript":
                results.append(_probe_agent_transcript(item))
            elif item.kind == "codex_session":
                results.append(_probe_jsonl_types(item, payload_key="payload"))
            elif item.kind == "copilot_cli_session":
                results.append(_probe_jsonl_types(item, payload_key="data"))
            elif item.kind == "sqlite":
                results.append(_probe_sqlite(item))
            elif item.kind == "json":
                results.append(_probe_json(item))
        except Exception as exc:  # noqa: BLE001
            results.append(
                SchemaProbeResult(
                    path=str(item.path),
                    host=item.host,
                    kind=item.kind,
                    notes=[f"probe failed: {exc.__class__.__name__}: {exc}"],
                )
            )

        if len(results) >= sample_limit * 8:
            break

    return results


def _probe_chat_session(item: DiscoveredFile) -> SchemaProbeResult:
    payload = json.loads(item.path.read_text(encoding="utf-8"))
    requests = payload.get("requests") if isinstance(payload, dict) else None
    request_shape: dict[str, Any] = {}
    response_kinds: set[str] = set()

    if isinstance(requests, list) and requests:
        first = requests[0]
        if isinstance(first, dict):
            request_shape = {key: _type_name(value) for key, value in first.items()}
            for chunk in first.get("response") or []:
                if isinstance(chunk, dict):
                    if "kind" in chunk:
                        response_kinds.add(str(chunk["kind"]))
                    elif "value" in chunk:
                        response_kinds.add("text_value")

    return SchemaProbeResult(
        path=str(item.path),
        host=item.host,
        kind=item.kind,
        shape={
            "top_level_keys": list(payload.keys()) if isinstance(payload, dict) else [_type_name(payload)],
            "request_count": len(requests) if isinstance(requests, list) else 0,
            "request_shape": request_shape,
            "response_kinds": sorted(response_kinds),
            "workspace": item.workspace_path,
            "remote_host": item.remote_host,
        },
    )


def _probe_agent_transcript(item: DiscoveredFile) -> SchemaProbeResult:
    lines = item.path.read_text(encoding="utf-8", errors="ignore").splitlines()
    roles: set[str] = set()
    content_types: set[str] = set()
    for line in lines[:20]:
        if not line.strip():
            continue
        payload = json.loads(line)
        roles.add(str(payload.get("role", "unknown")))
        message = payload.get("message")
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, list):
                for entry in content:
                    if isinstance(entry, dict) and "type" in entry:
                        content_types.add(str(entry["type"]))

    return SchemaProbeResult(
        path=str(item.path),
        host=item.host,
        kind=item.kind,
        shape={
            "line_count": len(lines),
            "roles": sorted(roles),
            "content_types": sorted(content_types),
            "workspace": item.workspace_path,
        },
    )


def _probe_jsonl_types(item: DiscoveredFile, payload_key: str) -> SchemaProbeResult:
    lines = item.path.read_text(encoding="utf-8", errors="ignore").splitlines()
    types: set[str] = set()
    nested_types: set[str] = set()
    for line in lines[:40]:
        if not line.strip():
            continue
        payload = json.loads(line)
        types.add(str(payload.get("type", "unknown")))
        nested = payload.get(payload_key)
        if isinstance(nested, dict) and nested.get("type"):
            nested_types.add(str(nested.get("type")))
            item_payload = nested.get("item")
            if isinstance(item_payload, dict) and item_payload.get("type"):
                nested_types.add(str(item_payload.get("type")))
    return SchemaProbeResult(
        path=str(item.path),
        host=item.host,
        kind=item.kind,
        shape={
            "line_count": len(lines),
            "types": sorted(types),
            "nested_types": sorted(nested_types),
            "workspace": item.workspace_path,
        },
    )


def _probe_sqlite(item: DiscoveredFile) -> SchemaProbeResult:
    conn = sqlite3.connect(f"file:{item.path}?mode=ro", uri=True)
    try:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
        chat_keys: list[str] = []
        if "ItemTable" in tables:
            rows = conn.execute(
                "SELECT key FROM ItemTable WHERE lower(key) LIKE '%chat%' OR lower(key) LIKE '%copilot%' OR lower(key) LIKE '%composer%' LIMIT 12"
            ).fetchall()
            chat_keys = [row[0] for row in rows]
        return SchemaProbeResult(
            path=str(item.path),
            host=item.host,
            kind=item.kind,
            shape={"tables": tables, "chat_keys": chat_keys},
        )
    finally:
        conn.close()


def _probe_json(item: DiscoveredFile) -> SchemaProbeResult:
    payload = json.loads(item.path.read_text(encoding="utf-8", errors="ignore"))
    if isinstance(payload, dict):
        shape = {key: _type_name(value) for key, value in list(payload.items())[:12]}
    elif isinstance(payload, list):
        shape = {"items": len(payload), "first_item": _type_name(payload[0]) if payload else "empty"}
    else:
        shape = {"value": _type_name(payload)}
    return SchemaProbeResult(path=str(item.path), host=item.host, kind=item.kind, shape=shape)


def _type_name(value: Any) -> str:
    if isinstance(value, dict):
        return f"object[{len(value)}]"
    if isinstance(value, list):
        if not value:
            return "list[0]"
        first = value[0]
        return f"list[{len(value)}<{_type_name(first)}>]"
    return type(value).__name__


def write_probe_report(results: list[SchemaProbeResult], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "schema_probe.json"
    report_path.write_text(json.dumps([result.to_dict() for result in results], indent=2), encoding="utf-8")
    return report_path
