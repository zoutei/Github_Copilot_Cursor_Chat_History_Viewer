from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .discovery import DiscoveredFile
from .models import Conversation, Message, SourceArtifact, utc_now_iso


def parse_discovered_file(item: DiscoveredFile) -> list[Conversation]:
    if item.kind == "chat_session":
        return [parse_chat_session(item)]
    if item.kind == "agent_transcript":
        return [parse_agent_transcript(item)]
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

    return Conversation(
        host="Cursor",
        source_type="cursor_agent_transcript",
        source_path=str(item.path),
        title=title,
        workspace_path=item.workspace_path,
        remote_host=item.remote_host,
        workspace_id=item.workspace_id,
        session_id=item.path.parent.name,
        created_at=created_at or file_modified,
        modified_at=modified_at or file_modified,
        discovered_at=utc_now_iso(),
        messages=messages,
        source_artifacts=[item.to_artifact()],
        extra={"line_count": len(messages)},
    )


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


def decode_file_uri(uri: str) -> str:
    if uri.startswith("file://"):
        return unquote(uri.removeprefix("file://"))
    return uri
