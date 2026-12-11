"""Rule-based insights: plain sentences, always backed by real numbers.

Every insight is computed from the report data — nothing is invented.
Campaigns need a minimum spend before they can be "best" or "worst", so a
campaign that spent a few cents cannot top the table by luck.
"""
from __future__ import annotations

from .metrics import fmt_change, fmt_money, fmt_number, fmt_pct, fmt_roas

MIN_SPEND_CENTS = 1000  # $10 — below this a campaign is noise, not signal


def _paid_campaigns(data: dict) -> list[dict]:
    return [c for c in data["campaigns"] if c["spend_cents"] > 0]


def generate_insights(data: dict) -> list[str]:
    currency = data["client"].get("currency", "USD")
    money = lambda cents: fmt_money(cents, currency)  # noqa: E731
    kpis, changes = data["kpis"], data["changes"]
    campaigns = _paid_campaigns(data)
    insights: list[str] = []

    if kpis["record_count"] == 0:
        return [f"No data was imported for {data['month_label']} yet — "
                "import a CSV export to generate insights."]

    # Headline movement vs previous month.
    if data["has_previous"]:
        insights.append(
            f"Spend was {money(kpis['spend_cents'])} in "
            f"{data['month_label']} ({fmt_change(changes['spend_cents'])} vs "
            f"{data['previous_month_label']}), producing "
            f"{fmt_number(kpis['conversions'])} conversions "
            f"({fmt_change(changes['conversions'])}) at a CPA of "
            f"{money(kpis['cpa_cents'])} ({fmt_change(changes['cpa_cents'])}) "
            f"and ROAS of {fmt_roas(kpis['roas'])} "
            f"({fmt_change(changes['roas'])}).")
    else:
        insights.append(
            f"Spend was {money(kpis['spend_cents'])} in "
            f"{data['month_label']}, producing "
            f"{fmt_number(kpis['conversions'])} conversions at a CPA of "
            f"{money(kpis['cpa_cents'])} and ROAS of "
            f"{fmt_roas(kpis['roas'])}. Import last month's exports to "
            "unlock month-on-month comparison.")

    # Best / worst campaign by CPA and ROAS.
    converting = [c for c in campaigns
                  if c["conversions"] > 0 and c["spend_cents"] >= MIN_SPEND_CENTS]
    if len(converting) >= 2:
        best = min(converting, key=lambda c: c["cpa_cents"])
        worst = max(converting, key=lambda c: c["cpa_cents"])
        insights.append(
            f"Best CPA: {best['name']} at {money(best['cpa_cents'])} per "
            f"conversion ({fmt_number(best['conversions'])} conversions on "
            f"{money(best['spend_cents'])} spend).")
        if worst["name"] != best["name"]:
            ratio = (worst["cpa_cents"] / best["cpa_cents"]
                     if best["cpa_cents"] else None)
            insights.append(
                f"Most expensive CPA: {worst['name']} at "
                f"{money(worst['cpa_cents'])} per conversion"
                + (f" — {ratio:.1f}x the best campaign. Consider shifting "
                   "budget toward the winner." if ratio and ratio >= 1.5
                   else "."))
    with_revenue = [c for c in converting if c["revenue_cents"] > 0]
    if with_revenue:
        best_roas = max(with_revenue, key=lambda c: c["roas"])
        insights.append(
            f"Best ROAS: {best_roas['name']} returned "
            f"{fmt_roas(best_roas['roas'])} ({money(best_roas['revenue_cents'])}"
            f" revenue on {money(best_roas['spend_cents'])} spend).")

    # Wasted spend: paid campaigns with zero conversions.
    wasted = [c for c in campaigns if c["conversions"] == 0]
    if wasted:
        total_wasted = sum(c["spend_cents"] for c in wasted)
        share = (total_wasted / kpis["spend_cents"]
                 if kpis["spend_cents"] else 0)
        names = ", ".join(f"{c['name']} ({money(c['spend_cents'])})"
                          for c in wasted)
        insights.append(
            f"Wasted spend: {money(total_wasted)} ({share:.1%} of spend) "
            f"went to {len(wasted)} campaign(s) with zero conversions: "
            f"{names}. Pause, fix the landing page, or set a stop-loss.")

    # Biggest month-on-month movers per campaign.
    if data["has_previous"]:
        previous = {c["name"]: c for c in data["previous_campaigns"]}
        movers = []
        for campaign in data["campaigns"]:
            before = previous.get(campaign["name"])
            if before and before["conversions"]:
                delta = campaign["conversions"] - before["conversions"]
                if delta:
                    movers.append((abs(delta), delta, campaign, before))
        if movers:
            _, delta, campaign, before = max(movers, key=lambda m: m[0])
            direction = "grew" if delta > 0 else "fell"
            insights.append(
                f"Biggest mover: {campaign['name']} conversions {direction} "
                f"from {fmt_number(before['conversions'])} to "
                f"{fmt_number(campaign['conversions'])} "
                f"({delta:+g}) vs {data['previous_month_label']}.")
        # CTR / CPC movement.
        if changes["ctr"] is not None and abs(changes["ctr"]) >= 0.05:
            insights.append(
                f"CTR moved {fmt_change(changes['ctr'])} to "
                f"{fmt_pct(kpis['ctr'])} — "
                + ("ad copy/creative is resonating better."
                   if changes["ctr"] > 0 else
                   "consider refreshing ad copy or tightening targeting."))
        if changes["cpc_cents"] is not None and abs(changes["cpc_cents"]) >= 0.05:
            insights.append(
                f"Average CPC moved {fmt_change(changes['cpc_cents'])} to "
                f"{money(kpis['cpc_cents'])}.")
        if changes["sessions"] is not None and kpis["sessions"]:
            insights.append(
                f"Website sessions were {fmt_number(kpis['sessions'])} "
                f"({fmt_change(changes['sessions'])} vs "
                f"{data['previous_month_label']}).")

    # Channel share of spend.
    paid_channels = [c for c in data["channels"] if c["spend_cents"] > 0]
    if len(paid_channels) >= 2 and kpis["spend_cents"]:
        top = max(paid_channels, key=lambda c: c["spend_cents"])
        insights.append(
            f"{top['name']} took {top['spend_cents'] / kpis['spend_cents']:.0%}"
            f" of paid spend ({money(top['spend_cents'])} of "
            f"{money(kpis['spend_cents'])}).")

    # Goal verdicts.
    for goal in data["goals"]:
        if goal["goal"] == "Target CPA":
            insights.append(
                f"Goal check — CPA {money(goal['actual_cents'])} vs target "
                f"{money(goal['target_cents'])}: "
                + ("on target ✅" if goal["met"] else "above target ⚠️"))
        elif goal["goal"] == "Target ROAS":
            insights.append(
                f"Goal check — ROAS {fmt_roas(goal['actual'])} vs target "
                f"{fmt_roas(goal['target'])}: "
                + ("on target ✅" if goal["met"] else "below target ⚠️"))
        elif goal["goal"] == "Monthly budget pacing":
            insights.append(
                f"Budget pacing: {money(goal['actual_cents'])} of "
                f"{money(goal['target_cents'])} used ({goal['detail']}).")
        elif goal["goal"] == "Leads / conversions goal":
            insights.append(
                f"Leads goal: {goal['detail']} — "
                + ("reached ✅" if goal["met"] else "not yet reached."))
    return insights
