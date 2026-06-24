from __future__ import annotations

import argparse
from pathlib import Path

from .extractor import extract_summary
from .html_report import build_report
from .redactor import RedactionConfig
from .schema_probe import probe_schemas, write_probe_report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract Copilot and Cursor chat history into a local HTML report.")
    parser.add_argument("--source", action="append", type=Path, help="Source root to scan. Can be passed multiple times.")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for the HTML report.")
    parser.add_argument("--probe-only", action="store_true", help="Only run schema probing and write schema_probe.json.")
    parser.add_argument("--redact-paths", action="store_true", help="Redact filesystem paths in the rendered report.")
    parser.add_argument("--no-redact-secrets", action="store_true", help="Disable token and secret redaction.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    source_roots = args.source or None

    if args.probe_only:
        results = probe_schemas(source_roots)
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
    print(f"Conversations: {len(summary.conversations)}")
    print(f"Source files: {len(summary.discovered_files)}")
    if summary.warnings:
        print(f"Warnings: {len(summary.warnings)}")


if __name__ == "__main__":
    main()
