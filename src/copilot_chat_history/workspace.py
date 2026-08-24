from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse


def load_workspace_map(app_support_root: Path) -> dict[str, dict[str, Any]]:
    """Map workspaceStorage hash IDs to folder metadata from workspace.json."""
    mapping: dict[str, dict[str, Any]] = {}
    workspace_root = app_support_root / "User" / "workspaceStorage"
    if not workspace_root.is_dir():
        return mapping

    for entry in workspace_root.iterdir():
        if not entry.is_dir():
            continue
        workspace_json = entry / "workspace.json"
        if not workspace_json.is_file():
            continue
        try:
            payload = json.loads(workspace_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        folder_uri = payload.get("folder") or payload.get("workspace")
        if not isinstance(folder_uri, str):
            continue
        mapping[entry.name] = parse_workspace_uri(folder_uri)
    return mapping


def parse_workspace_uri(uri: str) -> dict[str, Any]:
    parsed = urlparse(uri)
    scheme = parsed.scheme or "file"
    remote_host: str | None = None
    folder_path: str | None = None

    if scheme == "file":
        folder_path = unquote(parsed.path)
    elif scheme == "vscode-remote":
        authority = unquote(parsed.netloc or "")
        if authority.startswith("ssh-remote+"):
            remote_host = authority.split("+", 1)[1]
        elif "+" in authority:
            remote_host = authority.split("+", 1)[1]
        else:
            remote_host = authority or None
        folder_path = unquote(parsed.path) if parsed.path else None
    else:
        folder_path = uri

    return {
        "folder_uri": uri,
        "folder_path": folder_path,
        "remote_host": remote_host,
        "scheme": scheme,
        "is_remote": remote_host is not None,
    }


def decode_cursor_project_slug(slug: str) -> str:
    """Best-effort decode of ~/.cursor/projects/<slug> (lossy: underscores become hyphens)."""
    if slug.isdigit() or slug.startswith("var-folders"):
        return slug
    if slug.startswith("Users-") or slug.startswith("users-"):
        return "/" + "/".join(slug.split("-"))
    if slug.startswith("home-") or slug.startswith("Home-"):
        return "/" + "/".join(slug.split("-"))
    decoded = slug.replace("-", "/")
    if not decoded.startswith("/"):
        decoded = "/" + decoded
    return decoded


def decode_claude_project_slug(slug: str) -> str:
    """Best-effort decode of ~/.claude/projects/<slug> (lossy)."""
    cleaned = slug.lstrip("-")
    if cleaned.startswith("Users-") or cleaned.startswith("users-"):
        return "/" + "/".join(cleaned.split("-"))
    if cleaned.startswith("home-") or cleaned.startswith("Home-"):
        return "/" + "/".join(cleaned.split("-"))
    decoded = cleaned.replace("-", "/")
    if not decoded.startswith("/"):
        decoded = "/" + decoded
    return decoded


def workspace_from_storage_path(path: Path, workspace_map: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    parts = path.parts
    if "workspaceStorage" not in parts:
        return None
    index = parts.index("workspaceStorage")
    if index + 1 >= len(parts):
        return None
    workspace_id = parts[index + 1]
    return workspace_map.get(workspace_id)


def infer_ssh_host(text: str | None) -> str | None:
    if not text:
        return None
    match = re.search(r"ssh-remote\+([^/]+)", text)
    if match:
        return match.group(1)
    match = re.search(r"ssh://([^/@:]+)", text)
    if match:
        return match.group(1)
    return None
