"""KPI aggregation, period comparison and goal tracking.

Headline KPIs come from paid sources (Google Ads, Meta Ads, generic):
impressions, clicks, spend, conversions, revenue and the derived CTR, CPC,
CPM, CPA, ROAS and conversion rate.  Sessions come from GA4.  This avoids
double-counting conversions that both an ad platform and GA4 report.
All money stays in integer cents until formatting.
"""
from __future__ import annotations

import calendar
import re
from datetime import date

from .importer import PAID_SOURCES, SOURCES

CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "PKR": "Rs ",
                    "INR": "₹", "AED": "AED ", "AUD": "A$", "CAD": "C$"}
# KPIs where a decrease is good news (used for delta colouring).
LOWER_IS_BETTER = {"cpc_cents", "cpm_cents", "cpa_cents"}


def parse_month(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])", (text or "").strip())
    if not match:
        raise ValueError(f"Invalid month {text!r}: use YYYY-MM, e.g. 2026-11.")
    return int(match.group(1)), int(match.group(2))


def month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month,
                                      calendar.monthrange(year, month)[1])


def previous_month(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def month_label(year: int, month: int) -> str:
    return f"{calendar.month_name[month]} {year}"


def records_in_month(records: list[dict], year: int, month: int) -> list[dict]:
    prefix = f"{year:04d}-{month:02d}-"
    return [r for r in records if r["date"].startswith(prefix)]


def _totals(records: list[dict]) -> dict:
    paid = [r for r in records if r["source"] in PAID_SOURCES]
    return {
        "impressions": sum(r["impressions"] for r in paid),
        "clicks": sum(r["clicks"] for r in paid),
        "spend_cents": sum(r["spend_cents"] for r in paid),
        "conversions": round(sum(r["conversions"] for r in paid), 2),
        "revenue_cents": sum(r["revenue_cents"] for r in paid),
        "sessions": sum(r["sessions"] for r in records),
        "record_count": len(records),
    }


def add_derived(kpis: dict) -> dict:
    """Add CTR/CPC/CPM/CPA/ROAS/conversion-rate; None when undefined."""
    imp, clicks = kpis["impressions"], kpis["clicks"]
    spend, conv = kpis["spend_cents"], kpis["conversions"]
    kpis["ctr"] = clicks / imp if imp else None
    kpis["cpc_cents"] = spend / clicks if clicks else None
    kpis["cpm_cents"] = spend / imp * 1000 if imp else None
    kpis["cpa_cents"] = spend / conv if conv else None
    kpis["roas"] = (kpis["revenue_cents"] / spend) if spend else None
    kpis["conversion_rate"] = conv / clicks if clicks else None
    return kpis


def aggregate(records: list[dict]) -> dict:
    return add_derived(_totals(records))


def group_totals(records: list[dict], key: str) -> list[dict]:
    """Per-channel or per-campaign totals (all sources), spend-descending.

    Unlike the headline, group rows include traffic sources so the client
    can see GA4 / Search Console alongside the ad platforms.
    """
    groups: dict[str, list[dict]] = {}
    for record in records:
        name = record["channel"] if key == "channel" else \
            f"{record['campaign']} ({record['channel']})"
        groups.setdefault(name, []).append(record)
    rows = []
    for name, group in groups.items():
        totals = {
            "name": name,
            "source": group[0]["source"],
            "impressions": sum(r["impressions"] for r in group),
            "clicks": sum(r["clicks"] for r in group),
            "spend_cents": sum(r["spend_cents"] for r in group),
            "conversions": round(sum(r["conversions"] for r in group), 2),
            "revenue_cents": sum(r["revenue_cents"] for r in group),
            "sessions": sum(r["sessions"] for r in group),
            "record_count": len(group),
        }
        rows.append(add_derived(totals))
    rows.sort(key=lambda r: (-r["spend_cents"], -r["conversions"],
                             r["name"].lower()))
    return rows


def pct_change(current, previous) -> float | None:
    """Fractional change, or None when there is no meaningful baseline."""
    if current is None or previous is None or previous == 0:
        return None
    return (current - previous) / abs(previous)


def compare(current: dict, previous: dict) -> dict:
    keys = ("impressions", "clicks", "ctr", "cpc_cents", "cpm_cents",
            "spend_cents", "conversions", "cpa_cents", "revenue_cents",
            "roas", "conversion_rate", "sessions")
    return {k: pct_change(current.get(k), previous.get(k)) for k in keys}


def daily_spend(records: list[dict]) -> list[tuple[str, int]]:
    """(date, spend_cents) for paid sources, date-ascending."""
    by_day: dict[str, int] = {}
    for r in records:
        if r["source"] in PAID_SOURCES:
            by_day[r["date"]] = by_day.get(r["date"], 0) + r["spend_cents"]
    return sorted(by_day.items())


def goal_status(client: dict, kpis: dict, year: int, month: int,
                today: date | None = None) -> list[dict]:
    """Evaluate configured goals against this month's KPIs.

    Budget pacing compares spend-so-far with the share of the month that
    has elapsed (a finished month is expected to be 100% paced).
    """
    goals = client.get("goals") or {}
    today = today or date.today()
    start, end = month_bounds(year, month)
    days_in_month = (end - start).days + 1
    elapsed = min(max((min(today, end) - start).days + 1, 0), days_in_month) \
        if today >= start else 0
    expected_pacing = elapsed / days_in_month if days_in_month else 0

    status = []
    if goals.get("target_cpa_cents"):
        actual = kpis["cpa_cents"]
        status.append({
            "goal": "Target CPA", "target_cents": goals["target_cpa_cents"],
            "actual_cents": actual,
            "met": actual is not None and actual <= goals["target_cpa_cents"],
            "detail": "lower is better"})
    if goals.get("target_roas"):
        actual = kpis["roas"]
        status.append({
            "goal": "Target ROAS", "target": goals["target_roas"],
            "actual": actual,
            "met": actual is not None and actual >= goals["target_roas"],
            "detail": "higher is better"})
    if goals.get("monthly_budget_cents"):
        budget = goals["monthly_budget_cents"]
        spent = kpis["spend_cents"]
        status.append({
            "goal": "Monthly budget pacing", "target_cents": budget,
            "actual_cents": spent,
            "progress": spent / budget if budget else None,
            "expected_pacing": expected_pacing,
            "met": spent <= budget,
            "detail": f"{spent / budget:.1%} of budget used, "
                      f"{expected_pacing:.0%} of the month elapsed"})
    if goals.get("leads_goal"):
        goal = goals["leads_goal"]
        status.append({
            "goal": "Leads / conversions goal", "target": goal,
            "actual": kpis["conversions"],
            "progress": kpis["conversions"] / goal if goal else None,
            "met": kpis["conversions"] >= goal,
            "detail": f"{kpis['conversions']:g} of {goal:g} "
                      f"({kpis['conversions'] / goal:.1%})"})
    return status


def build_report_data(client: dict, year: int, month: int,
                      today: date | None = None) -> dict:
    """Everything the HTML / text / JSON renderers need, in one dict."""
    prev_year, prev_month = previous_month(year, month)
    current_records = records_in_month(client["records"], year, month)
    previous_records = records_in_month(client["records"],
                                        prev_year, prev_month)
    current, previous = aggregate(current_records), aggregate(previous_records)
    return {
        "client": {k: client.get(k, "") for k in
                   ("name", "agency", "accent", "currency")},
        "month": f"{year:04d}-{month:02d}",
        "month_label": month_label(year, month),
        "previous_month": f"{prev_year:04d}-{prev_month:02d}",
        "previous_month_label": month_label(prev_year, prev_month),
        "has_previous": bool(previous_records),
        "kpis": current,
        "previous_kpis": previous,
        "changes": compare(current, previous),
        "channels": group_totals(current_records, "channel"),
        "campaigns": group_totals(current_records, "campaign"),
        "previous_campaigns": group_totals(previous_records, "campaign"),
        "daily_spend": daily_spend(current_records),
        "goals": goal_status(client, current, year, month, today=today),
        "sources_present": sorted({SOURCES[r["source"]]
                                   for r in current_records}),
    }


# --- formatting helpers (shared by every renderer) ---------------------------

def fmt_money(cents, currency: str = "USD") -> str:
    if cents is None:
        return "—"
    symbol = CURRENCY_SYMBOLS.get(currency, currency + " ")
    sign = "-" if cents < 0 else ""
    return f"{sign}{symbol}{abs(cents) / 100:,.2f}"


def fmt_number(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.2f}"
    return f"{int(value):,}"


def fmt_pct(fraction, digits: int = 2) -> str:
    return "—" if fraction is None else f"{fraction * 100:.{digits}f}%"


def fmt_change(fraction) -> str:
    """+17.4% / -3.2% / 'no baseline'."""
    if fraction is None:
        return "no baseline"
    return f"{fraction * 100:+.1f}%"


def fmt_roas(roas) -> str:
    return "—" if roas is None else f"{roas:.2f}x"
