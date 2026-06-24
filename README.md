# Copilot Chat History Viewer

Local-only extractor and HTML report generator for GitHub Copilot Chat and Cursor chat artifacts on macOS.

## What it does

- Scans VS Code / Copilot `workspaceStorage/*/chatSessions/*.json`
- Scans Cursor agent transcripts at `~/.cursor/projects/*/agent-transcripts/*/*.jsonl`
- Resolves workspace folders and SSH remote hosts from `workspace.json`
- Extracts user/assistant messages with tool/thinking details collapsed behind click-to-expand
- Generates a browsable offline HTML report with filters for host, workspace path, SSH host, date bucket, and keyword search
- Writes `schema_probe.json` describing discovered storage shapes

## Screenshot

![HTML report viewer](docs/screenshots/report.png)

## Requirements

- macOS (paths are tuned for VS Code / Cursor on macOS)
- Python 3.10+

## Installation

```bash
git clone git@github.com:zoutei/Github_Copilot_Cursor_Chat_History_Viewer.git
cd Github_Copilot_Cursor_Chat_History_Viewer
pip install -e .
```

Or run without installing:

```bash
PYTHONPATH=src python -m copilot_chat_history.cli --output out/report
```

## Quick start

```bash
python -m copilot_chat_history.cli --output out/report
```

Open `out/report/index.html` in a browser.

Schema probe only:

```bash
python -m copilot_chat_history.cli --probe-only --output out/probe
```

## CLI options

| Flag | Description |
|------|-------------|
| `--source PATH` | Source root to scan. Can be passed multiple times. Defaults to standard VS Code / Cursor locations. |
| `--output PATH` | Output directory for the HTML report (required). |
| `--probe-only` | Only run schema probing and write `schema_probe.json`. |
| `--redact-paths` | Redact filesystem paths in the rendered report. |
| `--no-redact-secrets` | Disable token and secret redaction (enabled by default). |

## Filters in the HTML viewer

- Host (`VS Code / Copilot` vs `Cursor`)
- Source type (`copilot_chat_session` vs `cursor_agent_transcript`)
- Date bucket (Today, Yesterday, This week, month groups)
- Workspace path fragment (local or remote path)
- SSH / remote host fragment
- Keyword search across titles and message previews
- Start / end date

## Output files

After a full extraction to `--output out/report`:

- `out/report/index.html` — browsable offline report
- `out/report/data/summary.json` — full extracted conversation data
- `out/report/data/schema_probe.json` — discovered storage shapes

Tool calls, thinking traces, and code edits are hidden by default; expand each assistant message to view them.

## Privacy

The generated report contains your real chat history, workspace paths, and possibly API tokens from pasted content. By default, common secret patterns are redacted in the HTML output. Keep reports local and do not commit them to a public repository. Use `--redact-paths` if you want to hide filesystem paths in shared screenshots or exports.

## License

MIT — see [LICENSE](LICENSE).
