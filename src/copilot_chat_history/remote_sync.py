from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class RemoteSyncResult:
    remote_host: str
    remote_path: str
    local_path: Path


def parse_remote_spec(spec: str) -> tuple[str, str]:
    if ":" not in spec:
        raise ValueError(f"Invalid --remote spec {spec!r}; expected HOST:PATH")
    host, remote_path = spec.split(":", 1)
    host = host.strip()
    remote_path = remote_path.strip()
    if not host or not remote_path:
        raise ValueError(f"Invalid --remote spec {spec!r}; expected HOST:PATH")
    return host, remote_path


def default_remote_specs(host: str = "science") -> list[str]:
    return [
        f"{host}:~/.cursor/projects",
        f"{host}:~/.cursor/plans",
        f"{host}:~/.claude/projects",
        f"{host}:~/.codex/sessions",
        f"{host}:~/.copilot/session-state",
    ]


def sync_remote_paths(
    specs: list[str],
    cache_dir: Path,
    refresh: bool = False,
) -> list[RemoteSyncResult]:
    results: list[RemoteSyncResult] = []
    cache_dir.mkdir(parents=True, exist_ok=True)

    for spec in specs:
        host, remote_path = parse_remote_spec(spec)
        label = _cache_label(remote_path)
        destination = cache_dir / host / label
        if refresh and destination.exists():
            shutil.rmtree(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)

        if shutil.which("rsync"):
            command = [
                "rsync",
                "-az",
                "--update",
                *_rsync_excludes(label),
                f"{host}:{remote_path.rstrip('/')}/",
                f"{destination}/",
            ]
            subprocess.run(command, check=True)
        else:
            subprocess.run(
                ["scp", "-r", f"{host}:{remote_path}", str(destination)],
                check=True,
            )
        results.append(RemoteSyncResult(remote_host=host, remote_path=remote_path, local_path=destination))
    return results


def _cache_label(remote_path: str) -> str:
    cleaned = remote_path.rstrip("/")
    if cleaned.endswith("/.cursor/projects"):
        return "cursor-projects"
    if cleaned.endswith("/.claude/projects"):
        return "claude-projects"
    if cleaned.endswith("/.cursor/plans"):
        return "cursor-plans"
    if cleaned.endswith("/.codex/sessions"):
        return "codex-sessions"
    if cleaned.endswith("/.copilot/session-state"):
        return "copilot-session-state"
    if cleaned.endswith("/.codex"):
        return "codex"
    if cleaned.endswith("/.copilot"):
        return "copilot"
    name = cleaned.split("/")[-1] or "root"
    return name.replace(".", "-")


def _rsync_excludes(label: str) -> list[str]:
    excludes: list[str] = []
    if label in {"copilot-session-state", "copilot"}:
        excludes.extend(["rewind-file-snapshots/backups/", "logs/"])
    if label in {"codex", "copilot", "copilot-session-state"}:
        excludes.extend(["auth.json", "*.sqlite-wal", "*.sqlite-shm", "logs_*.sqlite", "thread_history_1.sqlite"])
    flags: list[str] = []
    for pattern in excludes:
        flags.extend(["--exclude", pattern])
    return flags
