from __future__ import annotations

import json
import re
from pathlib import Path

from .models import Conversation, RelatedPlan


def link_conversations(conversations: list[Conversation]) -> list[Conversation]:
    by_session: dict[str, Conversation] = {}
    for conversation in conversations:
        if conversation.session_id:
            by_session[conversation.session_id] = conversation

    parents: list[Conversation] = []

    for conversation in conversations:
        if conversation.is_subagent and conversation.parent_session_id:
            parent = by_session.get(conversation.parent_session_id)
            if parent is not None and parent is not conversation:
                parent.children.append(conversation)
                continue
        parents.append(conversation)

    _enrich_cursor_subagents(parents)
    _attach_related_plans(parents)

    parents.sort(key=_sort_key, reverse=True)
    for parent in parents:
        parent.children.sort(key=_sort_key, reverse=True)
    return parents


def _sort_key(conversation: Conversation) -> str:
    return conversation.modified_at or conversation.created_at or conversation.discovered_at


def _enrich_cursor_subagents(parents: list[Conversation]) -> None:
    for parent in parents:
        if parent.host != "Cursor":
            continue
        tasks = _extract_cursor_tasks(parent)
        for child in parent.children:
            if child.agent_type and child.agent_description:
                continue
            prompt = _first_user_text(child)
            matched = _match_task(tasks, prompt)
            if matched:
                child.agent_type = matched.get("subagent_type")
                child.agent_description = matched.get("description")


def _extract_cursor_tasks(parent: Conversation) -> list[dict[str, str]]:
    tasks: list[dict[str, str]] = []
    for message in parent.messages:
        if not message.detail:
            continue
        try:
            chunks = json.loads(message.detail)
        except json.JSONDecodeError:
            continue
        if not isinstance(chunks, list):
            continue
        for chunk in chunks:
            if not isinstance(chunk, dict):
                continue
            if chunk.get("type") != "tool_use" or chunk.get("name") != "Task":
                continue
            tool_input = chunk.get("input") if isinstance(chunk.get("input"), dict) else {}
            tasks.append(
                {
                    "description": str(tool_input.get("description") or ""),
                    "subagent_type": str(tool_input.get("subagent_type") or ""),
                    "prompt": str(tool_input.get("prompt") or ""),
                }
            )
    return tasks


def _match_task(tasks: list[dict[str, str]], prompt: str) -> dict[str, str] | None:
    normalized_prompt = _normalize_match_text(prompt)
    if not normalized_prompt:
        return None
    for task in tasks:
        task_prompt = _normalize_match_text(task.get("prompt", ""))
        if task_prompt and (task_prompt in normalized_prompt or normalized_prompt in task_prompt):
            return task
    return tasks[0] if len(tasks) == 1 else None


def _first_user_text(conversation: Conversation) -> str:
    for message in conversation.messages:
        if message.role == "user" and message.content.strip():
            return message.content
    return ""


def _normalize_match_text(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:2000]


def _attach_related_plans(parents: list[Conversation]) -> None:
    for parent in parents:
        if parent.host != "Cursor":
            continue
        plans = _extract_plan_refs(parent)
        parent.related_plans = plans


def _extract_plan_refs(parent: Conversation) -> list[RelatedPlan]:
    plans: list[RelatedPlan] = []
    seen: set[str] = set()
    for message in parent.messages:
        for path in _plan_paths_in_text(message.content):
            if path in seen:
                continue
            seen.add(path)
            plans.append(RelatedPlan(path=path))
        if not message.detail:
            continue
        try:
            chunks = json.loads(message.detail)
        except json.JSONDecodeError:
            continue
        if not isinstance(chunks, list):
            continue
        for chunk in chunks:
            if not isinstance(chunk, dict):
                continue
            if chunk.get("type") == "tool_use" and chunk.get("name") == "CreatePlan":
                tool_input = chunk.get("input") if isinstance(chunk.get("input"), dict) else {}
                name = str(tool_input.get("name") or "")
                overview = str(tool_input.get("overview") or "")
                for path in _plan_paths_in_text(json.dumps(tool_input, ensure_ascii=False)):
                    if path in seen:
                        continue
                    seen.add(path)
                    plans.append(RelatedPlan(path=path, name=name or None, overview=overview or None))
            for value in chunk.values():
                if isinstance(value, str):
                    for path in _plan_paths_in_text(value):
                        if path in seen:
                            continue
                        seen.add(path)
                        plans.append(RelatedPlan(path=path))
    return plans


def _plan_paths_in_text(text: str) -> list[str]:
    return re.findall(r"[^\s\"']+\.plan\.md", text)
