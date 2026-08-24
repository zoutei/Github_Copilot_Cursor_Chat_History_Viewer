from __future__ import annotations

from pathlib import Path

from .discovery import SourceRoot, discover_files
from .linking import link_conversations
from .models import Conversation, ExtractionSummary, utc_now_iso
from .parsers import parse_discovered_file
from .schema_probe import probe_schemas


def extract_summary(source_roots: list[Path | SourceRoot] | None = None, run_schema_probe: bool = True) -> ExtractionSummary:
    discovered = discover_files(source_roots)
    conversations: list[Conversation] = []
    warnings: list[str] = []

    for item in discovered:
        if item.kind == "cursor_plan":
            continue
        try:
            parsed = parse_discovered_file(item)
            if parsed:
                conversations.extend(parsed)
            else:
                warnings.append(f"{item.path}: unsupported artifact kind '{item.kind}'")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{item.path}: {exc.__class__.__name__}: {exc}")

    total_count = len(conversations)
    parents = link_conversations(conversations)

    empty_files = sum(1 for conversation in conversations if conversation.message_count == 0)
    if empty_files:
        warnings.append(f"{empty_files} discovered files had no extractable messages.")

    if not parents:
        warnings.append("No conversations were discovered. Check that VS Code / Cursor / Claude / Codex / Copilot CLI chat data exists.")

    schema_probe = []
    if run_schema_probe:
        probe_roots = None
        if source_roots:
            probe_roots = [root.path if isinstance(root, SourceRoot) else root for root in source_roots]
        schema_probe = [result.to_dict() for result in probe_schemas(probe_roots)]

    return ExtractionSummary(
        generated_at=utc_now_iso(),
        conversations=parents,
        discovered_files=[item.to_artifact() for item in discovered],
        warnings=warnings,
        schema_probe=schema_probe,
        total_conversation_count=total_count,
    )
