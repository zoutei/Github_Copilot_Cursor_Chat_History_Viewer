from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .models import SourceArtifact
from .workspace import decode_claude_project_slug, decode_cursor_project_slug, load_workspace_map, workspace_from_storage_path


DEFAULT_SOURCE_ROOTS = [
    Path.home() / "Library" / "Application Support" / "Code",
    Path.home() / "Library" / "Application Support" / "Cursor",
    Path.home() / ".cursor",
    Path.home() / ".claude",
    Path.home() / ".codex",
    Path.home() / ".copilot",
]


@dataclass(slots=True)
class SourceRoot:
    path: Path
    remote_host: str | None = None


@dataclass(slots=True)
class DiscoveredFile:
    path: Path
    host: str
    kind: str
    workspace_path: str | None = None
    remote_host: str | None = None
    workspace_id: str | None = None
    host_label: str | None = None
    summary: str | None = None
    extra: dict[str, Any] | None = None

    def to_artifact(self) -> SourceArtifact:
        return SourceArtifact(
            host=self.host,
            path=str(self.path),
            kind=self.kind,
            workspace_path=self.workspace_path,
            host_label=self.host_label,
            raw_summary=self.summary,
            extra={
                **(self.extra or {}),
                "remote_host": self.remote_host,
                "workspace_id": self.workspace_id,
            },
        )


def infer_host(path: Path) -> str:
    text = path.as_posix().lower()
    if "/.codex/" in text or "/codex-sessions/" in text:
        return "Codex"
    if "/.copilot/" in text or "/copilot-session-state/" in text:
        return "Copilot CLI"
    if "/.claude/" in text:
        return "Claude Code"
    if "/.cursor/" in text or "/cursor/" in text:
        return "Cursor"
    return "VS Code / Copilot"


def discover_files(source_roots: Iterable[Path | SourceRoot] | None = None) -> list[DiscoveredFile]:
    roots = _normalize_roots(source_roots)
    discovered: list[DiscoveredFile] = []
    seen_paths: set[str] = set()

    workspace_maps = {
        root.path: load_workspace_map(root.path)
        for root in roots
        if (root.path / "User" / "workspaceStorage").is_dir()
    }

    for root in roots:
        if not root.path.exists():
            continue

        if (root.path / "User" / "workspaceStorage").is_dir():
            workspace_map = workspace_maps.get(root.path, {})
            for session_path in sorted((root.path / "User" / "workspaceStorage").rglob("chatSessions/*.json")):
                _append_unique(
                    discovered,
                    seen_paths,
                    _discover_chat_session(session_path, root.path, workspace_map),
                )

        for projects_root in _cursor_projects_roots(root.path):
            for transcript_path in sorted(projects_root.rglob("agent-transcripts/**/*.jsonl")):
                _append_unique(
                    discovered,
                    seen_paths,
                    _discover_agent_transcript(transcript_path, remote_host=root.remote_host),
                )

        for projects_root in _claude_projects_roots(root.path):
            for session_path in sorted(projects_root.rglob("*.jsonl")):
                if "subagents" in session_path.parts:
                    _append_unique(
                        discovered,
                        seen_paths,
                        _discover_claude_subagent(session_path, remote_host=root.remote_host),
                    )
                elif session_path.parent != projects_root:
                    _append_unique(
                        discovered,
                        seen_paths,
                        _discover_claude_session(session_path, remote_host=root.remote_host),
                    )

        for plan_path in sorted(_cursor_plan_roots(root.path)):
            _append_unique(discovered, seen_paths, _discover_plan_file(plan_path, remote_host=root.remote_host))

        for session_path in _codex_session_paths(root.path):
            _append_unique(
                discovered,
                seen_paths,
                _discover_codex_session(session_path, remote_host=root.remote_host),
            )

        for session_path in _copilot_cli_event_paths(root.path):
            _append_unique(
                discovered,
                seen_paths,
                _discover_copilot_cli_session(session_path, remote_host=root.remote_host),
            )

    return discovered


def _normalize_roots(source_roots: Iterable[Path | SourceRoot] | None) -> list[SourceRoot]:
    if source_roots is None:
        return [SourceRoot(path=path) for path in DEFAULT_SOURCE_ROOTS]
    normalized: list[SourceRoot] = []
    for item in source_roots:
        if isinstance(item, SourceRoot):
            normalized.append(item)
        else:
            normalized.append(SourceRoot(path=item))
    return normalized


def _cursor_projects_roots(root: Path) -> list[Path]:
    if root.name == ".cursor" and (root / "projects").is_dir():
        return [root / "projects"]
    if root.name == "cursor-projects":
        return [root]
    if (root / "projects").is_dir() and any((root / "projects").glob("*/agent-transcripts")):
        return [root / "projects"]
    if any(root.glob("*/agent-transcripts")):
        return [root]
    return []


def _claude_projects_roots(root: Path) -> list[Path]:
    if root.name == ".claude" and (root / "projects").is_dir():
        return [root / "projects"]
    if root.name == "claude-projects":
        return [root]
    if (root / "projects").is_dir():
        return [root / "projects"]
    if root.name == "projects":
        return [root]
    return []


def _cursor_plan_roots(root: Path) -> list[Path]:
    if root.name == ".cursor" and (root / "plans").is_dir():
        return list((root / "plans").glob("*.plan.md"))
    if root.name == "cursor-plans":
        return list(root.glob("*.plan.md"))
    return []


def _codex_session_paths(root: Path) -> list[Path]:
    if root.name == ".codex" and (root / "sessions").is_dir():
        return sorted((root / "sessions").rglob("rollout-*.jsonl"))
    if root.name in {"codex-sessions", "sessions"}:
        return sorted(root.rglob("rollout-*.jsonl"))
    return []


def _copilot_cli_event_paths(root: Path) -> list[Path]:
    if root.name == ".copilot" and (root / "session-state").is_dir():
        base = root / "session-state"
    elif root.name in {"copilot-session-state", "session-state"}:
        base = root
    else:
        return []
    return sorted(path for path in base.glob("*/events.jsonl") if path.is_file())


def _append_unique(discovered: list[DiscoveredFile], seen_paths: set[str], item: DiscoveredFile | None) -> None:
    if item is None:
        return
    key = str(item.path.resolve())
    if key in seen_paths:
        return
    seen_paths.add(key)
    discovered.append(item)


def _discover_chat_session(path: Path, root: Path, workspace_map: dict[str, dict[str, Any]]) -> DiscoveredFile:
    workspace = workspace_from_storage_path(path, workspace_map) or {}
    return DiscoveredFile(
        path=path,
        host=infer_host(path),
        kind="chat_session",
        workspace_path=workspace.get("folder_path"),
        remote_host=workspace.get("remote_host"),
        workspace_id=_workspace_id_from_path(path),
        summary=f"chat_session:{path.stem}",
        extra={"folder_uri": workspace.get("folder_uri"), "scheme": workspace.get("scheme")},
    )


def _discover_agent_transcript(path: Path, remote_host: str | None = None) -> DiscoveredFile | None:
    if "/subagents/" in path.as_posix():
        return _discover_cursor_subagent(path, remote_host=remote_host)
    parts = path.parts
    if path.stem != path.parent.name:
        return None
    project_slug = _project_slug_from_path(path)
    workspace_path = decode_cursor_project_slug(project_slug) if project_slug else None
    return DiscoveredFile(
        path=path,
        host="Cursor",
        kind="agent_transcript",
        workspace_path=workspace_path,
        remote_host=remote_host,
        workspace_id=project_slug,
        summary=f"agent_transcript:{path.parent.name}",
        extra={"project_slug": project_slug, "session_id": path.parent.name},
    )


def _discover_cursor_subagent(path: Path, remote_host: str | None = None) -> DiscoveredFile:
    parts = path.parts
    parent_session_id = None
    if "agent-transcripts" in parts:
        index = parts.index("agent-transcripts")
        if index + 1 < len(parts):
            parent_session_id = parts[index + 1]
    project_slug = _project_slug_from_path(path)
    return DiscoveredFile(
        path=path,
        host="Cursor",
        kind="cursor_subagent",
        workspace_path=decode_cursor_project_slug(project_slug) if project_slug else None,
        remote_host=remote_host,
        workspace_id=project_slug,
        summary=f"cursor_subagent:{path.stem}",
        extra={
            "project_slug": project_slug,
            "parent_session_id": parent_session_id,
            "agent_id": path.stem,
        },
    )


def _discover_claude_session(path: Path, remote_host: str | None = None) -> DiscoveredFile:
    project_slug = path.parent.name if path.parent.name != "projects" else None
    return DiscoveredFile(
        path=path,
        host="Claude Code",
        kind="claude_session",
        workspace_path=decode_claude_project_slug(project_slug) if project_slug else None,
        remote_host=remote_host,
        workspace_id=project_slug,
        summary=f"claude_session:{path.stem}",
        extra={"project_slug": project_slug, "session_id": path.stem},
    )


def _discover_claude_subagent(path: Path, remote_host: str | None = None) -> DiscoveredFile:
    parts = path.parts
    parent_session_id = path.parent.parent.name if path.parent.name == "subagents" else None
    project_slug = _claude_project_slug_from_path(path)
    meta = _load_claude_subagent_meta(path)
    agent_id = path.stem.removeprefix("agent-") if path.name.startswith("agent-") else path.stem
    return DiscoveredFile(
        path=path,
        host="Claude Code",
        kind="claude_subagent",
        workspace_path=decode_claude_project_slug(project_slug) if project_slug else None,
        remote_host=remote_host,
        workspace_id=project_slug,
        summary=f"claude_subagent:{path.stem}",
        extra={
            "project_slug": project_slug,
            "parent_session_id": parent_session_id,
            "agent_id": agent_id,
            "agent_type": meta.get("agentType"),
            "agent_description": meta.get("description"),
            "tool_use_id": meta.get("toolUseId"),
        },
    )


def _discover_plan_file(path: Path, remote_host: str | None = None) -> DiscoveredFile:
    name, overview = _read_plan_frontmatter(path)
    return DiscoveredFile(
        path=path,
        host="Cursor",
        kind="cursor_plan",
        remote_host=remote_host,
        summary=f"plan:{path.stem}",
        extra={"plan_name": name, "plan_overview": overview},
    )


def _discover_codex_session(path: Path, remote_host: str | None = None) -> DiscoveredFile:
    meta = _read_codex_session_meta(path)
    session_id = str(meta.get("session_id") or meta.get("id") or _codex_id_from_filename(path) or path.stem)
    cwd = meta.get("cwd") if isinstance(meta.get("cwd"), str) else None
    source = meta.get("source")
    parent_session_id = None
    agent_nickname = None
    agent_path = None
    agent_role = None
    is_subagent = False
    if isinstance(source, dict) and "subagent" in source:
        is_subagent = True
        subagent = source.get("subagent")
        spawn = subagent.get("thread_spawn") if isinstance(subagent, dict) else None
        if isinstance(spawn, dict):
            parent_session_id = spawn.get("parent_thread_id")
            agent_nickname = spawn.get("agent_nickname")
            agent_path = spawn.get("agent_path")
            agent_role = spawn.get("agent_role")
        elif isinstance(subagent, dict):
            agent_nickname = str(subagent.get("other") or "subagent")
    return DiscoveredFile(
        path=path,
        host="Codex",
        kind="codex_session",
        workspace_path=cwd,
        remote_host=remote_host,
        workspace_id=session_id,
        summary=f"codex_session:{session_id}",
        extra={
            "session_id": session_id,
            "originator": meta.get("originator"),
            "source": source if isinstance(source, str) else "subagent" if is_subagent else None,
            "is_subagent": is_subagent,
            "parent_session_id": parent_session_id,
            "agent_nickname": agent_nickname,
            "agent_path": agent_path,
            "agent_role": agent_role,
            "git": meta.get("git") if isinstance(meta.get("git"), dict) else None,
            "cli_version": meta.get("cli_version"),
        },
    )


def _discover_copilot_cli_session(path: Path, remote_host: str | None = None) -> DiscoveredFile:
    workspace = _read_simple_yaml(path.parent / "workspace.yaml")
    session_id = str(workspace.get("id") or path.parent.name)
    cwd = workspace.get("cwd") or workspace.get("git_root")
    return DiscoveredFile(
        path=path,
        host="Copilot CLI",
        kind="copilot_cli_session",
        workspace_path=cwd if isinstance(cwd, str) else None,
        remote_host=remote_host,
        workspace_id=session_id,
        summary=f"copilot_cli_session:{session_id}",
        extra={
            "session_id": session_id,
            "title": workspace.get("name"),
            "repository": workspace.get("repository"),
            "branch": workspace.get("branch"),
            "client_name": workspace.get("client_name"),
            "created_at": workspace.get("created_at"),
            "updated_at": workspace.get("updated_at"),
            "plan_path": str(path.parent / "plan.md") if (path.parent / "plan.md").is_file() else None,
        },
    )


def _project_slug_from_path(path: Path) -> str | None:
    parts = path.parts
    if "projects" in parts:
        index = parts.index("projects")
        if index + 1 < len(parts):
            return parts[index + 1]
    if "agent-transcripts" in parts:
        index = parts.index("agent-transcripts")
        if index >= 1:
            return parts[index - 1]
    return None


def _claude_project_slug_from_path(path: Path) -> str | None:
    parts = path.parts
    if "projects" in parts:
        index = parts.index("projects")
        if index + 1 < len(parts):
            return parts[index + 1]
    if "subagents" in parts and len(parts) >= 3:
        return parts[-3]
    if path.suffix == ".jsonl":
        return path.parent.name
    return None


def _load_claude_subagent_meta(path: Path) -> dict[str, Any]:
    meta_path = path.with_suffix(".meta.json")
    if not meta_path.is_file():
        meta_path = path.parent / f"{path.stem}.meta.json"
    if not meta_path.is_file():
        return {}
    try:
        payload = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _read_plan_frontmatter(path: Path) -> tuple[str | None, str | None]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None, None
    if not text.startswith("---"):
        return None, None
    end = text.find("\n---", 3)
    if end == -1:
        return None, None
    block = text[3:end]
    name = None
    overview = None
    for line in block.splitlines():
        if line.startswith("name:"):
            name = line.split(":", 1)[1].strip().strip('"')
        elif line.startswith("overview:"):
            overview = line.split(":", 1)[1].strip().strip('"')
    return name, overview


def _read_codex_session_meta(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8", errors="ignore") as handle:
            for index, line in enumerate(handle):
                if index >= 8:
                    break
                if not line.strip():
                    continue
                payload = json.loads(line)
                if payload.get("type") == "session_meta" and isinstance(payload.get("payload"), dict):
                    return payload["payload"]
    except (OSError, json.JSONDecodeError):
        return {}
    return {}


def _codex_id_from_filename(path: Path) -> str | None:
    parts = path.stem.split("-")
    if len(parts) >= 5:
        return "-".join(parts[-5:])
    return None


def _read_simple_yaml(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    result: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or line.startswith(" "):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        result[key.strip()] = value.strip().strip("'\"")
    return result


def _workspace_id_from_path(path: Path) -> str | None:
    parts = path.parts
    if "workspaceStorage" not in parts:
        return None
    index = parts.index("workspaceStorage")
    if index + 1 < len(parts):
        return parts[index + 1]
    return None
