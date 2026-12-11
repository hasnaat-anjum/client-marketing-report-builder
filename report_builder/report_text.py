"""Markdown, JSON, CSV and plain-text email renderers for a report."""
from __future__ import annotations

import csv
import io
import json

from .insights import generate_insights
from .metrics import fmt_change, fmt_money, fmt_number, fmt_pct, fmt_roas

KPI_ROWS = [
    ("Impressions", "impressions", "number"),
    ("Clicks", "clicks", "number"),
    ("CTR", "ctr", "pct"),
    ("Avg. CPC", "cpc_cents", "money"),
    ("CPM", "cpm_cents", "money"),
    ("Spend", "spend_cents", "money"),
    ("Conversions", "conversions", "number"),
    ("CPA", "cpa_cents", "money"),
    ("Revenue", "revenue_cents", "money"),
    ("ROAS", "roas", "roas"),
    ("Conversion rate", "conversion_rate", "pct"),
    ("Sessions (GA4)", "sessions", "number"),
]


def _fmt(value, kind: str, currency: str) -> str:
    return {"money": lambda: fmt_money(value, currency),
            "pct": lambda: fmt_pct(value),
            "roas": lambda: fmt_roas(value)}.get(
                kind, lambda: fmt_number(value))()


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(c).replace("|", "\\|") for c in row) + " |"
              for row in rows]
    return "\n".join(lines)


def _group_rows(groups, currency):
    return [[g["name"], fmt_number(g["impressions"]),
             fmt_number(g["clicks"]), fmt_pct(g["ctr"]),
             fmt_money(g["spend_cents"], currency),
             fmt_number(g["conversions"]),
             fmt_money(g["cpa_cents"], currency),
             fmt_money(g["revenue_cents"], currency), fmt_roas(g["roas"]),
             fmt_number(g["sessions"])] for g in groups]


def render_markdown(data: dict) -> str:
    client, currency = data["client"], data["client"].get("currency", "USD")
    kpis, prev, changes = data["kpis"], data["previous_kpis"], data["changes"]
    lines = [
        f"# {client.get('name', 'Client')} — Marketing Report "
        f"({data['month_label']})",
        "",
        f"Prepared by {client.get('agency') or 'your marketing team'} · "
        f"Compared with {data['previous_month_label']} · Sources: "
        + (", ".join(data["sources_present"]) or "none yet"),
        "",
        "## Key results",
        "",
        _md_table(
            ["KPI", data["month_label"], data["previous_month_label"],
             "Change"],
            [[label, _fmt(kpis[key], kind, currency),
              _fmt(prev[key], kind, currency), fmt_change(changes[key])]
             for label, key, kind in KPI_ROWS]),
        "",
        "## Insights",
        "",
        *[f"- {text}" for text in generate_insights(data)],
        "",
    ]
    if data["goals"]:
        goal_rows = []
        for goal in data["goals"]:
            if "target_cents" in goal:
                target = fmt_money(goal["target_cents"], currency)
                actual = fmt_money(goal["actual_cents"], currency)
            elif goal["goal"] == "Target ROAS":
                target, actual = fmt_roas(goal["target"]), fmt_roas(goal["actual"])
            else:
                target, actual = fmt_number(goal["target"]), fmt_number(goal["actual"])
            goal_rows.append([goal["goal"], target, actual, goal["detail"],
                              "✅ On target" if goal["met"]
                              else "⚠️ Needs attention"])
        lines += ["## Goals", "",
                  _md_table(["Goal", "Target", "Actual", "Detail", "Status"],
                            goal_rows), ""]
    headers = ["Name", "Impr.", "Clicks", "CTR", "Spend", "Conv.", "CPA",
               "Revenue", "ROAS", "Sessions"]
    lines += ["## Performance by channel", "",
              _md_table(headers, _group_rows(data["channels"], currency)), "",
              "## Performance by campaign", "",
              _md_table(headers, _group_rows(data["campaigns"], currency)), "",
              "_Headline KPIs cover paid channels (Google Ads / Meta Ads); "
              "sessions are from GA4, so conversions are never "
              "double-counted._", ""]
    return "\n".join(lines)


def render_json(data: dict) -> str:
    payload = dict(data)
    payload["insights"] = generate_insights(data)
    payload["daily_spend"] = [{"date": d, "spend_cents": cents}
                              for d, cents in data["daily_spend"]]
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def render_csv(data: dict) -> str:
    """One row per campaign plus a TOTAL row; money as decimal units."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["month", "campaign", "source", "impressions", "clicks",
                     "ctr_pct", "spend", "conversions", "cpa", "revenue",
                     "roas", "sessions"])
    for g in data["campaigns"]:
        writer.writerow([
            data["month"], g["name"], g["source"], g["impressions"],
            g["clicks"],
            "" if g["ctr"] is None else f"{g['ctr'] * 100:.2f}",
            f"{g['spend_cents'] / 100:.2f}", g["conversions"],
            "" if g["cpa_cents"] is None else f"{g['cpa_cents'] / 100:.2f}",
            f"{g['revenue_cents'] / 100:.2f}",
            "" if g["roas"] is None else f"{g['roas']:.2f}", g["sessions"]])
    k = data["kpis"]
    writer.writerow([data["month"], "TOTAL (paid channels)", "",
                     k["impressions"], k["clicks"],
                     "" if k["ctr"] is None else f"{k['ctr'] * 100:.2f}",
                     f"{k['spend_cents'] / 100:.2f}", k["conversions"],
                     "" if k["cpa_cents"] is None else f"{k['cpa_cents'] / 100:.2f}",
                     f"{k['revenue_cents'] / 100:.2f}",
                     "" if k["roas"] is None else f"{k['roas']:.2f}",
                     k["sessions"]])
    return buffer.getvalue()


def render_email(data: dict) -> str:
    """A plain-text summary the freelancer can paste into an email."""
    client, currency = data["client"], data["client"].get("currency", "USD")
    kpis, changes = data["kpis"], data["changes"]
    insights = generate_insights(data)
    lines = [
        f"Subject: Your {data['month_label']} marketing report — "
        f"{client.get('name', 'Client')}",
        "",
        "Hi there,",
        "",
        f"Here is your marketing report for {data['month_label']}"
        + (f" (compared with {data['previous_month_label']})."
           if data["has_previous"] else "."),
        "",
        "Headline numbers:",
        f"- Ad spend: {fmt_money(kpis['spend_cents'], currency)}"
        f" ({fmt_change(changes['spend_cents'])})",
        f"- Conversions / leads: {fmt_number(kpis['conversions'])}"
        f" ({fmt_change(changes['conversions'])})",
        f"- Cost per conversion: {fmt_money(kpis['cpa_cents'], currency)}"
        f" ({fmt_change(changes['cpa_cents'])})",
        f"- Revenue tracked: {fmt_money(kpis['revenue_cents'], currency)}"
        f" ({fmt_change(changes['revenue_cents'])})",
        f"- ROAS: {fmt_roas(kpis['roas'])} ({fmt_change(changes['roas'])})",
        f"- Website sessions: {fmt_number(kpis['sessions'])}"
        f" ({fmt_change(changes['sessions'])})",
        "",
        "What stood out:",
        *[f"- {text}" for text in insights[1:4]],
        "",
        "The full report is attached (HTML + PDF-friendly). "
        "Happy to walk through it on a quick call.",
        "",
        "Best regards,",
        client.get("agency") or "Your marketing team",
        "",
    ]
    return "\n".join(lines)
