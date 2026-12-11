import unittest
from datetime import date

from report_builder import demo_data
from report_builder.importer import parse_csv_text
from report_builder.insights import generate_insights
from report_builder.metrics import (aggregate, build_report_data, compare,
                                    fmt_change, fmt_money, fmt_number,
                                    fmt_pct, fmt_roas, goal_status,
                                    group_totals, month_bounds, month_label,
                                    parse_month, pct_change, previous_month,
                                    records_in_month)
from report_builder.store import add_client, add_records, empty_store, get_client


def demo_client():
    data = empty_store()
    slug = add_client(data, **demo_data.DEMO_CLIENT)
    _, client = get_client(data, slug)
    client["goals"] = dict(demo_data.DEMO_GOALS)
    for text in demo_data.DEMO_CSVS.values():
        add_records(client, parse_csv_text(text)["records"])
    return client


class TestMonths(unittest.TestCase):
    def test_parse_month_ok(self):
        self.assertEqual(parse_month("2026-11"), (2026, 11))

    def test_parse_month_bad(self):
        for bad in ("2026-13", "Nov 2026", "2026/11", ""):
            with self.assertRaises(ValueError):
                parse_month(bad)

    def test_previous_month_january(self):
        self.assertEqual(previous_month(2026, 1), (2025, 12))

    def test_previous_month_normal(self):
        self.assertEqual(previous_month(2026, 11), (2026, 10))

    def test_month_bounds_february_leap(self):
        self.assertEqual(month_bounds(2024, 2)[1], date(2024, 2, 29))

    def test_month_label(self):
        self.assertEqual(month_label(2026, 11), "November 2026")

    def test_records_in_month_filters(self):
        client = demo_client()
        november = records_in_month(client["records"], 2026, 11)
        self.assertTrue(all(r["date"].startswith("2026-11") for r in november))
        self.assertEqual(len(november), 11)


class TestDemoTotals(unittest.TestCase):
    """Hand-checked demo numbers (see demo_data docstring)."""

    def setUp(self):
        self.data = build_report_data(demo_client(), 2026, 11,
                                      today=date(2026, 12, 1))
        self.kpis = self.data["kpis"]

    def test_november_spend(self):
        # Google 1800+640+300 = 2740; Meta 1000+400+450 = 1850; total 4590.
        self.assertEqual(self.kpis["spend_cents"], 459000)

    def test_november_conversions(self):
        # Google 60+32+0 = 92; Meta 50+0+30 = 80; total 172.
        self.assertEqual(self.kpis["conversions"], 172)

    def test_november_revenue(self):
        self.assertEqual(self.kpis["revenue_cents"], 2180000)

    def test_november_roas(self):
        self.assertAlmostEqual(self.kpis["roas"], 21800 / 4590, places=6)

    def test_november_cpa(self):
        self.assertAlmostEqual(self.kpis["cpa_cents"], 459000 / 172, places=4)

    def test_november_clicks_impressions(self):
        self.assertEqual(self.kpis["clicks"], 2320)
        self.assertEqual(self.kpis["impressions"], 115000)

    def test_november_ctr_cpc(self):
        self.assertAlmostEqual(self.kpis["ctr"], 2320 / 115000, places=6)
        self.assertAlmostEqual(self.kpis["cpc_cents"], 459000 / 2320, places=4)

    def test_sessions_from_ga4_only(self):
        self.assertEqual(self.kpis["sessions"], 4900)

    def test_ga4_conversions_not_double_counted(self):
        # GA4 reports 76 key events in Nov; headline stays 172, not 248.
        self.assertNotEqual(self.kpis["conversions"], 172 + 76)

    def test_october_totals(self):
        prev = self.data["previous_kpis"]
        self.assertEqual(prev["spend_cents"], 391000)
        self.assertEqual(prev["conversions"], 134)
        self.assertEqual(prev["sessions"], 4300)

    def test_mom_changes(self):
        changes = self.data["changes"]
        self.assertAlmostEqual(changes["spend_cents"], 680 / 3910, places=6)
        self.assertAlmostEqual(changes["conversions"], 38 / 134, places=6)

    def test_channel_table_includes_all_sources(self):
        names = {c["name"] for c in self.data["channels"]}
        self.assertEqual(names, {"Google Ads", "Meta Ads",
                                 "Google Analytics 4",
                                 "Google Search Console"})

    def test_google_channel_spend(self):
        google = [c for c in self.data["channels"]
                  if c["name"] == "Google Ads"][0]
        self.assertEqual(google["spend_cents"], 274000)

    def test_campaigns_sorted_by_spend(self):
        spends = [c["spend_cents"] for c in self.data["campaigns"]]
        self.assertEqual(spends, sorted(spends, reverse=True))

    def test_sources_present(self):
        self.assertIn("Meta Ads", self.data["sources_present"])


class TestDerivedEdgeCases(unittest.TestCase):
    def test_aggregate_empty(self):
        kpis = aggregate([])
        self.assertEqual(kpis["spend_cents"], 0)
        self.assertIsNone(kpis["ctr"])
        self.assertIsNone(kpis["roas"])
        self.assertIsNone(kpis["cpa_cents"])

    def test_pct_change_zero_baseline(self):
        self.assertIsNone(pct_change(100, 0))

    def test_pct_change_none(self):
        self.assertIsNone(pct_change(None, 5))
        self.assertIsNone(pct_change(5, None))

    def test_pct_change_negative(self):
        self.assertAlmostEqual(pct_change(80, 100), -0.2)

    def test_compare_keys(self):
        result = compare(aggregate([]), aggregate([]))
        self.assertIn("roas", result)
        self.assertIsNone(result["spend_cents"])

    def test_group_totals_empty(self):
        self.assertEqual(group_totals([], "channel"), [])


class TestGoals(unittest.TestCase):
    def setUp(self):
        self.client = demo_client()
        self.data = build_report_data(self.client, 2026, 11,
                                      today=date(2026, 11, 15))

    def test_all_four_goals_evaluated(self):
        self.assertEqual(len(self.data["goals"]), 4)

    def test_cpa_goal_met(self):
        goal = [g for g in self.data["goals"] if g["goal"] == "Target CPA"][0]
        self.assertTrue(goal["met"])  # $26.69 <= $30

    def test_roas_goal_met(self):
        goal = [g for g in self.data["goals"] if g["goal"] == "Target ROAS"][0]
        self.assertTrue(goal["met"])  # 4.75x >= 4x

    def test_budget_pacing_progress(self):
        goal = [g for g in self.data["goals"]
                if g["goal"] == "Monthly budget pacing"][0]
        self.assertAlmostEqual(goal["progress"], 4590 / 5000, places=6)
        self.assertAlmostEqual(goal["expected_pacing"], 15 / 30, places=6)

    def test_leads_goal_not_met(self):
        goal = [g for g in self.data["goals"]
                if g["goal"] == "Leads / conversions goal"][0]
        self.assertFalse(goal["met"])  # 172 of 180
        self.assertAlmostEqual(goal["progress"], 172 / 180, places=6)

    def test_no_goals_no_status(self):
        client = demo_client()
        client["goals"] = {}
        self.assertEqual(goal_status(client, aggregate([]), 2026, 11), [])


class TestInsights(unittest.TestCase):
    def setUp(self):
        self.data = build_report_data(demo_client(), 2026, 11,
                                      today=date(2026, 12, 1))
        self.insights = generate_insights(self.data)
        self.joined = "\n".join(self.insights)

    def test_headline_insight_has_real_numbers(self):
        self.assertIn("$4,590.00", self.insights[0])
        self.assertIn("+17.4%", self.insights[0])

    def test_best_cpa_campaign(self):
        self.assertIn("Retargeting - Website Visitors", self.joined)
        self.assertIn("$15.00", self.joined)

    def test_worst_cpa_campaign(self):
        self.assertIn("Most expensive CPA", self.joined)
        self.assertIn("$30.00", self.joined)

    def test_best_roas(self):
        self.assertIn("8.00x", self.joined)

    def test_wasted_spend(self):
        self.assertIn("Wasted spend: $700.00", self.joined)
        self.assertIn("15.3%", self.joined)

    def test_biggest_mover(self):
        self.assertIn("Biggest mover", self.joined)
        self.assertIn("45 to 60", self.joined)

    def test_ctr_and_cpc_moves(self):
        self.assertIn("CTR moved", self.joined)
        self.assertIn("Average CPC moved", self.joined)

    def test_sessions_insight(self):
        self.assertIn("4,900", self.joined)

    def test_channel_share(self):
        self.assertIn("60% of paid spend", self.joined)

    def test_goal_insights(self):
        self.assertIn("Goal check — CPA", self.joined)
        self.assertIn("Budget pacing", self.joined)
        self.assertIn("Leads goal: 172 of 180", self.joined)

    def test_no_data_insight(self):
        client = demo_client()
        client["records"] = []
        data = build_report_data(client, 2026, 11)
        insights = generate_insights(data)
        self.assertEqual(len(insights), 1)
        self.assertIn("No data", insights[0])

    def test_no_previous_month_insight(self):
        data = build_report_data(demo_client(), 2026, 10)
        self.assertFalse(data["has_previous"])
        self.assertIn("unlock month-on-month",
                      generate_insights(data)[0])


class TestFormatting(unittest.TestCase):
    def test_fmt_money_usd(self):
        self.assertEqual(fmt_money(459000, "USD"), "$4,590.00")

    def test_fmt_money_pkr(self):
        self.assertEqual(fmt_money(150000, "PKR"), "Rs 1,500.00")

    def test_fmt_money_negative_and_none(self):
        self.assertEqual(fmt_money(-500, "USD"), "-$5.00")
        self.assertEqual(fmt_money(None, "USD"), "—")

    def test_fmt_number(self):
        self.assertEqual(fmt_number(115000), "115,000")
        self.assertEqual(fmt_number(172.0), "172")
        self.assertEqual(fmt_number(None), "—")

    def test_fmt_pct_and_roas(self):
        self.assertEqual(fmt_pct(0.0202), "2.02%")
        self.assertEqual(fmt_roas(4.749), "4.75x")
        self.assertEqual(fmt_roas(None), "—")

    def test_fmt_change(self):
        self.assertEqual(fmt_change(0.174), "+17.4%")
        self.assertEqual(fmt_change(-0.085), "-8.5%")
        self.assertEqual(fmt_change(None), "no baseline")


if __name__ == "__main__":
    unittest.main()
