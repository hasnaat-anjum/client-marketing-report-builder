"""Self-contained HTML report: inline CSS + inline SVG, no JS, no assets.

The file can be emailed to a client or printed to PDF as-is.  All user text
(client/agency/campaign names) is HTML-escaped; the accent colour is
validated as #RRGGBB before it ever reaches the CSS.
"""
from __future__ import annotations

import html

from .insights import generate_insights
from .metrics import (LOWER_IS_BETTER, fmt_change, fmt_money, fmt_number,
                      fmt_pct, fmt_roas)
from .store import validate_accent

KPI_CARDS = [
    ("Spend", "spend_cents", "money"),
    ("Conversions", "conversions", "number"),
    ("CPA", "cpa_cents", "money"),
    ("ROAS", "roas", "roas"),
    ("Revenue", "revenue_cents", "money"),
    ("Clicks", "clicks", "number"),
    ("CTR", "ctr", "pct"),
    ("Avg. CPC", "cpc_cents", "money"),
    ("Impressions", "impressions", "number"),
    ("CPM", "cpm_cents", "money"),
    ("Conv. rate", "conversion_rate", "pct"),
    ("Sessions (GA4)", "sessions", "number"),
]


def _fmt(value, kind: str, currency: str) -> str:
    if kind == "money":
        return fmt_money(value, currency)
    if kind == "pct":
        return fmt_pct(value)
    if kind == "roas":
        return fmt_roas(value)
    return fmt_number(value)


def _delta_html(key: str, change) -> str:
    if change is None:
        return '<div class="delta flat">no baseline</div>'
    good = change < 0 if key in LOWER_IS_BETTER else change > 0
    css = "flat" if change == 0 else ("good" if good else "bad")
    arrow = "▲" if change > 0 else ("▼" if change < 0 else "■")
    return f'<div class="delta {css}">{arrow} {fmt_change(change)} vs prev.</div>'


def svg_bar_chart(title: str, items: list[tuple[str, float]],
                  accent: str, value_label=lambda v: f"{v:,.0f}") -> str:
    """Horizontal SVG bar chart. Labels are escaped; widths are proportional."""
    if not items:
        return ""
    width, row_h, label_w = 720, 30, 230
    height = 34 + row_h * len(items)
    max_value = max((abs(v) for _, v in items), default=0) or 1
    bar_max = width - label_w - 110
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" '
             f'aria-label="{html.escape(title)}" '
             'style="width:100%;height:auto;display:block">',
             f'<text x="0" y="18" font-size="15" font-weight="bold" '
             f'fill="#1a1a2e">{html.escape(title)}</text>']
    for i, (label, value) in enumerate(items):
        y = 30 + i * row_h
        bar_w = max(2, abs(value) / max_value * bar_max)
        short = label if len(label) <= 34 else label[:33] + "…"
        parts.append(
            f'<text x="0" y="{y + 15}" font-size="12" fill="#333">'
            f'{html.escape(short)}</text>'
            f'<rect x="{label_w}" y="{y + 2}" width="{bar_w:.1f}" '
            f'height="16" rx="3" fill="{accent}"/>'
            f'<text x="{label_w + bar_w + 6:.1f}" y="{y + 15}" '
            f'font-size="12" fill="#333">{html.escape(value_label(value))}'
            '</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _table(headers: list[str], rows: list[list[str]]) -> str:
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = "\n".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
        for row in rows) or \
        f'<tr><td colspan="{len(headers)}">No data for this period.</td></tr>'
    return (f"<table><thead><tr>{head}</tr></thead>"
            f"<tbody>{body}</tbody></table>")


def _group_rows(groups: list[dict], currency: str) -> list[list[str]]:
    return [[html.escape(g["name"]), fmt_number(g["impressions"]),
             fmt_number(g["clicks"]), fmt_pct(g["ctr"]),
             fmt_money(g["spend_cents"], currency),
             fmt_number(g["conversions"]),
             fmt_money(g["cpa_cents"], currency),
             fmt_money(g["revenue_cents"], currency), fmt_roas(g["roas"]),
             fmt_number(g["sessions"])] for g in groups]


def render_html(data: dict) -> str:
    client = data["client"]
    currency = client.get("currency", "USD")
    accent = validate_accent(client.get("accent") or "#0A1931")
    kpis, changes = data["kpis"], data["changes"]
    agency = html.escape(client.get("agency") or "Marketing Report")
    name = html.escape(client.get("name") or "Client")

    cards = "\n".join(
        f'<div class="card"><div class="label">{label}</div>'
        f'<div class="value">{_fmt(kpis[key], kind, currency)}</div>'
        f'{_delta_html(key, changes.get(key))}</div>'
        for label, key, kind in KPI_CARDS)

    spend_items = [(c["name"], c["spend_cents"] / 100)
                   for c in data["campaigns"] if c["spend_cents"] > 0][:8]
    conv_items = [(c["name"], c["conversions"])
                  for c in sorted(data["campaigns"],
                                  key=lambda c: -c["conversions"])
                  if c["conversions"] > 0][:8]
    charts = "\n".join(filter(None, [
        svg_bar_chart("Spend by campaign", spend_items, accent,
                      lambda v: fmt_money(v * 100, currency)),
        svg_bar_chart("Conversions by campaign", conv_items, accent,
                      lambda v: fmt_number(v)),
    ]))

    goal_rows = []
    for goal in data["goals"]:
        if "target_cents" in goal:
            target = fmt_money(goal["target_cents"], currency)
            actual = fmt_money(goal["actual_cents"], currency)
        elif goal["goal"] == "Target ROAS":
            target, actual = fmt_roas(goal["target"]), fmt_roas(goal["actual"])
        else:
            target = fmt_number(goal["target"])
            actual = fmt_number(goal["actual"])
        status = "✅ On target" if goal["met"] else "⚠️ Needs attention"
        goal_rows.append([html.escape(goal["goal"]), target, actual,
                          html.escape(goal["detail"]), status])
    goals_html = ("<h2>Goals</h2>" + _table(
        ["Goal", "Target", "Actual", "Detail", "Status"], goal_rows)
        if goal_rows else "")

    insights_html = "\n".join(
        f"<li>{html.escape(text)}</li>" for text in generate_insights(data))
    headers = ["Name", "Impr.", "Clicks", "CTR", "Spend", "Conv.", "CPA",
               "Revenue", "ROAS", "Sessions"]
    sources = ", ".join(data["sources_present"]) or "no sources yet"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} — Marketing Report {html.escape(data['month_label'])}</title>
<style>
  body {{ font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
         margin: 0; color: #1a1a2e; background: #f4f6fb; }}
  header {{ background: {accent}; color: #fff; padding: 32px 40px; }}
  header .agency {{ opacity: .85; font-size: 14px; letter-spacing: .08em;
                    text-transform: uppercase; }}
  header h1 {{ margin: 6px 0 4px; font-size: 30px; }}
  header .period {{ opacity: .9; }}
  main {{ max-width: 960px; margin: 0 auto; padding: 24px 20px 48px; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 12px; margin: 8px 0 24px; }}
  .card {{ background: #fff; border-radius: 10px; padding: 14px 16px;
           border-top: 3px solid {accent}; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  .card .label {{ font-size: 12px; text-transform: uppercase; color: #667; }}
  .card .value {{ font-size: 22px; font-weight: 700; margin: 4px 0; }}
  .delta {{ font-size: 12px; }} .good {{ color: #137333; }}
  .bad {{ color: #b3261e; }} .flat {{ color: #888; }}
  h2 {{ margin: 28px 0 10px; font-size: 19px; }}
  table {{ width: 100%; border-collapse: collapse; background: #fff;
           border-radius: 8px; overflow: hidden; font-size: 13px;
           box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  th, td {{ padding: 8px 10px; text-align: right; border-bottom: 1px solid #e6e9f2; }}
  th:first-child, td:first-child {{ text-align: left; }}
  th {{ background: {accent}; color: #fff; }}
  .panel {{ background: #fff; border-radius: 10px; padding: 16px 20px;
            box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  ul.insights {{ line-height: 1.55; padding-left: 20px; }}
  footer {{ color: #778; font-size: 12px; margin-top: 32px; }}
  @media print {{ body {{ background: #fff; }} .card, table, .panel {{ box-shadow: none; }} }}
</style>
</head>
<body>
<header>
  <div class="agency">{agency}</div>
  <h1>{name} — Marketing Report</h1>
  <div class="period">{html.escape(data['month_label'])} · compared with {html.escape(data['previous_month_label'])} · Sources: {html.escape(sources)}</div>
</header>
<main>
  <div class="cards">{cards}</div>
  <h2>Insights</h2>
  <div class="panel"><ul class="insights">{insights_html}</ul></div>
  {goals_html}
  <h2>Charts</h2>
  <div class="panel">{charts or '<p>No paid campaign data to chart.</p>'}</div>
  <h2>Performance by channel</h2>
  {_table(headers, _group_rows(data['channels'], currency))}
  <h2>Performance by campaign</h2>
  {_table(headers, _group_rows(data['campaigns'], currency))}
  <footer>Prepared by {agency} · Headline KPIs cover paid channels
  (Google Ads / Meta Ads); sessions are from GA4, so conversions are never
  double-counted. Generated with Client Marketing Report Builder.</footer>
</main>
</body>
</html>
"""
