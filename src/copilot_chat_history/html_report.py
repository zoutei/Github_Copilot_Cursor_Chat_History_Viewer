from __future__ import annotations

import html
import json
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from .models import Conversation, ExtractionSummary
from .redactor import RedactionConfig, redact_text


STYLE = """
:root {
  color-scheme: dark;
  --bg: #0b0d12;
  --panel: #141820;
  --panel-2: #1b2130;
  --text: #edf2f7;
  --muted: #95a1b2;
  --accent: #5eead4;
  --accent-2: #7aa2f7;
  --border: #2a3142;
  --warning: #fbbf24;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background: radial-gradient(circle at top left, rgba(94, 234, 212, 0.08), transparent 30%),
              radial-gradient(circle at top right, rgba(122, 162, 247, 0.12), transparent 28%),
              var(--bg);
  color: var(--text);
}
header {
  padding: 1.5rem 1.25rem 1rem;
  border-bottom: 1px solid var(--border);
}
h1 { margin: 0 0 0.35rem; font-size: 1.8rem; }
.subtitle { color: var(--muted); font-size: 0.95rem; }
main { display: grid; grid-template-columns: 320px 1fr; min-height: calc(100vh - 92px); }
.sidebar, .content { padding: 1rem; }
.sidebar {
  border-right: 1px solid var(--border);
  background: rgba(255,255,255,0.02);
  position: sticky;
  top: 0;
  align-self: start;
  max-height: 100vh;
  overflow: auto;
}
.card {
  background: rgba(255,255,255,0.03);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 0.9rem;
  margin-bottom: 0.85rem;
}
label { display: block; font-size: 0.85rem; color: var(--muted); margin-bottom: 0.65rem; }
input, select {
  width: 100%;
  margin-top: 0.25rem;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--panel);
  color: var(--text);
  padding: 0.65rem 0.75rem;
}
.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.75rem;
  margin-bottom: 1rem;
}
.summary {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 0.85rem;
}
.summary .value { font-size: 1.45rem; font-weight: 700; }
.summary .label { color: var(--muted); font-size: 0.85rem; }
.group {
  margin-bottom: 1.25rem;
}
.group-title {
  font-size: 0.8rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--muted);
  margin: 0 0 0.55rem;
}
.conversation {
  background: rgba(255,255,255,0.025);
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: hidden;
  margin-bottom: 0.7rem;
}
.conversation summary {
  cursor: pointer;
  list-style: none;
  padding: 0.85rem 0.95rem;
}
.conversation summary::-webkit-details-marker { display: none; }
.title-row {
  display: flex;
  justify-content: space-between;
  gap: 0.75rem;
  align-items: start;
}
.title-row strong { font-size: 0.98rem; line-height: 1.35; }
.meta {
  color: var(--muted);
  font-size: 0.82rem;
  margin-top: 0.35rem;
  display: grid;
  gap: 0.15rem;
}
.badge-row { display: flex; flex-wrap: wrap; gap: 0.35rem; margin-top: 0.45rem; }
.badge {
  display: inline-block;
  padding: 0.15rem 0.5rem;
  border-radius: 999px;
  background: rgba(122, 162, 247, 0.14);
  border: 1px solid rgba(122, 162, 247, 0.28);
  color: var(--text);
  font-size: 0.74rem;
}
.badge.remote {
  background: rgba(94, 234, 212, 0.12);
  border-color: rgba(94, 234, 212, 0.28);
}
.badge.subagent { background: rgba(251, 191, 36, 0.18); color: #fde68a; }
.subagent-group {
  margin: 0.75rem 0.95rem 0.95rem;
  padding-top: 0.5rem;
  border-top: 1px dashed var(--border);
}
.subagent-group > summary {
  cursor: pointer;
  color: var(--muted);
  font-size: 0.85rem;
  margin-bottom: 0.5rem;
}
.plan-links {
  margin: 0.35rem 0.95rem 0.75rem;
  font-size: 0.82rem;
  color: var(--muted);
}
.plan-links a { color: var(--accent-2); }
.messages { border-top: 1px solid var(--border); }
.message {
  padding: 0.8rem 0.95rem;
  border-top: 1px solid rgba(255,255,255,0.04);
}
.message:first-child { border-top: 0; }
.message .role {
  color: var(--accent);
  font-size: 0.75rem;
  text-transform: uppercase;
  letter-spacing: 0.08em;
}
.message .timestamp { color: var(--muted); font-size: 0.78rem; margin: 0.15rem 0 0.45rem; }
.message pre {
  white-space: pre-wrap;
  word-break: break-word;
  margin: 0;
  background: rgba(0,0,0,0.22);
  padding: 0.7rem;
  border-radius: 10px;
}
.message details {
  margin-top: 0.45rem;
  background: rgba(0,0,0,0.18);
  border-radius: 10px;
  padding: 0.45rem 0.6rem;
}
.message details summary {
  cursor: pointer;
  color: var(--warning);
  font-size: 0.82rem;
}
.raw {
  background: var(--panel-2);
  color: #cfe1ff;
  padding: 0.85rem;
  border-top: 1px solid var(--border);
  overflow-x: auto;
  font-size: 0.78rem;
}
.small { color: var(--muted); font-size: 0.85rem; }
.empty { color: var(--muted); padding: 2rem 0.5rem; }
.hidden { display: none !important; }
.combobox { position: relative; margin-top: 0.25rem; }
.combobox-trigger {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--panel);
  color: var(--text);
  padding: 0.65rem 0.75rem;
  cursor: pointer;
  text-align: left;
  font: inherit;
}
.combobox-value {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  font-size: 0.88rem;
}
.combobox-chevron { color: var(--muted); font-size: 0.75rem; flex-shrink: 0; }
.combobox-panel {
  position: absolute;
  z-index: 30;
  left: 0;
  right: 0;
  top: calc(100% + 4px);
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 10px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.35);
  overflow: hidden;
}
.combobox-search {
  width: 100%;
  margin: 0;
  border: 0;
  border-bottom: 1px solid var(--border);
  border-radius: 0;
  background: var(--panel-2);
}
.combobox-options {
  max-height: 220px;
  overflow-y: auto;
}
.combobox-option {
  padding: 0.55rem 0.75rem;
  cursor: pointer;
  font-size: 0.8rem;
  line-height: 1.35;
  word-break: break-all;
}
.combobox-option:hover,
.combobox-option.selected { background: rgba(122, 162, 247, 0.16); }
.combobox-option.muted { color: var(--muted); font-style: italic; }
@media (max-width: 980px) {
  main { grid-template-columns: 1fr; }
  .sidebar { position: static; max-height: none; border-right: 0; border-bottom: 1px solid var(--border); }
  .summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
"""

SCRIPT = """
let conversationIndex = [];

function conversationHaystack(payload) {
  return [
    payload.title,
    payload.host,
    payload.source_type,
    payload.workspace_path || '',
    payload.remote_host || '',
    payload.session_id || '',
    payload.search_preview || ''
  ].join(' ').toLowerCase();
}

function debounce(fn, delayMs) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delayMs);
  };
}

function buildConversationIndex() {
  conversationIndex = Array.from(document.querySelectorAll('[data-conversation]')).map((node) => {
    const payload = JSON.parse(node.dataset.conversation);
    return {
      node,
      haystack: conversationHaystack(payload),
      host: (payload.host || '').toLowerCase(),
      sourceType: (payload.source_type || '').toLowerCase(),
      workspacePath: payload.workspace_path || '',
      remoteHost: payload.remote_host || '',
      created: (payload.modified_at || payload.created_at || '').slice(0, 10),
      sortDate: payload.sort_date || payload.modified_at || payload.created_at || '',
      dateBucket: payload.date_bucket || '',
    };
  });
}

function applyFilters() {
  const host = document.getElementById('filter-host').value.toLowerCase();
  const workspace = document.getElementById('filter-workspace').value;
  const remote = document.getElementById('filter-remote').value;
  const sourceType = document.getElementById('filter-source-type').value.toLowerCase();
  const search = document.getElementById('filter-search').value.toLowerCase();
  const start = document.getElementById('filter-start').value;
  const end = document.getElementById('filter-end').value;
  const bucket = document.getElementById('filter-bucket').value;

  let visible = 0;
  for (const item of conversationIndex) {
    const matchesHost = !host || item.host === host;
    const matchesWorkspace = !workspace || item.workspacePath === workspace;
    const matchesRemote = !remote || item.remoteHost === remote;
    const matchesSource = !sourceType || item.sourceType === sourceType;
    const matchesSearch = !search || item.haystack.includes(search);
    const matchesStart = !start || !item.created || item.created >= start;
    const matchesEnd = !end || !item.created || item.created <= end;
    const matchesBucket = !bucket || item.dateBucket === bucket;
    const show = matchesHost && matchesWorkspace && matchesRemote && matchesSource && matchesSearch && matchesStart && matchesEnd && matchesBucket;
    item.node.classList.toggle('hidden', !show);
    if (show) visible += 1;
  }

  document.querySelectorAll('[data-group]').forEach((group) => {
    const hasVisible = !!group.querySelector('[data-conversation]:not(.hidden)');
    group.classList.toggle('hidden', !hasVisible);
  });

  const counter = document.getElementById('visible-count');
  if (counter) counter.textContent = String(visible);
}

function applySort() {
  const order = document.getElementById('filter-sort')?.value || 'desc';
  const multiplier = order === 'asc' ? 1 : -1;
  const sortLookup = new Map(conversationIndex.map((item) => [item.node, item.sortDate]));

  document.querySelectorAll('[data-group]').forEach((group) => {
    const nodes = Array.from(group.querySelectorAll('[data-conversation]'));
    nodes.sort((left, right) => {
      const leftDate = sortLookup.get(left) || '';
      const rightDate = sortLookup.get(right) || '';
      return multiplier * leftDate.localeCompare(rightDate);
    });
    nodes.forEach((node) => group.appendChild(node));
  });

  const groups = Array.from(document.querySelectorAll('[data-group]'));
  const parent = groups[0]?.parentElement;
  if (!parent) return;

  groups.sort((left, right) => {
    const groupDate = (group) => {
      const dates = Array.from(group.querySelectorAll('[data-conversation]'))
        .map((node) => sortLookup.get(node) || '')
        .filter(Boolean)
        .sort();
      if (!dates.length) return '';
      return order === 'asc' ? dates[0] : dates[dates.length - 1];
    };
    return multiplier * groupDate(left).localeCompare(groupDate(right));
  });
  groups.forEach((group) => parent.appendChild(group));
}

function closeAllComboboxes(except) {
  document.querySelectorAll('.combobox.open').forEach((combobox) => {
    if (combobox !== except) combobox.classList.remove('open');
  });
  document.querySelectorAll('.combobox-panel').forEach((panel) => {
    if (!except || panel.closest('.combobox') !== except) panel.classList.add('hidden');
  });
}

function initCombobox(combobox, options, hiddenInputId, emptyLabel) {
  const hiddenInput = document.getElementById(hiddenInputId);
  const trigger = combobox.querySelector('.combobox-trigger');
  const valueNode = combobox.querySelector('.combobox-value');
  const panel = combobox.querySelector('.combobox-panel');
  const searchInput = combobox.querySelector('.combobox-search');
  const optionsNode = combobox.querySelector('.combobox-options');
  const allOptions = ['', ...options];

  function renderOptions(filterText) {
    const query = (filterText || '').toLowerCase();
    const filtered = allOptions.filter((option) => {
      if (!query) return true;
      const label = option || emptyLabel;
      return label.toLowerCase().includes(query);
    });
    optionsNode._filtered = filtered;
    optionsNode.innerHTML = filtered.map((option, index) => {
      const label = option || emptyLabel;
      const selected = hiddenInput.value === option ? ' selected' : '';
      const muted = option ? '' : ' muted';
      return `<div class="combobox-option${selected}${muted}" data-index="${index}">${escapeHtml(label)}</div>`;
    }).join('');
  }

  function setValue(value) {
    hiddenInput.value = value;
    valueNode.textContent = value || emptyLabel;
    renderOptions(searchInput.value);
    closeAllComboboxes();
    applyFilters();
  }

  trigger.addEventListener('click', () => {
    const isOpen = combobox.classList.contains('open');
    closeAllComboboxes();
    if (!isOpen) {
      combobox.classList.add('open');
      panel.classList.remove('hidden');
      searchInput.value = '';
      renderOptions('');
      searchInput.focus();
    }
  });

  searchInput.addEventListener('input', () => renderOptions(searchInput.value));
  searchInput.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeAllComboboxes();
  });

  optionsNode.addEventListener('click', (event) => {
    const option = event.target.closest('.combobox-option');
    if (!option) return;
    const filtered = optionsNode._filtered || [];
    const value = filtered[Number(option.dataset.index)] ?? '';
    setValue(value);
  });

  renderOptions('');
}

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

const debouncedApplyFilters = debounce(applyFilters, 250);

document.addEventListener('click', (event) => {
  if (!event.target.closest('.combobox')) closeAllComboboxes();
});

document.addEventListener('DOMContentLoaded', () => {
  buildConversationIndex();
  const optionsNode = document.getElementById('filter-options');
  if (optionsNode) {
    const options = JSON.parse(optionsNode.textContent);
    initCombobox(document.getElementById('combobox-workspace'), options.workspace_paths || [], 'filter-workspace', 'All folders');
    initCombobox(document.getElementById('combobox-remote'), options.remote_hosts || [], 'filter-remote', 'All hosts');
  }
  applySort();
  applyFilters();
});

window.addEventListener('input', (event) => {
  if (event.target.id === 'filter-search') {
    debouncedApplyFilters();
    return;
  }
  if (event.target.matches('select, input[type="date"]')) {
    applyFilters();
  }
});

document.getElementById('filter-sort')?.addEventListener('change', applySort);
"""


def build_report(summary: ExtractionSummary, output_dir: Path, redact_config: RedactionConfig | None = None) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    data_dir = output_dir / "data"
    data_dir.mkdir(exist_ok=True)

    payload = summary.to_dict()
    (data_dir / "summary.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    if summary.schema_probe:
        (data_dir / "schema_probe.json").write_text(json.dumps(summary.schema_probe, indent=2), encoding="utf-8")

    index_file = output_dir / "index.html"
    index_file.write_text(render_index(summary, redact_config), encoding="utf-8")
    return index_file


def render_index(summary: ExtractionSummary, redact_config: RedactionConfig | None) -> str:
    conversations = list(summary.conversations)
    hosts = sorted({conversation.host for conversation in conversations})
    source_types = sorted({conversation.source_type for conversation in conversations})
    remote_hosts = sorted({conversation.remote_host for conversation in conversations if conversation.remote_host})
    workspace_paths = sorted({conversation.workspace_path for conversation in conversations if conversation.workspace_path})
    buckets = _ordered_buckets(conversations)
    filter_options_json = json.dumps({"workspace_paths": workspace_paths, "remote_hosts": remote_hosts})

    grouped_html = render_grouped_conversations(conversations, redact_config)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>AI Chat History</title>
<style>{STYLE}</style>
</head>
<body>
<script type="application/json" id="filter-options">{filter_options_json}</script>
<header>
  <h1>AI Chat History</h1>
  <div class="subtitle">Generated {html.escape(summary.generated_at)} · <span id="visible-count">{len(conversations)}</span> visible of {len(conversations)} parent conversations ({summary.total_conversation_count} total including subagents) · {len(summary.discovered_files)} source files</div>
</header>
<main>
  <aside class="sidebar">
    <div class="card">
      <strong>Filters</strong>
      <label>Host
        <select id="filter-host"><option value="">All</option>{_options(hosts)}</select>
      </label>
      <label>Source type
        <select id="filter-source-type"><option value="">All</option>{_options(source_types)}</select>
      </label>
      <label>Date bucket
        <select id="filter-bucket"><option value="">All</option>{_options(buckets)}</select>
      </label>
      <label>Workspace folder
        {_render_combobox("combobox-workspace", "filter-workspace", "All folders")}
      </label>
      <label>SSH / remote host
        {_render_combobox("combobox-remote", "filter-remote", "All hosts")}
      </label>
      <label>Search
        <input id="filter-search" type="text" placeholder="keyword in title or messages" />
      </label>
      <label>Start date
        <input id="filter-start" type="date" />
      </label>
      <label>End date
        <input id="filter-end" type="date" />
      </label>
      <label>Sort by date
        <select id="filter-sort">
          <option value="desc" selected>Newest first</option>
          <option value="asc">Oldest first</option>
        </select>
      </label>
    </div>
    <div class="card">
      <strong>Overview</strong>
      <div class="small">Hosts: {html.escape(', '.join(hosts) if hosts else 'none')}</div>
      <div class="small">Remote SSH hosts: {len(remote_hosts)}</div>
      <div class="small">Warnings: {len(summary.warnings)}</div>
    </div>
    <div class="card">
      <strong>Data files</strong>
      <div class="small"><a href="data/summary.json">summary.json</a> — full extracted data</div>
      <div class="small"><a href="data/schema_probe.json">schema_probe.json</a> — discovered storage shapes</div>
    </div>
    {render_warnings(summary.warnings)}
  </aside>
  <section class="content">
    <div class="summary-grid">
      <div class="summary"><div class="value">{len(conversations)}</div><div class="label">Conversations</div></div>
      <div class="summary"><div class="value">{len(summary.discovered_files)}</div><div class="label">Source files</div></div>
      <div class="summary"><div class="value">{len(remote_hosts)}</div><div class="label">SSH hosts</div></div>
      <div class="summary"><div class="value">{len(buckets)}</div><div class="label">Date buckets</div></div>
    </div>
    {grouped_html}
  </section>
</main>
<script>{SCRIPT}</script>
</body>
</html>"""


def render_grouped_conversations(conversations: Iterable[Conversation], redact_config: RedactionConfig | None) -> str:
    conversations = list(conversations)
    if not conversations:
        return '<div class="empty">No conversations were extracted.</div>'

    by_bucket: dict[str, list[Conversation]] = defaultdict(list)
    for conversation in conversations:
        by_bucket[conversation.date_bucket].append(conversation)

    sections: list[str] = []
    for bucket in _ordered_buckets(conversations):
        items = by_bucket.get(bucket, [])
        if not items:
            continue
        cards = "".join(render_conversation(conversation, redact_config) for conversation in items)
        sections.append(
            f"""<section class="group" data-group="{html.escape(bucket)}">
  <h2 class="group-title">{html.escape(bucket)} ({len(items)})</h2>
  {cards}
</section>"""
        )
    return "".join(sections)


def render_conversation(conversation: Conversation, redact_config: RedactionConfig | None) -> str:
    filter_payload = _filter_payload(conversation, redact_config)

    created = conversation.created_at or ""
    modified = conversation.modified_at or ""
    workspace = conversation.workspace_path or "no workspace path"
    remote = conversation.remote_host or "local"
    badges = [
        f'<span class="badge">{html.escape(conversation.host)}</span>',
        f'<span class="badge">{html.escape(conversation.source_type)}</span>',
    ]
    if conversation.remote_host:
        badges.append(f'<span class="badge remote">ssh:{html.escape(conversation.remote_host)}</span>')
    if conversation.message_count:
        badges.append(f'<span class="badge">{conversation.message_count} messages</span>')
    if conversation.children:
        badges.append(f'<span class="badge subagent">{len(conversation.children)} subagents</span>')

    message_blocks = []
    for message in conversation.messages:
        content = _maybe_redact(message.content, redact_config)
        detail_html = ""
        if message.collapsible and message.detail:
            detail = _maybe_redact(message.detail, redact_config)
            detail_html = f"""<details>
  <summary>Show thoughts / tools / code edits</summary>
  <pre>{html.escape(detail)}</pre>
</details>"""
        message_blocks.append(
            f"""<div class="message">
  <div class="role">{html.escape(message.role)}</div>
  <div class="timestamp">{html.escape(message.timestamp or '')}</div>
  <pre>{html.escape(content)}</pre>
  {detail_html}
</div>"""
        )

    dataset = html.escape(json.dumps(filter_payload, ensure_ascii=False), quote=True)
    plan_html = _render_plan_links(conversation, redact_config)
    subagent_html = _render_subagents(conversation, redact_config)

    return f"""<details class="conversation" data-conversation="{dataset}">
  <summary>
    <div class="title-row">
      <strong>{html.escape(_maybe_redact(conversation.title, redact_config))}</strong>
      <span class="small">{html.escape(modified[:10] if modified else created[:10])}</span>
    </div>
    <div class="meta">
      <span>{html.escape(_maybe_redact(workspace, redact_config))}</span>
      <span>{html.escape(remote)} · {html.escape(conversation.source_type)}</span>
    </div>
    <div class="badge-row">{''.join(badges)}</div>
  </summary>
  {plan_html}
  <div class="messages">
    {''.join(message_blocks) if message_blocks else '<div class="message"><div class="small">No messages in this session.</div></div>'}
  </div>
  {subagent_html}
</details>"""


def _filter_payload(conversation: Conversation, redact_config: RedactionConfig | None) -> dict:
    previews = []
    for message in conversation.messages[:6]:
        text = _maybe_redact(message.summary or message.content, redact_config)
        previews.append(text)
    return {
        "title": _maybe_redact(conversation.title, redact_config),
        "host": conversation.host,
        "source_type": conversation.source_type,
        "workspace_path": _maybe_redact(conversation.workspace_path or "", redact_config) or None,
        "remote_host": conversation.remote_host,
        "session_id": conversation.session_id,
        "created_at": conversation.created_at,
        "modified_at": conversation.modified_at,
        "sort_date": conversation.modified_at or conversation.created_at or "",
        "date_bucket": conversation.date_bucket,
        "message_count": conversation.message_count,
        "subagent_count": len(conversation.children),
        "search_preview": " ".join(previews)[:1200],
    }


def _render_plan_links(conversation: Conversation, redact_config: RedactionConfig | None) -> str:
    if not conversation.related_plans:
        return ""
    links = []
    for plan in conversation.related_plans:
        label = plan.name or Path(plan.path).name
        path = _maybe_redact(plan.path, redact_config)
        links.append(f'<div><a href="file://{html.escape(path)}">{html.escape(label)}</a></div>')
    return f'<div class="plan-links"><strong>Related plans</strong>{"".join(links)}</div>'


def _render_subagents(conversation: Conversation, redact_config: RedactionConfig | None) -> str:
    if not conversation.children:
        return ""
    cards = "".join(_render_subagent_card(child, redact_config) for child in conversation.children)
    return f"""<details class="subagent-group">
  <summary>Subagents ({len(conversation.children)})</summary>
  {cards}
</details>"""


def _render_subagent_card(conversation: Conversation, redact_config: RedactionConfig | None) -> str:
    label_parts = [conversation.agent_type or "subagent"]
    if conversation.agent_description:
        label_parts.append(conversation.agent_description)
    label = " · ".join(part for part in label_parts if part)
    preview = conversation.messages[0].summary if conversation.messages else conversation.title
    return f"""<details class="conversation">
  <summary>
    <div class="title-row">
      <strong>{html.escape(label)}</strong>
      <span class="small">{conversation.message_count} messages</span>
    </div>
    <div class="meta"><span>{html.escape(_maybe_redact(preview or '', redact_config))}</span></div>
  </summary>
  <div class="messages">
    {''.join(_render_message_block(message, redact_config) for message in conversation.messages[:12])}
  </div>
</details>"""


def _render_message_block(message, redact_config: RedactionConfig | None) -> str:
    content = _maybe_redact(message.content, redact_config)
    detail_html = ""
    if message.collapsible and message.detail:
        detail = _maybe_redact(message.detail, redact_config)
        detail_html = f"""<details>
  <summary>Show thoughts / tools / code edits</summary>
  <pre>{html.escape(detail)}</pre>
</details>"""
    return f"""<div class="message">
  <div class="role">{html.escape(message.role)}</div>
  <div class="timestamp">{html.escape(message.timestamp or '')}</div>
  <pre>{html.escape(content)}</pre>
  {detail_html}
</div>"""


def _maybe_redact(text: str, redact_config: RedactionConfig | None) -> str:
    if not redact_config:
        return text
    return redact_text(text, redact_config)


def render_warnings(warnings: list[str]) -> str:
    if not warnings:
        return '<div class="card"><strong>Warnings</strong><div class="small">None</div></div>'
    return '<div class="card"><strong>Warnings</strong>' + "".join(f'<div class="small">{html.escape(w)}</div>' for w in warnings[:12]) + "</div>"


def _options(values: Iterable[str]) -> str:
    return "".join(f'<option value="{html.escape(value)}">{html.escape(value)}</option>' for value in values)


def _render_combobox(combobox_id: str, hidden_input_id: str, empty_label: str) -> str:
    return f"""<div class="combobox" id="{html.escape(combobox_id)}">
  <button type="button" class="combobox-trigger" aria-haspopup="listbox">
    <span class="combobox-value">{html.escape(empty_label)}</span>
    <span class="combobox-chevron">▾</span>
  </button>
  <input type="hidden" id="{html.escape(hidden_input_id)}" value="" />
  <div class="combobox-panel hidden">
    <input type="text" class="combobox-search" placeholder="Filter options..." />
    <div class="combobox-options" role="listbox"></div>
  </div>
</div>"""


def _ordered_buckets(conversations: Iterable[Conversation]) -> list[str]:
    preferred = ["Today", "Yesterday", "This week", "This month"]
    present = {conversation.date_bucket for conversation in conversations}
    ordered = [bucket for bucket in preferred if bucket in present]
    ordered.extend(sorted(bucket for bucket in present if bucket not in preferred and bucket != "Unknown date"))
    if "Unknown date" in present:
        ordered.append("Unknown date")
    return ordered
