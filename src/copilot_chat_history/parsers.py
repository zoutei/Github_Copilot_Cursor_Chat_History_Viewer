from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .discovery import DiscoveredFile
from .models import Conversation, Message, RelatedPlan, SourceArtifact, utc_now_iso


SKIP_CLAUDE_TYPES = {
    "queue-operation",
    "attachment",
    "system",
    "last-prompt",
    "mode",
}


def parse_discovered_file(item: DiscoveredFile) -> list[Conversation]:
    if item.kind == "chat_session":
        return [parse_chat_session(item)]
    if item.kind in {"agent_transcript", "cursor_subagent"}:
        return [parse_agent_transcript(item)]
    if item.kind in {"claude_session", "claude_subagent"}:
        return [parse_claude_session(item)]
    if item.kind == "codex_session":
        return [parse_codex_session(item)]
    if item.kind == "copilot_cli_session":
        return [parse_copilot_cli_session(item)]
    return []


def parse_chat_session(item: DiscoveredFile) -> Conversation:
    payload = json.loads(item.path.read_text(encoding="utf-8"))
    requests = payload.get("requests") if isinstance(payload, dict) else []
    messages: list[Message] = []

    for request in requests or []:
        if not isinstance(request, dict):
            continue
        user_text = extract_copilot_message_text(request.get("message"))
        timestamp = ms_to_iso(request.get("timestamp") or payload.get("creationDate"))
        if user_text.strip():
            messages.append(
                Message(
                    role="user",
                    content=user_text,
                    timestamp=timestamp,
                    summary=preview(user_text),
                    kind="user",
                )
            )

        summary_text, detail_chunks = extract_copilot_response(request.get("response"))
        if summary_text.strip() or detail_chunks:
            messages.append(
                Message(
                    role="assistant",
                    content=summary_text or "(tool / thinking activity)",
                    timestamp=timestamp,
                    summary=preview(summary_text or "tool / thinking activity"),
                    kind="assistant",
                    detail=json.dumps(detail_chunks, ensure_ascii=False, indent=2) if detail_chunks else None,
                    collapsible=bool(detail_chunks),
                )
            )

    title = (
        payload.get("customTitle")
        or infer_title_from_messages(messages)
        or f"Chat {payload.get('sessionId', item.path.stem)}"
    )
    created_at = ms_to_iso(payload.get("creationDate"))
    modified_at = ms_to_iso(payload.get("lastMessageDate")) or created_at

    return Conversation(
        host=item.host,
        source_type="copilot_chat_session",
        source_path=str(item.path),
        title=str(title),
        workspace_path=item.workspace_path,
        remote_host=item.remote_host,
        workspace_id=item.workspace_id,
        session_id=str(payload.get("sessionId") or item.path.stem),
        created_at=created_at,
        modified_at=modified_at,
        discovered_at=utc_now_iso(),
        messages=messages,
        source_artifacts=[item.to_artifact()],
        extra={
            "responder": payload.get("responderUsername"),
            "requester": payload.get("requesterUsername"),
            "request_count": len(requests or []),
        },
    )


def parse_agent_transcript(item: DiscoveredFile) -> Conversation:
    messages: list[Message] = []
    created_at: str | None = None
    modified_at: str | None = None
    workspace_path = item.workspace_path

    for line in item.path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        role = str(payload.get("role") or "unknown")
        text, detail_chunks = extract_cursor_message(payload.get("message"))
        timestamp = ms_to_iso(payload.get("timestamp"))
        if timestamp:
            if created_at is None:
                created_at = timestamp
            modified_at = timestamp
        if not text.strip() and not detail_chunks:
            continue
        messages.append(
            Message(
                role=role,
                content=text or "(structured content)",
                timestamp=timestamp,
                summary=preview(text or "structured content"),
                kind=role,
                detail=json.dumps(detail_chunks, ensure_ascii=False, indent=2) if detail_chunks else None,
                collapsible=bool(detail_chunks),
            )
        )

    title = infer_title_from_messages(messages) or f"Cursor chat {item.path.parent.name}"
    stat = item.path.stat()
    file_modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
    extra = item.extra or {}
    is_subagent = item.kind == "cursor_subagent"
    source_type = "cursor_subagent" if is_subagent else "cursor_agent_transcript"
    session_id = extra.get("agent_id") if is_subagent else item.path.parent.name

    return Conversation(
        host="Cursor",
        source_type=source_type,
        source_path=str(item.path),
        title=title,
        workspace_path=workspace_path,
        remote_host=item.remote_host,
        workspace_id=item.workspace_id,
        session_id=session_id,
        created_at=created_at or file_modified,
        modified_at=modified_at or file_modified,
        discovered_at=utc_now_iso(),
        messages=messages,
        source_artifacts=[item.to_artifact()],
        extra={"line_count": len(messages), "project_slug": extra.get("project_slug")},
        is_subagent=is_subagent,
        parent_session_id=extra.get("parent_session_id"),
        agent_id=extra.get("agent_id"),
        agent_type=extra.get("agent_type"),
        agent_description=extra.get("agent_description"),
    )


def parse_claude_session(item: DiscoveredFile) -> Conversation:
    messages: list[Message] = []
    created_at: str | None = None
    modified_at: str | None = None
    workspace_path: str | None = item.workspace_path
    title: str | None = None
    extra = item.extra or {}
    is_subagent = item.kind == "claude_subagent"

    for line in item.path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        record_type = str(payload.get("type") or "")
        if record_type in {"custom-title", "ai-title"}:
            candidate = payload.get("title") or payload.get("customTitle")
            if isinstance(candidate, str) and candidate.strip():
                title = candidate.strip()
            continue
        if record_type in SKIP_CLAUDE_TYPES:
            continue
        if record_type not in {"user", "assistant"}:
            continue

        cwd = payload.get("cwd")
        if isinstance(cwd, str) and cwd.strip():
            workspace_path = cwd.strip()

        text, detail_chunks = extract_claude_message(payload.get("message"))
        timestamp = iso_or_ms(payload.get("timestamp"))
        if timestamp:
            if created_at is None:
                created_at = timestamp
            modified_at = timestamp
        if not text.strip() and not detail_chunks:
            continue
        messages.append(
            Message(
                role=record_type,
                content=text or "(structured content)",
                timestamp=timestamp,
                summary=preview(text or "structured content"),
                kind=record_type,
                detail=json.dumps(detail_chunks, ensure_ascii=False, indent=2) if detail_chunks else None,
                collapsible=bool(detail_chunks),
            )
        )

    if not title:
        title = infer_title_from_messages(messages) or f"Claude chat {item.path.stem}"
    stat = item.path.stat()
    file_modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
    source_type = "claude_subagent" if is_subagent else "claude_session"

    return Conversation(
        host="Claude Code",
        source_type=source_type,
        source_path=str(item.path),
        title=title,
        workspace_path=workspace_path,
        remote_host=item.remote_host,
        workspace_id=item.workspace_id,
        session_id=extra.get("session_id") or item.path.stem,
        created_at=created_at or file_modified,
        modified_at=modified_at or file_modified,
        discovered_at=utc_now_iso(),
        messages=messages,
        source_artifacts=[item.to_artifact()],
        extra={"line_count": len(messages), "project_slug": extra.get("project_slug")},
        is_subagent=is_subagent,
        parent_session_id=extra.get("parent_session_id"),
        agent_id=extra.get("agent_id"),
        agent_type=extra.get("agent_type"),
        agent_description=extra.get("agent_description"),
    )


def parse_codex_session(item: DiscoveredFile) -> Conversation:
    extra = item.extra or {}
    messages: list[Message] = []
    created_at: str | None = None
    modified_at: str | None = None
    workspace_path: str | None = item.workspace_path
    session_id = str(extra.get("session_id") or item.path.stem)
    pending_text: list[str] = []
    pending_details: list[dict[str, Any]] = []
    pending_timestamp: str | None = None

    def flush_assistant() -> None:
        nonlocal pending_timestamp
        if not pending_text and not pending_details:
            return
        text = "\n".join(part for part in pending_text if part.strip())
        messages.append(
            Message(
                role="assistant",
                content=text or "(tool / code edits)",
                timestamp=pending_timestamp,
                summary=preview(text or "tool / code edits"),
                kind="assistant",
                detail=json.dumps(pending_details, ensure_ascii=False, indent=2) if pending_details else None,
                collapsible=bool(pending_details),
            )
        )
        pending_text.clear()
        pending_details.clear()
        pending_timestamp = None

    for line in item.path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        timestamp = iso_or_ms(record.get("timestamp"))
        if timestamp:
            if created_at is None:
                created_at = timestamp
            modified_at = timestamp
        record_type = record.get("type")
        payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}

        if record_type == "session_meta":
            cwd = payload.get("cwd")
            if isinstance(cwd, str) and cwd.strip():
                workspace_path = cwd.strip()
            session_id = str(payload.get("session_id") or payload.get("id") or session_id)
            continue

        if record_type == "turn_context":
            cwd = payload.get("cwd")
            if isinstance(cwd, str) and cwd.strip():
                workspace_path = cwd.strip()
            continue

        if record_type != "event_msg":
            continue

        event_type = payload.get("type")
        if event_type == "user_message":
            flush_assistant()
            text = str(payload.get("message") or "").strip()
            if text:
                messages.append(
                    Message(
                        role="user",
                        content=text,
                        timestamp=timestamp,
                        summary=preview(text),
                        kind="user",
                    )
                )
            continue

        if event_type == "agent_message":
            text = str(payload.get("message") or "").strip()
            if text:
                pending_text.append(text)
            pending_timestamp = timestamp or pending_timestamp
            continue

        if event_type == "item_completed":
            item_payload = payload.get("item") if isinstance(payload.get("item"), dict) else {}
            item_kind = item_payload.get("type")
            if item_kind == "FileChange":
                pending_details.append(_codex_filechange_detail(item_payload))
                pending_timestamp = timestamp or pending_timestamp
            elif item_kind == "CommandExecution":
                pending_details.append(_codex_command_detail(item_payload))
                pending_timestamp = timestamp or pending_timestamp
            elif item_kind == "Plan":
                pending_details.append({"type": "Plan", "id": item_payload.get("id"), "status": item_payload.get("status")})
                pending_timestamp = timestamp or pending_timestamp
            continue

        if event_type in {"task_complete", "turn_aborted"}:
            flush_assistant()

    flush_assistant()

    title = infer_title_from_messages(messages) or extra.get("agent_nickname") or f"Codex chat {session_id[:8]}"
    stat = item.path.stat()
    file_modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
    is_subagent = bool(extra.get("is_subagent"))
    parent_session_id = extra.get("parent_session_id")
    agent_nickname = extra.get("agent_nickname")
    agent_path = extra.get("agent_path")

    return Conversation(
        host="Codex",
        source_type="codex_subagent" if is_subagent else "codex_session",
        source_path=str(item.path),
        title=str(title),
        workspace_path=workspace_path,
        remote_host=item.remote_host,
        workspace_id=item.workspace_id,
        session_id=session_id,
        created_at=created_at or file_modified,
        modified_at=modified_at or file_modified,
        discovered_at=utc_now_iso(),
        messages=messages,
        source_artifacts=[item.to_artifact()],
        extra={
            "originator": extra.get("originator"),
            "source": extra.get("source"),
            "cli_version": extra.get("cli_version"),
            "git": extra.get("git"),
        },
        is_subagent=is_subagent,
        parent_session_id=str(parent_session_id) if parent_session_id else None,
        agent_id=session_id if is_subagent else None,
        agent_type=str(agent_nickname or extra.get("agent_role") or "subagent") if is_subagent else None,
        agent_description=str(agent_path) if agent_path else None,
    )


def parse_copilot_cli_session(item: DiscoveredFile) -> Conversation:
    extra = item.extra or {}
    messages: list[Message] = []
    created_at: str | None = extra.get("created_at") if isinstance(extra.get("created_at"), str) else None
    modified_at: str | None = extra.get("updated_at") if isinstance(extra.get("updated_at"), str) else None
    workspace_path = item.workspace_path
    pending_text: list[str] = []
    pending_details: list[dict[str, Any]] = []
    pending_timestamp: str | None = None
    seen_message_ids: set[str] = set()

    def flush_assistant() -> None:
        nonlocal pending_timestamp
        if not pending_text and not pending_details:
            return
        text = "\n".join(part for part in pending_text if part.strip())
        messages.append(
            Message(
                role="assistant",
                content=text or "(tool / code edits)",
                timestamp=pending_timestamp,
                summary=preview(text or "tool / code edits"),
                kind="assistant",
                detail=json.dumps(pending_details, ensure_ascii=False, indent=2) if pending_details else None,
                collapsible=bool(pending_details),
            )
        )
        pending_text.clear()
        pending_details.clear()
        pending_timestamp = None

    for line in item.path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        event_type = record.get("type")
        data = record.get("data") if isinstance(record.get("data"), dict) else {}
        timestamp = iso_or_ms(record.get("timestamp"))
        if timestamp:
            if created_at is None:
                created_at = timestamp
            modified_at = timestamp

        if event_type == "user.message":
            flush_assistant()
            text = _copilot_cli_text(data.get("content"))
            if text.strip():
                messages.append(
                    Message(
                        role="user",
                        content=text,
                        timestamp=timestamp,
                        summary=preview(text),
                        kind="user",
                    )
                )
            continue

        if event_type == "assistant.message":
            message_id = str(data.get("messageId") or "")
            text = _copilot_cli_text(data.get("content"))
            if message_id:
                if message_id in seen_message_ids and not text.strip():
                    continue
                seen_message_ids.add(message_id)
            if text.strip():
                pending_text.append(text)
            pending_timestamp = timestamp or pending_timestamp
            continue

        if event_type == "tool.execution_start":
            pending_details.append(
                {
                    "type": "tool_start",
                    "tool": data.get("toolName"),
                    "arguments": _compact_copilot_tool_args(data.get("toolName"), data.get("arguments")),
                    "toolCallId": data.get("toolCallId"),
                }
            )
            pending_timestamp = timestamp or pending_timestamp
            continue

        if event_type == "tool.execution_complete":
            pending_details.append(
                {
                    "type": "tool_complete",
                    "toolCallId": data.get("toolCallId"),
                    "success": data.get("success"),
                    "result": _truncate_value(data.get("result"), 2500),
                }
            )
            pending_timestamp = timestamp or pending_timestamp
            continue

        if event_type == "assistant.turn_end":
            flush_assistant()

    flush_assistant()

    title = extra.get("title") or infer_title_from_messages(messages) or f"Copilot CLI {item.path.parent.name[:8]}"
    related_plans: list[RelatedPlan] = []
    plan_path = extra.get("plan_path")
    if isinstance(plan_path, str) and plan_path:
        related_plans.append(RelatedPlan(path=plan_path, name="plan.md"))

    stat = item.path.stat()
    file_modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
    session_id = str(extra.get("session_id") or item.path.parent.name)

    return Conversation(
        host="Copilot CLI",
        source_type="copilot_cli_session",
        source_path=str(item.path),
        title=str(title),
        workspace_path=workspace_path,
        remote_host=item.remote_host,
        workspace_id=item.workspace_id,
        session_id=session_id,
        created_at=created_at or file_modified,
        modified_at=modified_at or file_modified,
        discovered_at=utc_now_iso(),
        messages=messages,
        source_artifacts=[item.to_artifact()],
        extra={
            "repository": extra.get("repository"),
            "branch": extra.get("branch"),
            "client_name": extra.get("client_name"),
        },
        related_plans=related_plans,
    )


def _codex_filechange_detail(item: dict[str, Any]) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    changes = item.get("changes") if isinstance(item.get("changes"), dict) else {}
    for path, value in changes.items():
        if not isinstance(value, dict):
            continue
        entry: dict[str, Any] = {"path": path, "change_type": value.get("type")}
        if isinstance(value.get("unified_diff"), str):
            entry["unified_diff"] = value["unified_diff"]
        if value.get("type") == "add" and isinstance(value.get("content"), str):
            entry["content"] = value["content"]
        if value.get("move_path"):
            entry["move_path"] = value["move_path"]
        files.append(entry)
    return {"type": "FileChange", "status": item.get("status"), "files": files}


def _codex_command_detail(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "CommandExecution",
        "command": item.get("command") or item.get("parsed_cmd"),
        "cwd": item.get("cwd"),
        "status": item.get("status"),
        "exit_code": item.get("exit_code"),
        "stdout": _truncate_text(str(item.get("stdout") or ""), 2500),
        "stderr": _truncate_text(str(item.get("stderr") or ""), 1500),
    }


def _copilot_cli_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: list[str] = []
        for entry in value:
            if isinstance(entry, str):
                parts.append(entry)
            elif isinstance(entry, dict) and isinstance(entry.get("text"), str):
                parts.append(entry["text"])
        return "".join(parts)
    if isinstance(value, dict) and isinstance(value.get("text"), str):
        return value["text"]
    return ""


def _compact_copilot_tool_args(tool_name: Any, arguments: Any) -> Any:
    name = str(tool_name or "")
    if name in {"edit", "str_replace"} and isinstance(arguments, dict):
        return {"path": arguments.get("path"), "old_str": arguments.get("old_str"), "new_str": arguments.get("new_str")}
    if name == "create" and isinstance(arguments, dict):
        return {"path": arguments.get("path"), "file_text": arguments.get("file_text")}
    if name == "apply_patch":
        return arguments
    if name == "bash" and isinstance(arguments, dict):
        return {"command": arguments.get("command"), "description": arguments.get("description")}
    return _truncate_value(arguments, 4000)


def _truncate_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _truncate_value(value: Any, limit: int) -> Any:
    if isinstance(value, str):
        return _truncate_text(value, limit)
    if isinstance(value, dict):
        return {key: _truncate_value(item, limit) for key, item in list(value.items())[:24]}
    if isinstance(value, list):
        return [_truncate_value(item, limit) for item in value[:20]]
    return value


def extract_copilot_message_text(message: Any) -> str:
    if isinstance(message, str):
        return message
    if not isinstance(message, dict):
        return str(message or "")
    if isinstance(message.get("text"), str):
        return message["text"]
    parts = message.get("parts")
    if isinstance(parts, list):
        return "".join(part.get("text", "") for part in parts if isinstance(part, dict))
    return json.dumps(message, ensure_ascii=False)


def extract_copilot_response(response: Any) -> tuple[str, list[dict[str, Any]]]:
    if not isinstance(response, list):
        return "", []
    text_parts: list[str] = []
    detail_chunks: list[dict[str, Any]] = []
    for chunk in response:
        if not isinstance(chunk, dict):
            continue
        if isinstance(chunk.get("value"), str):
            text_parts.append(chunk["value"])
            continue
        kind = chunk.get("kind")
        if kind in {
            "thinking",
            "toolInvocationSerialized",
            "prepareToolInvocation",
            "textEditGroup",
            "codeblockUri",
            "inlineReference",
            "progressTaskSerialized",
            "undoStop",
        }:
            detail_chunks.append(chunk)
    return "".join(text_parts), detail_chunks


def extract_cursor_message(message: Any) -> tuple[str, list[dict[str, Any]]]:
    if isinstance(message, str):
        return message, []
    if not isinstance(message, dict):
        return str(message or ""), []
    content = message.get("content")
    if isinstance(content, str):
        return content, []
    if not isinstance(content, list):
        return json.dumps(message, ensure_ascii=False), []
    text_parts: list[str] = []
    detail_chunks: list[dict[str, Any]] = []
    for entry in content:
        if not isinstance(entry, dict):
            continue
        entry_type = entry.get("type")
        if entry_type == "text" and isinstance(entry.get("text"), str):
            text_parts.append(entry["text"])
        elif entry_type == "tool_use":
            detail_chunks.append(entry)
        else:
            detail_chunks.append(entry)
    return "\n".join(text_parts), detail_chunks


def extract_claude_message(message: Any) -> tuple[str, list[dict[str, Any]]]:
    if isinstance(message, str):
        return message, []
    if not isinstance(message, dict):
        return str(message or ""), []
    content = message.get("content")
    if isinstance(content, str):
        return content, []
    if not isinstance(content, list):
        return json.dumps(message, ensure_ascii=False), []
    text_parts: list[str] = []
    detail_chunks: list[dict[str, Any]] = []
    for entry in content:
        if isinstance(entry, str):
            text_parts.append(entry)
            continue
        if not isinstance(entry, dict):
            continue
        entry_type = entry.get("type")
        if entry_type == "text" and isinstance(entry.get("text"), str):
            text_parts.append(entry["text"])
        elif entry_type in {"tool_use", "tool_result", "thinking"}:
            detail_chunks.append(entry)
        else:
            detail_chunks.append(entry)
    return "\n".join(text_parts), detail_chunks


def infer_title_from_messages(messages: list[Message]) -> str | None:
    for message in messages:
        if message.role == "user" and message.content.strip():
            cleaned = message.content.strip()
            cleaned = cleaned.removeprefix("<user_query>").removesuffix("</user_query>").strip()
            first_line = cleaned.splitlines()[0].strip()
            if first_line:
                return first_line[:120]
    return None


def preview(text: str, limit: int = 180) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


def ms_to_iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value or None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number > 10_000_000_000:
        number /= 1000.0
    return datetime.fromtimestamp(number, tz=timezone.utc).isoformat()


def iso_or_ms(value: Any) -> str | None:
    if isinstance(value, str) and value:
        return value
    return ms_to_iso(value)


def decode_file_uri(uri: str) -> str:
    if uri.startswith("file://"):
        return unquote(uri.removeprefix("file://"))
    return uri
