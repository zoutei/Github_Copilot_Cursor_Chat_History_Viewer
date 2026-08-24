from __future__ import annotations

import json
from pathlib import Path

from copilot_chat_history.discovery import DiscoveredFile
from copilot_chat_history.linking import link_conversations
from copilot_chat_history.parsers import parse_codex_session, parse_copilot_cli_session


def test_codex_parser_extracts_diff(tmp_path: Path) -> None:
    path = tmp_path / "rollout-2026-08-24T12-00-00-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee.jsonl"
    records = [
        {
            "timestamp": "2026-08-24T16:00:00.000Z",
            "type": "session_meta",
            "payload": {"session_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", "cwd": "/home/kshukawa/syndiff_pipeline", "source": "cli"},
        },
        {
            "timestamp": "2026-08-24T16:00:01.000Z",
            "type": "event_msg",
            "payload": {"type": "user_message", "message": "Fix the loader"},
        },
        {
            "timestamp": "2026-08-24T16:00:02.000Z",
            "type": "event_msg",
            "payload": {"type": "agent_message", "message": "I'll update the file."},
        },
        {
            "timestamp": "2026-08-24T16:00:03.000Z",
            "type": "event_msg",
            "payload": {
                "type": "item_completed",
                "item": {
                    "type": "FileChange",
                    "status": "completed",
                    "changes": {
                        "/tmp/example.py": {"type": "update", "unified_diff": "@@\n-a\n+b\n", "move_path": None}
                    },
                },
            },
        },
        {"timestamp": "2026-08-24T16:00:04.000Z", "type": "event_msg", "payload": {"type": "task_complete"}},
    ]
    path.write_text("\n".join(json.dumps(record) for record in records), encoding="utf-8")
    conversation = parse_codex_session(
        DiscoveredFile(path=path, host="Codex", kind="codex_session", workspace_path=None, extra={"session_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"})
    )
    assert conversation.host == "Codex"
    assert conversation.workspace_path == "/home/kshukawa/syndiff_pipeline"
    assert [message.role for message in conversation.messages] == ["user", "assistant"]
    assert "I'll update the file." in conversation.messages[1].content
    assert conversation.messages[1].collapsible
    assert "unified_diff" in (conversation.messages[1].detail or "")


def test_codex_subagent_links_to_parent(tmp_path: Path) -> None:
    parent_path = tmp_path / "parent.jsonl"
    child_path = tmp_path / "child.jsonl"
    parent_id = "11111111-1111-1111-1111-111111111111"
    child_id = "22222222-2222-2222-2222-222222222222"
    parent_path.write_text(
        json.dumps({"timestamp": "2026-08-24T16:00:00.000Z", "type": "event_msg", "payload": {"type": "user_message", "message": "parent"}}) + "\n",
        encoding="utf-8",
    )
    child_path.write_text(
        json.dumps({"timestamp": "2026-08-24T16:00:01.000Z", "type": "event_msg", "payload": {"type": "user_message", "message": "child"}}) + "\n",
        encoding="utf-8",
    )
    parent = parse_codex_session(DiscoveredFile(path=parent_path, host="Codex", kind="codex_session", extra={"session_id": parent_id}))
    child = parse_codex_session(
        DiscoveredFile(
            path=child_path,
            host="Codex",
            kind="codex_session",
            extra={"session_id": child_id, "is_subagent": True, "parent_session_id": parent_id, "agent_nickname": "Gauss"},
        )
    )
    linked = link_conversations([parent, child])
    assert len(linked) == 1
    assert linked[0].children[0].agent_type == "Gauss"


def test_copilot_cli_parser_keeps_edits(tmp_path: Path) -> None:
    session_dir = tmp_path / "session"
    session_dir.mkdir()
    (session_dir / "workspace.yaml").write_text("id: abc\ncwd: /tmp/repo\nname: Test session\n", encoding="utf-8")
    events = session_dir / "events.jsonl"
    records = [
        {"type": "user.message", "timestamp": "2026-08-24T16:00:00.000Z", "data": {"content": "edit the file"}},
        {"type": "assistant.message", "timestamp": "2026-08-24T16:00:01.000Z", "data": {"messageId": "m1", "content": "Updating now."}},
        {
            "type": "tool.execution_start",
            "timestamp": "2026-08-24T16:00:02.000Z",
            "data": {"toolName": "edit", "toolCallId": "t1", "arguments": {"path": "a.py", "old_str": "x", "new_str": "y"}},
        },
        {"type": "assistant.turn_end", "timestamp": "2026-08-24T16:00:03.000Z", "data": {"turnId": "u1"}},
    ]
    events.write_text("\n".join(json.dumps(record) for record in records), encoding="utf-8")
    conversation = parse_copilot_cli_session(
        DiscoveredFile(
            path=events,
            host="Copilot CLI",
            kind="copilot_cli_session",
            workspace_path="/tmp/repo",
            extra={"session_id": "abc", "title": "Test session"},
        )
    )
    assert conversation.title == "Test session"
    assert conversation.messages[0].role == "user"
    assert conversation.messages[1].collapsible
    assert "old_str" in (conversation.messages[1].detail or "")
