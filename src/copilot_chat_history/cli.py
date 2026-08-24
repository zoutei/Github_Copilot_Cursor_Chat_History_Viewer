from __future__ import annotations

import argparse
from pathlib import Path

from .discovery import SourceRoot
from .extractor import extract_summary
from .html_report import build_report
from .redactor import RedactionConfig
from .remote_sync import default_remote_specs, sync_remote_paths
from .schema_probe import probe_schemas, write_probe_report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract Copilot, Cursor, Claude Code, Codex, and Copilot CLI chat history into a local HTML report.")
    parser.add_argument("--source", action="append", type=Path, help="Source root to scan. Can be passed multiple times.")
    parser.add_argument(
        "--remote",
        action="append",
        help="Sync remote path before scanning, e.g. science:~/.cursor/projects. Repeatable.",
    )
    parser.add_argument(
        "--remote-defaults",
        action="store_true",
        help="Include default remote paths for science (Cursor, Claude Code, Codex, Copilot CLI).",
    )
    parser.add_argument(
        "--remote-host",
        default="science",
        help="SSH host alias used with --remote-defaults (default: science).",
    )
    parser.add_argument(
        "--remote-refresh",
        action="store_true",
        help="Delete cached remote data before syncing.",
    )
    parser.add_argument("--output", type=Path, required=True, help="Output directory for the HTML report.")
    parser.add_argument("--probe-only", action="store_true", help="Only run schema probing and write schema_probe.json.")
    parser.add_argument("--redact-paths", action="store_true", help="Redact filesystem paths in the rendered report.")
    parser.add_argument("--no-redact-secrets", action="store_true", help="Disable token and secret redaction.")
    return parser.parse_args()


def build_source_roots(args: argparse.Namespace) -> list[SourceRoot] | None:
    from .discovery import DEFAULT_SOURCE_ROOTS

    extra_roots: list[SourceRoot] = []
    if args.source:
        extra_roots.extend(SourceRoot(path=path) for path in args.source)

    remote_specs = list(args.remote or [])
    if args.remote_defaults:
        for spec in default_remote_specs(args.remote_host):
            if spec not in remote_specs:
                remote_specs.append(spec)

    if remote_specs:
        cache_dir = args.output / ".remote-cache"
        sync_results = sync_remote_paths(remote_specs, cache_dir, refresh=args.remote_refresh)
        for result in sync_results:
            extra_roots.append(SourceRoot(path=result.local_path, remote_host=result.remote_host))

    if args.source:
        return extra_roots

    roots = [SourceRoot(path=path) for path in DEFAULT_SOURCE_ROOTS]
    roots.extend(extra_roots)
    return roots


def main() -> None:
    args = parse_args()
    source_roots = build_source_roots(args) or None

    if args.probe_only:
        probe_paths = [root.path for root in source_roots] if source_roots else None
        results = probe_schemas(probe_paths)
        report_path = write_probe_report(results, args.output)
        print(f"Wrote schema probe to {report_path}")
        return

    summary = extract_summary(source_roots, run_schema_probe=True)
    redact_config = RedactionConfig(
        redact_paths=bool(args.redact_paths),
        redact_secrets=not bool(args.no_redact_secrets),
    )
    report_path = build_report(summary, args.output, redact_config)
    print(f"Wrote {report_path}")
    print(f"Conversations: {len(summary.conversations)} (total parsed: {summary.total_conversation_count})")
    print(f"Source files: {len(summary.discovered_files)}")
    if summary.warnings:
        print(f"Warnings: {len(summary.warnings)}")


if __name__ == "__main__":
    main()
