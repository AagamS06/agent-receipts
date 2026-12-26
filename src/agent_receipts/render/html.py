"""Render a receipt as one self-contained HTML page with a step timeline (Design.md).

* Offline and safe to email or attach to CI: inline CSS and a tiny inline script (the
  theme toggle) only, plus a ``default-src 'none'`` Content-Security-Policy, so nothing
  is fetched and nothing phones home. No web fonts (Design.md fonts first, system stacks
  after).
* Every log-derived string is HTML-escaped by Jinja2 autoescaping; the script never reads
  receipt data.
* Ends with the same hidden ``<!-- agent-receipts:sha256=… head=… -->`` line as the
  Markdown comment, so ``agent-receipts check receipt.json --comment receipt.html`` works.
* Deterministic: the same receipt and timeline give the same bytes.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from jinja2 import Environment
from markupsafe import Markup, escape

from agent_receipts.diffmap import DiffMap, MappedHunk
from agent_receipts.models import SEVERITY_ORDER, Receipt
from agent_receipts.render import _HEX, GLYPH, _tokens, digest, full_digest
from agent_receipts.render.diffmap import needs_attention, tested_count
from agent_receipts.timeline import Step

MAX_FINDINGS_OPEN = 10
MAX_FILES = 200
MAX_DIFF_ROWS = 100

# Glyphs are paired with a text label everywhere (status never relies on colour alone).
# U+FE0E asks for the text (not emoji) presentation.
STEP_GLYPH = {
    "user": "●",
    "edit": "✎︎",
    "check": "⚗︎",
    "command": "›",
    "read": "○",
    "mcp": "◆",
    "web": "↗︎",
    "plan": "≡",
    "gap": "⋮",
}
STEP_LABEL = {
    "user": "User",
    "edit": "Edit",
    "check": "Check",
    "command": "Command",
    "read": "Read",
    "mcp": "MCP",
    "web": "Web",
    "plan": "Plan",
    "gap": "",
}

CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "img-src data:; base-uri 'none'; form-action 'none'"
)

CSS = """
:root{--bg:#FAFAF7;--surface:#FFFFFF;--border:#E4E2DC;--text:#1B1C1E;--text-muted:#6B6E73;
--accent:#3B5BDB;--verified:#2B8A3E;--stale:#B26A00;--failed:#C92A2A;--unverified:#5F6B7A;
--sev-critical:#C92A2A;--sev-high:#D9480F;--sev-medium:#B08900;--sev-low:#1971C2;--sev-info:#5F6B7A;
--sans:Inter,system-ui,-apple-system,"Segoe UI",sans-serif;
--mono:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color-scheme:light}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#111214;--surface:#1A1C1F;
--border:#2C2F33;--text:#E8E8E6;--text-muted:#9A9DA3;--accent:#7C93F5;--verified:#51CF66;
--stale:#FFB84D;--failed:#FF6B6B;--unverified:#A5B1C2;--sev-critical:#FF6B6B;--sev-high:#FF8A4C;
--sev-medium:#F2C94C;--sev-low:#74C0FC;--sev-info:#A5B1C2;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#111214;--surface:#1A1C1F;--border:#2C2F33;--text:#E8E8E6;
--text-muted:#9A9DA3;--accent:#7C93F5;--verified:#51CF66;--stale:#FFB84D;--failed:#FF6B6B;
--unverified:#A5B1C2;--sev-critical:#FF6B6B;--sev-high:#FF8A4C;--sev-medium:#F2C94C;
--sev-low:#74C0FC;--sev-info:#A5B1C2;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:400 16px/1.5 var(--sans)}
.wrap{max-width:760px;margin:0 auto;padding:24px 16px 48px}
header.top{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:16px}
header.top h1{font-size:20px;line-height:1.25;font-weight:600;margin:0}
.meta{font:12px/1.5 var(--mono);color:var(--text-muted);overflow-wrap:anywhere}
button.theme{font:12px var(--sans);color:var(--text);background:var(--surface);border:1px solid var(--border);
border-radius:4px;padding:4px 8px;cursor:pointer}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:16px;margin:16px 0}
.verdict{border-left:4px solid var(--status);background:color-mix(in srgb,var(--status) 10%,var(--surface));
border-radius:8px;padding:12px 16px;margin:16px 0}
.verdict .word{font-size:20px;font-weight:600;line-height:1.25;color:var(--status)}
.verdict p{margin:4px 0 0;font-size:14px;color:var(--text-muted);overflow-wrap:anywhere}
.s-VERIFIED{--status:var(--verified)}.s-STALE{--status:var(--stale)}
.s-FAILED{--status:var(--failed)}.s-UNVERIFIED{--status:var(--unverified)}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:16px 0}
.tile{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:12px}
.tile .n{font:600 25px/1.25 var(--mono);font-variant-numeric:tabular-nums}
.tile .n.small{font-size:16px;line-height:1.6}
.tile .l{font-size:12px;color:var(--text-muted);text-transform:uppercase;letter-spacing:.04em}
@media (max-width:560px){.stats{grid-template-columns:repeat(2,1fr)}ol.tl li{grid-template-columns:28px 16px 1fr;padding-left:6px}}
h2{font-size:16px;font-weight:600;margin:0 0 8px}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--border);vertical-align:top}
th{font-size:12px;color:var(--text-muted);font-weight:600;text-transform:uppercase}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td.rule{white-space:nowrap}
code,.mono{font-family:var(--mono);font-size:13px;overflow-wrap:anywhere}
.badge{display:inline-block;font:600 11px/1.4 var(--sans);text-transform:uppercase;padding:2px 6px;
border-radius:4px;color:var(--sev);background:color-mix(in srgb,var(--sev) 12%,transparent)}
.sev-critical{--sev:var(--sev-critical)}.sev-high{--sev:var(--sev-high)}.sev-medium{--sev:var(--sev-medium)}
.sev-low{--sev:var(--sev-low)}.sev-info{--sev:var(--sev-info)}
details summary{cursor:pointer;color:var(--accent);font-size:14px;margin-top:8px}
ol.tl{list-style:none;margin:0;padding:0}
ol.tl li{display:grid;grid-template-columns:52px 20px 1fr;gap:8px;padding:4px 0 4px 12px;
border-left:3px solid transparent;font-size:14px;align-items:baseline}
ol.tl li.span{border-left-color:var(--status);background:color-mix(in srgb,var(--status) 6%,transparent)}
ol.tl li.span-start{border-top-left-radius:6px}ol.tl li.span-end{border-bottom-left-radius:6px}
ol.tl .idx{font:12px var(--mono);color:var(--text-muted);font-variant-numeric:tabular-nums;text-align:right}
ol.tl .g{font-family:var(--mono);text-align:center;color:var(--text-muted)}
ol.tl li.k-edit .g{color:var(--accent)}ol.tl li.k-check .g{color:var(--verified)}
ol.tl li.k-check.bad .g{color:var(--failed)}
ol.tl li.risky .g{color:var(--sev-high)}
ol.tl .body{min-width:0;overflow-wrap:anywhere}
ol.tl .kind{font-size:12px;color:var(--text-muted);margin-right:6px}
ol.tl .detail,ol.tl .t{font-size:12px;color:var(--text-muted);margin-left:6px}
ol.tl li.k-gap{color:var(--text-muted);font-style:italic}
.tag{font:600 11px var(--sans);color:var(--status);margin-left:6px;text-transform:uppercase}
.ok{color:var(--verified)}.bad-t{color:var(--failed)}
.dm-why{display:block;font-size:13px;margin-top:2px;overflow-wrap:anywhere}td code{overflow-wrap:anywhere}
.note{font-size:12px;color:var(--text-muted);margin:8px 0 0}
dl.kv{display:grid;grid-template-columns:1fr auto;gap:4px 16px;margin:0;font-size:14px}
dl.kv dt{overflow-wrap:anywhere}dl.kv dd{margin:0;font-family:var(--mono);font-variant-numeric:tabular-nums;text-align:right}
ul.plain{margin:0;padding-left:20px;font-size:14px}
footer{font:12px/1.5 var(--mono);color:var(--text-muted);margin-top:24px;overflow-wrap:anywhere}
@media print{button.theme{display:none}.card,.tile{break-inside:avoid}}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
"""

SCRIPT = """(function(){var k="agent-receipts-theme",r=document.documentElement;
try{var s=localStorage.getItem(k);if(s==="dark"||s==="light")r.setAttribute("data-theme",s);}catch(e){}
var b=document.getElementById("theme");if(!b)return;
b.addEventListener("click",function(){var d=r.getAttribute("data-theme")||
(window.matchMedia&&matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light");
var n=d==="dark"?"light":"dark";r.setAttribute("data-theme",n);
try{localStorage.setItem(k,n);}catch(e){}});})();"""

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{{ csp }}">
<meta name="referrer" content="no-referrer">
<meta name="generator" content="{{ r.generator }}">
<title>Agent receipt · {{ r.verdict.status }}{% if r.repo %} · {{ r.repo }}{% endif %}</title>
<style>{{ css|safe }}</style>
</head>
<body>
<div class="wrap">
<header class="top">
<div>
<h1>Agent receipt</h1>
<div class="meta">{% if r.repo %}{{ r.repo }}{% endif %}{% if r.branch %} · {{ r.branch }}{% endif %}{% if head %} · {{ head }}{% endif %} · {{ generated }}</div>
</div>
<button class="theme" id="theme" type="button" aria-label="Switch between light and dark theme">Theme</button>
</header>
<main>
<section class="verdict s-{{ r.verdict.status }}" aria-label="Verdict">
<div class="word"><span aria-hidden="true">{{ glyph }}</span> {{ r.verdict.status }}</div>
<p>{{ r.verdict.reason|ticks }}</p>
</section>

<section class="stats" aria-label="Summary">
<div class="tile"><div class="n">{{ r.files_changed|length }}</div><div class="l">Files changed</div></div>
<div class="tile"><div class="n">{{ r.usage.commands_run }}</div><div class="l">Commands run</div></div>
<div class="tile"><div class="n{% if findings_summary != '0' %} small{% endif %}">{{ findings_summary }}</div><div class="l">Findings</div></div>
<div class="tile"><div class="n">{{ tokens }}</div><div class="l">Tokens</div></div>
</section>

<section class="card" aria-labelledby="h-findings">
<h2 id="h-findings">Findings ({{ findings|length }})</h2>
{% if findings %}
<table>
<thead><tr><th scope="col">Severity</th><th scope="col">Rule</th><th scope="col">What happened</th><th scope="col" class="num">Step</th></tr></thead>
<tbody>
{% for f in findings[:max_open] %}
<tr><td><span class="badge sev-{{ f.severity }}">{{ f.severity }}</span></td><td class="mono rule">{{ f.rule_id }}</td><td>{{ f.title }}: <code>{{ f.evidence }}</code></td><td class="num mono"><a href="#step-{{ f.event_idx }}">{{ f.event_idx }}</a></td></tr>
{% endfor %}
</tbody>
</table>
{% if findings|length > max_open %}
<details><summary>+{{ findings|length - max_open }} more</summary>
<table><tbody>
{% for f in findings[max_open:] %}
<tr><td><span class="badge sev-{{ f.severity }}">{{ f.severity }}</span></td><td class="mono rule">{{ f.rule_id }}</td><td>{{ f.title }}: <code>{{ f.evidence }}</code></td><td class="num mono"><a href="#step-{{ f.event_idx }}">{{ f.event_idx }}</a></td></tr>
{% endfor %}
</tbody></table>
</details>
{% endif %}
{% else %}
<p class="note">No risky actions matched the rules.</p>
{% endif %}
</section>

<section class="card s-{{ r.verdict.status }}" aria-labelledby="h-timeline">
<h2 id="h-timeline">Timeline</h2>
{% if steps %}
<ol class="tl">
{% for s in steps %}
<li{% if s.kind != 'gap' %} id="step-{{ s.idx }}"{% endif %} class="k-{{ s.kind }}{% if s.risky %} risky{% endif %}{% if s.ok is false %} bad{% endif %}{% if s.idx in span and s.kind != 'gap' %} span{% if s.idx == span_start %} span-start{% endif %}{% if s.idx == span_end %} span-end{% endif %}{% endif %}">
<span class="idx">{% if s.kind != 'gap' %}{{ s.idx }}{% endif %}</span>
<span class="g" aria-hidden="true">{% if s.risky %}⚠&#xfe0e;{% else %}{{ step_glyph[s.kind] }}{% endif %}</span>
<span class="body">{% if s.kind == 'gap' %}{{ s.text }}{% else %}<span class="kind">{{ step_label[s.kind] }}{% if s.risky %} · risky{% endif %}</span>{% if s.kind in ('command', 'check') %}<code>{{ s.text }}</code>{% else %}{{ s.text }}{% endif %}{% if s.detail %}<span class="detail{% if s.ok is true %} ok{% elif s.ok is false %} bad-t{% endif %}">{{ s.detail }}</span>{% endif %}{% for rid in s.risky %} <span class="badge sev-{{ sev_of[rid] }}">{{ rid }}</span>{% endfor %}{% if s.idx == r.verdict.last_edit_idx and s.kind == 'edit' %}<span class="tag">last edit</span>{% endif %}{% if s.idx == r.verdict.last_check_idx and s.kind in ('check', 'command') %}<span class="tag">{{ check_tag }}</span>{% endif %}{% if s.time %}<span class="t">{{ s.time }}</span>{% endif %}{% endif %}</span>
</li>
{% endfor %}
</ol>
<p class="note">{{ span_note }}{% if partial %} Rendered from a saved JSON receipt, so only the steps the receipt names are shown; render from the session log for the full timeline.{% endif %}</p>
{% else %}
<p class="note">No steps to show.</p>
{% endif %}
</section>

{% if dm %}
<section class="card" aria-labelledby="h-diffmap">
<h2 id="h-diffmap">Diff map ({{ dm.hunks|length }} hunks vs <code>{{ dm_base }}</code>)</h2>
{% if dm.hunks %}
<div class="stats dm">
<div class="tile"><div class="n">{{ dm.counts.full }}</div><div class="l">Written by a step</div></div>
<div class="tile"><div class="n">{{ dm_tested }}</div><div class="l">Tested after</div></div>
<div class="tile"><div class="n">{{ dm.counts.partial }}</div><div class="l">Partly matched</div></div>
<div class="tile"><div class="n">{{ dm.counts.unmatched + dm.counts.file_only }}</div><div class="l">Not explained</div></div>
</div>
<table>
<thead><tr><th scope="col">File</th><th scope="col" class="num">Lines</th><th scope="col">Written by</th><th scope="col">Tested after</th></tr></thead>
<tbody>
{% for h in dm_rows %}
<tr><td><code>{{ h.path }}</code>{% if dm_why[loop.index0] %}<span class="dm-why bad-t">{{ dm_why[loop.index0] }}{% if h.hint %} · maybe {{ h.hint|ticks }}{% endif %}</span>{% endif %}</td><td class="num mono">{{ dm_lines(h) }}</td><td>{% if h.step is not none %}<a href="#step-{{ h.step }}">step {{ h.step }}</a>{% if h.match == 'file_only' %}?{% elif h.match == 'partial' %} ({{ h.matched_lines }}/{{ h.lines }} lines){% endif %}{% else %}<span class="bad-t">no step</span>{% endif %}</td><td>{% if h.step is none %}–{% elif h.tested == 'passed' %}<span class="ok">✔ <a href="#step-{{ h.tested_step }}">step {{ h.tested_step }}</a></span>{% elif h.tested == 'failed' %}<span class="bad-t">✖ <a href="#step-{{ h.tested_step }}">step {{ h.tested_step }}</a></span>{% elif h.tested == 'unknown' %}? step {{ h.tested_step }}{% else %}<span class="bad-t">no check after it</span>{% endif %}</td></tr>
{% endfor %}
</tbody>
</table>
{% if dm.hunks|length > dm_rows|length %}<p class="note">… and {{ dm.hunks|length - dm_rows|length }} more hunks; run <code>agent-receipts diff-map</code> for all of them.</p>{% endif %}
{% else %}
<p class="note">No changed lines since this base.</p>
{% endif %}
{% if dm.skipped %}<p class="note">Not compared (binary or too large): {{ dm.skipped|length }} files.</p>{% endif %}
<p class="note">Shown for review only: the diff map is not part of the JSON receipt or its hash.</p>
</section>
{% endif %}

<section class="card" aria-labelledby="h-files">
<h2 id="h-files">Files changed ({{ r.files_changed|length }})</h2>
{% if r.files_changed %}
<ul class="plain">
{% for p in r.files_changed[:max_files] %}<li><code>{{ p }}</code></li>
{% endfor %}
{% if r.files_changed|length > max_files %}<li>… and {{ r.files_changed|length - max_files }} more</li>{% endif %}
</ul>
{% else %}<p class="note">None.</p>{% endif %}
<h2 style="margin-top:16px">Checks run</h2>
{% if r.verdict.checks %}<ul class="plain">{% for c in r.verdict.checks[:20] %}<li><code>{{ c }}</code></li>{% endfor %}</ul>{% else %}<p class="note">None.</p>{% endif %}
</section>

<section class="card" aria-labelledby="h-assume">
<h2 id="h-assume">Assumptions the agent stated ({{ r.assumptions|length }})</h2>
{% if r.assumptions %}<ul class="plain">{% for a in r.assumptions[:10] %}<li>{{ a }}</li>{% endfor %}</ul>{% else %}<p class="note">None found.</p>{% endif %}
</section>

<section class="card" aria-labelledby="h-usage">
<h2 id="h-usage">Usage</h2>
<dl class="kv">
{% for model, t in r.usage.tokens_by_model.items() %}<dt>{{ model }}</dt><dd>{{ fmt_tokens(t.get('input', 0) + t.get('output', 0)) }} tokens</dd>
{% endfor %}
{% for k, v in tools %}<dt>{{ k }}</dt><dd>×{{ v }}</dd>
{% endfor %}
</dl>
{% if r.usage.mcp_servers %}<p class="note">MCP servers: {{ r.usage.mcp_servers[:20]|join(', ') }}</p>{% endif %}
<h2 style="margin-top:16px">Sessions ({{ r.sessions|length }})</h2>
<ul class="plain">
{% for s in r.sessions[:20] %}<li>{{ s.harness }}{% if s.models %} ({{ s.models|join(', ') }}){% endif %} · {{ s.events }} events{% if s.unknown_records %} · {{ s.unknown_records }} unrecognised records{% endif %}</li>
{% endfor %}
</ul>
</section>
</main>
<footer>generated by {{ r.generator }} · receipt sha256:{{ digest }}{% if head %} · head {{ head }}{% endif %} · verify with <code>agent-receipts check</code></footer>
</div>
<script>{{ script|safe }}</script>
</body>
</html>
<!-- agent-receipts:sha256={{ full_digest }}{% if head_full %} head={{ head_full }}{% endif %} -->
"""

_TICKS = re.compile(r"`([^`\n]+)`")


def ticks(value: object) -> Markup:
    """Escape ``value`` and show `backtick spans` as <code> (the verdict reason uses them)."""
    return Markup(_TICKS.sub(r"<code>\1</code>", str(escape(str(value or "")))))  # noqa: S704


_env = Environment(autoescape=True, trim_blocks=True, lstrip_blocks=True)
_env.filters["ticks"] = ticks
_tpl = _env.from_string(TEMPLATE)


def _utc(t: datetime) -> datetime:
    return t.astimezone(UTC) if t.tzinfo else t.replace(tzinfo=UTC)


def _span(r: Receipt) -> tuple[int | None, int | None, str, str]:
    """The bracket that explains the verdict: (start, end, label on the check, note)."""
    v = r.verdict
    e, c = v.last_edit_idx, v.last_check_idx
    if v.status == "STALE" and e is not None and c is not None:
        return (
            c,
            e,
            "last check",
            (
                f"Bracket: checks last passed at step {c}, then files were edited again at "
                f"step {e}, so the result no longer covers the final code."
            ),
        )
    if v.status == "FAILED" and c is not None:
        start = e if e is not None and e < c else c
        return (
            start,
            c,
            "failed check",
            (f"Bracket: the check at step {c} ran after the final edit and failed."),
        )
    if v.status == "VERIFIED" and c is not None:
        start = e if e is not None and e < c else c
        return (
            start,
            c,
            "last check",
            (
                "Bracket: from the final edit to the passing check that verifies it."
                if e is not None
                else "No files were edited; the bracket marks the last passing check."
            ),
        )
    if v.status == "UNVERIFIED" and e is not None:
        return e, e, "", "No tests or lint ran, so nothing covers the last edit."
    return None, None, "", ""


def _dm_lines(h: MappedHunk) -> str:
    if not h.added:
        return f"after {h.start}"
    return str(h.start) if h.start == h.end else f"{h.start}–{h.end}"


def to_html(
    r: Receipt,
    steps: list[Step],
    *,
    partial: bool = False,
    diff: DiffMap | None = None,
    diff_base: str = "",
) -> str:
    """Render ``r`` with timeline ``steps`` (from :func:`build_timeline`, or
    :func:`key_steps` with ``partial=True`` when only a JSON receipt is available).

    ``diff`` adds a diff-map card (hunks needing review first); it is display only."""
    counts: dict[str, int] = {}
    for f in r.findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    summary = (
        " · ".join(f"{counts[s]} {s}" for s in sorted(counts, key=SEVERITY_ORDER.__getitem__))
        or "0"
    )
    findings = sorted(r.findings, key=lambda f: (SEVERITY_ORDER[f.severity], f.event_idx))
    sev_of: dict[str, str] = {}
    for f in findings:
        sev_of.setdefault(f.rule_id, f.severity)
    for s in steps:
        for rid in s.risky:
            sev_of.setdefault(rid, "info")
    head_full = r.head_sha.lower() if r.head_sha and _HEX.fullmatch(r.head_sha) else None
    start, end, check_tag, note = _span(r)
    span = set(range(start, end + 1)) if start is not None and end is not None else set()
    rows: list[MappedHunk] = []
    if diff is not None:  # hunks that need a look first, then the rest, in diff order
        order = sorted(
            range(len(diff.hunks)), key=lambda i: (not needs_attention(diff.hunks[i]), i)
        )
        rows = [diff.hunks[i] for i in order[:MAX_DIFF_ROWS]]
    return _tpl.render(
        r=r,
        csp=CSP,
        css=CSS.strip(),
        script=SCRIPT,
        glyph=GLYPH[r.verdict.status],
        findings_summary=summary,
        findings=findings,
        sev_of=sev_of,
        max_open=MAX_FINDINGS_OPEN,
        max_files=MAX_FILES,
        tokens=_tokens(r.usage.total_tokens),
        fmt_tokens=_tokens,
        tools=list(r.usage.tool_counts.items())[:30],
        steps=steps,
        step_glyph=STEP_GLYPH,
        step_label=STEP_LABEL,
        span=span,
        span_start=start,
        span_end=end,
        span_note=note,
        check_tag=check_tag,
        partial=partial,
        head=head_full[:7] if head_full else None,
        head_full=head_full,
        generated=_utc(r.generated_at).strftime("%Y-%m-%d %H:%M UTC"),
        digest=digest(r),
        full_digest=full_digest(r),
        dm=diff,
        dm_base=diff_base,
        dm_rows=rows,
        dm_why=[needs_attention(h) for h in rows],
        dm_tested=tested_count(diff) if diff is not None else 0,
        dm_lines=_dm_lines,
    )
