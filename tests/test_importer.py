import unittest
from datetime import date

from report_builder import demo_data
from report_builder.importer import (ImportError_, detect_source,
                                     import_csv_file, map_columns,
                                     money_to_cents, normalise_header,
                                     parse_conversions, parse_count,
                                     parse_csv_text, parse_date, parse_number,
                                     record_id)


class TestHeaders(unittest.TestCase):
    def test_normalise_strips_punctuation(self):
        self.assertEqual(normalise_header("Conv. value"), "conv value")

    def test_normalise_currency_suffix(self):
        self.assertEqual(normalise_header("Amount spent (USD)"),
                         "amount spent usd")

    def test_normalise_bom_and_case(self):
        self.assertEqual(normalise_header("\ufeffCAMPAIGN"), "campaign")

    def test_detect_google_ads(self):
        self.assertEqual(detect_source(
            ["Day", "Campaign", "Impr.", "Clicks", "Cost", "Conversions"]),
            "google_ads")

    def test_detect_meta_ads(self):
        self.assertEqual(detect_source(
            ["Campaign name", "Impressions", "Link clicks", "Amount spent"]),
            "meta_ads")

    def test_detect_ga4(self):
        self.assertEqual(detect_source(
            ["Date", "Session default channel group", "Sessions",
             "Key events"]), "ga4")

    def test_detect_search_console(self):
        self.assertEqual(detect_source(
            ["Date", "Query", "Clicks", "Impressions", "Position"]),
            "search_console")

    def test_detect_generic_fallback(self):
        self.assertEqual(detect_source(["Date", "Campaign", "Spend"]),
                         "generic")

    def test_map_columns_aliases(self):
        mapping = map_columns(["Campaign name", "Amount spent", "Results"])
        self.assertEqual(mapping["campaign"], "Campaign name")
        self.assertEqual(mapping["spend"], "Amount spent")
        self.assertEqual(mapping["conversions"], "Results")


class TestParsing(unittest.TestCase):
    def test_parse_number_commas(self):
        self.assertEqual(parse_number("1,234.56"), parse_number("1234.56"))

    def test_parse_number_currency(self):
        self.assertEqual(float(parse_number("$1,200")), 1200.0)

    def test_parse_number_percent(self):
        self.assertEqual(float(parse_number("12.5%")), 12.5)

    def test_parse_number_parentheses_negative(self):
        self.assertEqual(float(parse_number("(300)")), -300.0)

    def test_parse_number_blank_is_none(self):
        self.assertIsNone(parse_number(""))
        self.assertIsNone(parse_number("--"))

    def test_parse_number_garbage_raises(self):
        with self.assertRaises(ValueError):
            parse_number("abc")

    def test_money_to_cents_exact(self):
        self.assertEqual(money_to_cents("4590.00"), 459000)

    def test_money_to_cents_rounds_half_up(self):
        self.assertEqual(money_to_cents("1.005"), 101)

    def test_money_to_cents_blank_zero(self):
        self.assertEqual(money_to_cents(""), 0)

    def test_money_no_float_drift(self):
        # 0.1 + 0.2 style drift cannot happen in integer cents.
        total = sum(money_to_cents("0.10") for _ in range(10))
        self.assertEqual(total, 100)

    def test_parse_count_rounds(self):
        self.assertEqual(parse_count("1,999.6"), 2000)

    def test_parse_conversions_fractional(self):
        self.assertEqual(parse_conversions("12.345"), 12.35)

    def test_parse_date_iso(self):
        self.assertEqual(parse_date("2026-11-01"), date(2026, 11, 1))

    def test_parse_date_long_form(self):
        self.assertEqual(parse_date("1 Nov 2026"), date(2026, 11, 1))

    def test_parse_date_month_only(self):
        self.assertEqual(parse_date("2026-11"), date(2026, 11, 1))

    def test_parse_date_range_takes_start(self):
        self.assertEqual(parse_date("2026-11-01 - 2026-11-30"),
                         date(2026, 11, 1))

    def test_parse_date_garbage_none(self):
        self.assertIsNone(parse_date("not a date"))


class TestParseCsv(unittest.TestCase):
    def test_google_ads_demo_rows(self):
        result = parse_csv_text(demo_data.GOOGLE_ADS_CSV)
        self.assertEqual(result["source"], "google_ads")
        self.assertEqual(len(result["records"]), 6)
        self.assertEqual(result["skipped"], 0)

    def test_meta_ads_demo_rows(self):
        result = parse_csv_text(demo_data.META_ADS_CSV)
        self.assertEqual(result["source"], "meta_ads")
        self.assertEqual(len(result["records"]), 6)

    def test_ga4_channel_becomes_campaign(self):
        result = parse_csv_text(demo_data.GA4_CSV)
        self.assertEqual(result["source"], "ga4")
        names = {r["campaign"] for r in result["records"]}
        self.assertIn("Organic Search", names)

    def test_search_console_query_becomes_campaign(self):
        result = parse_csv_text(demo_data.SEARCH_CONSOLE_CSV)
        self.assertEqual(result["source"], "search_console")
        self.assertEqual(result["records"][0]["campaign"], "dentist near me")

    def test_bad_rows_skipped_and_counted(self):
        text = ("Day,Campaign,Impr.,Clicks,Cost,Conversions\n"
                "2026-11-01,Good,1000,50,100.00,5\n"
                "not-a-date,Bad,1000,50,100.00,5\n"
                "2026-11-02,Also bad,xyz,50,100.00,5\n")
        result = parse_csv_text(text)
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["skipped"], 2)
        self.assertTrue(result["skip_reasons"])

    def test_total_row_skipped(self):
        text = ("Day,Campaign,Impr.,Clicks,Cost,Conversions\n"
                "2026-11-01,Good,1000,50,100.00,5\n"
                "2026-11-01,Total,1000,50,100.00,5\n")
        result = parse_csv_text(text)
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["skipped"], 1)

    def test_source_override(self):
        result = parse_csv_text(demo_data.GOOGLE_ADS_CSV, source="generic")
        self.assertEqual(result["source"], "generic")

    def test_unknown_source_override_raises(self):
        with self.assertRaises(ImportError_):
            parse_csv_text(demo_data.GOOGLE_ADS_CSV, source="tiktok")

    def test_no_metric_columns_raises(self):
        with self.assertRaises(ImportError_):
            parse_csv_text("Date,Notes\n2026-11-01,hello\n")

    def test_no_date_column_without_default_raises(self):
        with self.assertRaises(ImportError_):
            parse_csv_text("Campaign,Clicks,Cost\nSearch,50,100.00\n")

    def test_no_date_column_with_default_date(self):
        result = parse_csv_text("Campaign,Clicks,Cost\nSearch,50,100.00\n",
                                default_date=date(2026, 11, 1))
        self.assertEqual(result["records"][0]["date"], "2026-11-01")

    def test_preamble_lines_skipped(self):
        text = ("Campaign report\nNov 1, 2026 - Nov 30, 2026\n"
                + demo_data.GOOGLE_ADS_CSV)
        result = parse_csv_text(text)
        self.assertEqual(len(result["records"]), 6)

    def test_money_stored_as_cents(self):
        result = parse_csv_text(demo_data.GOOGLE_ADS_CSV)
        nov_implants = [r for r in result["records"]
                        if r["date"] == "2026-11-01"
                        and "Implants" in r["campaign"]][0]
        self.assertEqual(nov_implants["spend_cents"], 180000)
        self.assertEqual(nov_implants["revenue_cents"], 900000)

    def test_record_id_stable(self):
        first = parse_csv_text(demo_data.META_ADS_CSV)["records"][0]
        second = parse_csv_text(demo_data.META_ADS_CSV)["records"][0]
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["id"], record_id(first))

    def test_record_id_differs_on_change(self):
        record = parse_csv_text(demo_data.META_ADS_CSV)["records"][0]
        changed = dict(record, spend_cents=record["spend_cents"] + 1)
        self.assertNotEqual(record_id(record), record_id(changed))

    def test_missing_file_clear_error(self):
        with self.assertRaises(ImportError_) as ctx:
            import_csv_file("/nonexistent/exports.csv")
        self.assertIn("File not found", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
