import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

from report_builder import demo_data
from report_builder.cli import main
from report_builder.importer import parse_csv_text
from report_builder.metrics import build_report_data
from report_builder.report_html import render_html, svg_bar_chart
from report_builder.report_text import (render_csv, render_email, render_json,
                                        render_markdown)
from report_builder.store import (StoreError, add_client, add_records,
                                  empty_store, get_client, load_store,
                                  save_store, slugify, validate_accent)
from tests.test_metrics_insights import demo_client


class TestStore(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(slugify("Bright Smiles Dental!"),
                         "bright-smiles-dental")

    def test_slugify_empty_raises(self):
        with self.assertRaises(StoreError):
            slugify("!!!")

    def test_validate_accent_ok(self):
        self.assertEqual(validate_accent("#0a1931"), "#0A1931")

    def test_validate_accent_rejects_css_injection(self):
        for bad in ("red", "#12345", "#0A1931; } body{display:none}", ""):
            with self.assertRaises(StoreError):
                validate_accent(bad)

    def test_add_client_bad_currency(self):
        with self.assertRaises(StoreError):
            add_client(empty_store(), "Acme", currency="dollars")

    def test_add_client_twice_keeps_records(self):
        data = empty_store()
        slug = add_client(data, "Acme", agency="Old Agency")
        _, client = get_client(data, slug)
        add_records(client, parse_csv_text(demo_data.GOOGLE_ADS_CSV)["records"])
        add_client(data, "Acme", agency="New Agency")
        _, client = get_client(data, slug)
        self.assertEqual(client["agency"], "New Agency")
        self.assertEqual(len(client["records"]), 6)

    def test_unknown_client_clear_error(self):
        with self.assertRaises(StoreError) as ctx:
            get_client(empty_store(), "nope")
        self.assertIn("Unknown client", str(ctx.exception))

    def test_get_client_by_display_name(self):
        data = empty_store()
        add_client(data, "Bright Smiles Dental")
        slug, _ = get_client(data, "Bright Smiles Dental")
        self.assertEqual(slug, "bright-smiles-dental")

    def test_dedup_on_reimport(self):
        data = empty_store()
        slug = add_client(data, "Acme")
        _, client = get_client(data, slug)
        records = parse_csv_text(demo_data.META_ADS_CSV)["records"]
        self.assertEqual(add_records(client, records), (6, 0))
        self.assertEqual(add_records(client, records), (0, 6))
        self.assertEqual(len(client["records"]), 6)

    def test_save_load_roundtrip_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.json"
            data = empty_store()
            add_client(data, "Acme")
            save_store(data, path)
            self.assertEqual(load_store(path)["clients"].keys(), {"acme"})
            add_client(data, "Beta")
            save_store(data, path)
            backup = Path(str(path) + ".bak")
            self.assertTrue(backup.exists())
            self.assertIn("acme", backup.read_text())
            self.assertNotIn("beta", backup.read_text())

    def test_load_missing_store_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_store(Path(tmp) / "nope.json"),
                             {"clients": {}})

    def test_load_corrupt_store_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.json"
            path.write_text("{not json")
            with self.assertRaises(StoreError):
                load_store(path)


class TestReports(unittest.TestCase):
    def setUp(self):
        self.data = build_report_data(demo_client(), 2026, 11,
                                      today=date(2026, 12, 1))

    def test_html_self_contained(self):
        page = render_html(self.data)
        self.assertIn("<!DOCTYPE html>", page)
        self.assertNotIn("<script", page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertIn("<svg", page)

    def test_html_has_kpis_and_branding(self):
        page = render_html(self.data)
        self.assertIn("Bright Smiles Dental", page)
        self.assertIn("Hasnaat Digital", page)
        self.assertIn("$4,590.00", page)
        self.assertIn("#0A1931", page)

    def test_html_escapes_user_text(self):
        client = demo_client()
        client["name"] = '<script>alert("x")</script>'
        page = render_html(build_report_data(client, 2026, 11))
        self.assertNotIn('<script>alert("x")</script>', page)
        self.assertIn("&lt;script&gt;", page)

    def test_html_print_friendly(self):
        self.assertIn("@media print", render_html(self.data))

    def test_svg_chart_escapes_labels(self):
        chart = svg_bar_chart("T", [("<b>x</b>", 10)], "#0A1931")
        self.assertIn("&lt;b&gt;", chart)
        self.assertNotIn("<b>x</b>", chart)

    def test_svg_chart_empty(self):
        self.assertEqual(svg_bar_chart("T", [], "#0A1931"), "")

    def test_markdown_report(self):
        md = render_markdown(self.data)
        self.assertIn("# Bright Smiles Dental — Marketing Report", md)
        self.assertIn("| Spend | $4,590.00 | $3,910.00 | +17.4% |", md)
        self.assertIn("## Insights", md)
        self.assertIn("## Goals", md)

    def test_json_report(self):
        payload = json.loads(render_json(self.data))
        self.assertEqual(payload["kpis"]["spend_cents"], 459000)
        self.assertTrue(payload["insights"])
        self.assertEqual(payload["month"], "2026-11")

    def test_csv_report_total_row(self):
        text = render_csv(self.data)
        self.assertIn("TOTAL (paid channels)", text)
        self.assertIn("4590.00", text)
        self.assertIn("172", text)

    def test_email_draft(self):
        email = render_email(self.data)
        self.assertTrue(email.startswith("Subject: Your November 2026"))
        self.assertIn("Ad spend: $4,590.00 (+17.4%)", email)
        self.assertIn("Hasnaat Digital", email)


class TestCli(unittest.TestCase):
    def run_cli(self, store, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--store", str(store), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_demo_summary_report_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "store.json"
            code, out, _ = self.run_cli(store, "demo")
            self.assertEqual(code, 0)
            self.assertIn("22 records imported", out)
            # Demo is idempotent thanks to dedup.
            code, out, _ = self.run_cli(store, "demo")
            self.assertIn("0 records imported", out)
            code, out, _ = self.run_cli(
                store, "summary", "--client", "bright-smiles-dental",
                "--month", "2026-11")
            self.assertEqual(code, 0)
            self.assertIn("$4,590.00", out)
            out_dir = Path(tmp) / "reports"
            code, out, _ = self.run_cli(
                store, "report", "--client", "bright-smiles-dental",
                "--month", "2026-11", "--out", str(out_dir))
            self.assertEqual(code, 0)
            names = {p.name for p in out_dir.iterdir()}
            self.assertEqual(len(names), 5)
            self.assertTrue(any(n.endswith(".html") for n in names))
            self.assertTrue(any(n.endswith("-email.txt") for n in names))

    def test_client_add_list_import_goals(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "store.json"
            csv_path = Path(tmp) / "google.csv"
            csv_path.write_text(demo_data.GOOGLE_ADS_CSV)
            code, out, _ = self.run_cli(
                store, "client", "add", "--name", "Acme Dental",
                "--agency", "My Agency", "--accent", "#123456")
            self.assertEqual(code, 0)
            self.assertIn("acme-dental", out)
            code, out, _ = self.run_cli(store, "client", "list")
            self.assertIn("Acme Dental", out)
            code, out, _ = self.run_cli(
                store, "import", "--client", "acme-dental", str(csv_path))
            self.assertEqual(code, 0)
            self.assertIn("detected Google Ads", out)
            self.assertIn("6 rows added", out)
            code, out, _ = self.run_cli(
                store, "import", "--client", "acme-dental", str(csv_path))
            self.assertIn("6 duplicates", out)
            code, out, _ = self.run_cli(
                store, "goals", "set", "--client", "acme-dental",
                "--target-cpa", "30", "--target-roas", "4",
                "--monthly-budget", "5000", "--leads-goal", "180")
            self.assertEqual(code, 0)
            self.assertIn("Target CPA:", out)
            code, out, _ = self.run_cli(
                store, "goals", "show", "--client", "acme-dental")
            self.assertIn("4.00x", out)
            code, out, _ = self.run_cli(
                store, "dashboard", "--client", "acme-dental")
            self.assertEqual(code, 0)

    def test_import_missing_file_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "store.json"
            self.run_cli(store, "demo")
            code, _, err = self.run_cli(
                store, "import", "--client", "bright-smiles-dental",
                str(Path(tmp) / "missing.csv"))
            self.assertEqual(code, 1)
            self.assertIn("File not found", err)

    def test_unknown_client_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = self.run_cli(
                Path(tmp) / "s.json", "summary", "--client", "ghost")
            self.assertEqual(code, 1)
            self.assertIn("Unknown client", err)

    def test_bad_accent_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = self.run_cli(
                Path(tmp) / "s.json", "client", "add", "--name", "Acme",
                "--accent", "navy")
            self.assertEqual(code, 1)
            self.assertIn("Invalid accent", err)

    def test_bad_month_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "store.json"
            self.run_cli(store, "demo")
            code, _, err = self.run_cli(
                store, "summary", "--client", "bright-smiles-dental",
                "--month", "2026-13")
            self.assertEqual(code, 1)
            self.assertIn("Invalid month", err)


if __name__ == "__main__":
    unittest.main()
