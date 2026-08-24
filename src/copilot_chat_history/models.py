from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any


@dataclass(slots=True)
class SourceArtifact:
    host: str
    path: str
    kind: str
    workspace_path: str | None = None
    host_label: str | None = None
    raw_summary: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Message:
    role: str
    content: str
    timestamp: str | None = None
    attachments: list[str] = field(default_factory=list)
    summary: str | None = None
    kind: str | None = None
    detail: str | None = None
    collapsible: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RelatedPlan:
    path: str
    name: str | None = None
    overview: str | None = None


@dataclass(slots=True)
class Conversation:
    host: str
    source_path: str
    title: str
    workspace_path: str | None
    discovered_at: str
    source_type: str = "unknown"
    remote_host: str | None = None
    workspace_id: str | None = None
    session_id: str | None = None
    created_at: str | None = None
    modified_at: str | None = None
    messages: list[Message] = field(default_factory=list)
    source_artifacts: list[SourceArtifact] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)
    is_subagent: bool = False
    parent_session_id: str | None = None
    agent_id: str | None = None
    agent_type: str | None = None
    agent_description: str | None = None
    children: list[Conversation] = field(default_factory=list)
    related_plans: list[RelatedPlan] = field(default_factory=list)

    @property
    def message_count(self) -> int:
        return len(self.messages)

    @property
    def date_bucket(self) -> str:
        anchor = self.modified_at or self.created_at or self.discovered_at
        if not anchor:
            return "Unknown date"
        try:
            dt = datetime.fromisoformat(anchor.replace("Z", "+00:00"))
        except ValueError:
            return "Unknown date"
        today = datetime.now(timezone.utc).date()
        day = dt.date()
        delta = (today - day).days
        if delta == 0:
            return "Today"
        if delta == 1:
            return "Yesterday"
        if delta < 7:
            return "This week"
        if delta < 31:
            return "This month"
        return day.strftime("%Y-%m")

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["message_count"] = self.message_count
        payload["date_bucket"] = self.date_bucket
        payload["children"] = [child.to_dict() for child in self.children]
        payload["related_plans"] = [asdict(plan) for plan in self.related_plans]
        return payload


@dataclass(slots=True)
class ExtractionSummary:
    generated_at: str
    conversations: list[Conversation] = field(default_factory=list)
    discovered_files: list[SourceArtifact] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    schema_probe: list[dict[str, Any]] = field(default_factory=list)
    total_conversation_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "conversation_count": len(self.conversations),
            "total_conversation_count": self.total_conversation_count or len(self.conversations),
            "discovered_file_count": len(self.discovered_files),
            "warnings": self.warnings,
            "schema_probe": self.schema_probe,
            "conversations": [conversation.to_dict() for conversation in self.conversations],
            "discovered_files": [asdict(item) for item in self.discovered_files],
        }


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
