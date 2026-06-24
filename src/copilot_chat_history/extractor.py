from __future__ import annotations

from pathlib import Path

from .discovery import discover_files
from .models import Conversation, ExtractionSummary, utc_now_iso
from .parsers import parse_discovered_file
from .schema_probe import probe_schemas


def extract_summary(source_roots: list[Path] | None = None, run_schema_probe: bool = True) -> ExtractionSummary:
    discovered = discover_files(source_roots)
    conversations: list[Conversation] = []
    warnings: list[str] = []

    for item in discovered:
        try:
            parsed = parse_discovered_file(item)
            if parsed:
                conversations.extend(parsed)
            else:
                warnings.append(f"{item.path}: unsupported artifact kind '{item.kind}'")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{item.path}: {exc.__class__.__name__}: {exc}")

    conversations.sort(key=_conversation_sort_key, reverse=True)

    empty_files = sum(1 for conversation in conversations if conversation.message_count == 0)
    if empty_files:
        warnings.append(f"{empty_files} discovered files had no extractable messages.")

    if not conversations:
        warnings.append("No conversations were discovered. Check that VS Code / Cursor chat data exists on this machine.")

    schema_probe = []
    if run_schema_probe:
        schema_probe = [result.to_dict() for result in probe_schemas(source_roots)]

    return ExtractionSummary(
        generated_at=utc_now_iso(),
        conversations=conversations,
        discovered_files=[item.to_artifact() for item in discovered],
        warnings=warnings,
        schema_probe=schema_probe,
    )


def _conversation_sort_key(conversation: Conversation) -> str:
    return conversation.modified_at or conversation.created_at or conversation.discovered_at
