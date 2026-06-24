from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .models import SourceArtifact
from .workspace import decode_cursor_project_slug, load_workspace_map, workspace_from_storage_path


DEFAULT_SOURCE_ROOTS = [
    Path.home() / "Library" / "Application Support" / "Code",
    Path.home() / "Library" / "Application Support" / "Cursor",
    Path.home() / ".cursor",
]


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
    if "/.cursor/" in text or "/cursor/" in text:
        return "Cursor"
    return "VS Code / Copilot"


def discover_files(source_roots: Iterable[Path] | None = None) -> list[DiscoveredFile]:
    roots = list(source_roots or DEFAULT_SOURCE_ROOTS)
    discovered: list[DiscoveredFile] = []
    seen_paths: set[str] = set()

    workspace_maps = {
        root: load_workspace_map(root)
        for root in roots
        if (root / "User" / "workspaceStorage").is_dir()
    }

    for root in roots:
        if not root.exists():
            continue

        if (root / "User" / "workspaceStorage").is_dir():
            workspace_map = workspace_maps.get(root, {})
            for session_path in sorted((root / "User" / "workspaceStorage").rglob("chatSessions/*.json")):
                _append_unique(discovered, seen_paths, _discover_chat_session(session_path, root, workspace_map))

        projects_root = root / "projects" if root.name == ".cursor" else None
        if projects_root and projects_root.is_dir():
            for transcript_path in sorted(projects_root.rglob("agent-transcripts/*/*.jsonl")):
                _append_unique(discovered, seen_paths, _discover_agent_transcript(transcript_path))

    return discovered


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


def _discover_agent_transcript(path: Path) -> DiscoveredFile:
    parts = path.parts
    project_slug = None
    if "projects" in parts:
        index = parts.index("projects")
        if index + 1 < len(parts):
            project_slug = parts[index + 1]
    workspace_path = decode_cursor_project_slug(project_slug) if project_slug else None
    return DiscoveredFile(
        path=path,
        host="Cursor",
        kind="agent_transcript",
        workspace_path=workspace_path,
        workspace_id=project_slug,
        summary=f"agent_transcript:{path.parent.name}",
        extra={"project_slug": project_slug},
    )


def _workspace_id_from_path(path: Path) -> str | None:
    parts = path.parts
    if "workspaceStorage" not in parts:
        return None
    index = parts.index("workspaceStorage")
    if index + 1 < len(parts):
        return parts[index + 1]
    return None
