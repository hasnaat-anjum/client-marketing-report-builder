"""Command-line interface.

    python3 -m report_builder demo
    python3 -m report_builder client add --name "Acme Dental" --agency "My Agency"
    python3 -m report_builder client list
    python3 -m report_builder import --client acme-dental google-ads.csv
    python3 -m report_builder goals set --client acme-dental --target-cpa 30 --target-roas 4 --monthly-budget 5000 --leads-goal 180
    python3 -m report_builder goals show --client acme-dental
    python3 -m report_builder report --client acme-dental --month 2026-11 --out reports/
    python3 -m report_builder summary --client acme-dental --month 2026-11

Global option: --store PATH (default data/report-builder.json).
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from . import demo_data
from .importer import SOURCES, ImportError_, import_csv_file, money_to_cents, parse_csv_text
from .insights import generate_insights
from .metrics import (build_report_data, fmt_change, fmt_money, fmt_number,
                      fmt_roas, month_bounds, parse_month)
from .report_html import render_html
from .report_text import render_csv, render_email, render_json, render_markdown
from .store import (DEFAULT_STORE, StoreError, add_client, add_records,
                    get_client, load_store, save_store)


def _load(args) -> dict:
    return load_store(args.store)


def cmd_demo(args) -> int:
    data = _load(args)
    slug = add_client(data, **demo_data.DEMO_CLIENT)
    _, client = get_client(data, slug)
    client["goals"] = dict(demo_data.DEMO_GOALS)
    total_added = total_dupes = 0
    for filename, text in demo_data.DEMO_CSVS.items():
        result = parse_csv_text(text)
        added, dupes = add_records(client, result["records"])
        total_added += added
        total_dupes += dupes
        print(f"  {filename}: {SOURCES[result['source']]} — "
              f"{added} rows added, {dupes} duplicates skipped")
    save_store(data, args.store)
    print(f"Demo client ready: {demo_data.DEMO_CLIENT['name']} "
          f"(id: {slug}), {total_added} records imported, "
          f"{total_dupes} duplicates skipped.")
    print("Next steps:")
    print(f"  python3 -m report_builder summary --client {slug} --month 2026-11")
    print(f"  python3 -m report_builder report --client {slug} "
          "--month 2026-11 --out reports/")
    return 0


def cmd_client_add(args) -> int:
    data = _load(args)
    slug = add_client(data, name=args.name, agency=args.agency,
                      accent=args.accent, currency=args.currency)
    save_store(data, args.store)
    print(f"Client saved: {args.name} (id: {slug})")
    return 0


def cmd_client_list(args) -> int:
    data = _load(args)
    if not data["clients"]:
        print("No clients yet. Try: python3 -m report_builder demo")
        return 0
    for slug, client in sorted(data["clients"].items()):
        print(f"{slug:30s} {client['name']}  "
              f"({len(client['records'])} records, {client['currency']}, "
              f"agency: {client.get('agency') or '—'})")
    return 0


def cmd_import(args) -> int:
    data = _load(args)
    slug, client = get_client(data, args.client)
    default_date = None
    if args.month:
        year, month = parse_month(args.month)
        default_date = month_bounds(year, month)[0]
    for filename in args.files:
        result = import_csv_file(filename, source=args.source,
                                 default_date=default_date)
        added, dupes = add_records(client, result["records"])
        print(f"{filename}: detected {SOURCES[result['source']]} — "
              f"{added} rows added, {dupes} duplicates, "
              f"{result['skipped']} bad rows skipped"
              + (f" ({'; '.join(result['skip_reasons'])})"
                 if result["skip_reasons"] else ""))
    save_store(data, args.store)
    print(f"{client['name']} now has {len(client['records'])} records.")
    return 0


def cmd_goals_set(args) -> int:
    data = _load(args)
    _, client = get_client(data, args.client)
    goals = client.setdefault("goals", {})
    if args.target_cpa is not None:
        goals["target_cpa_cents"] = money_to_cents(str(args.target_cpa))
    if args.target_roas is not None:
        if args.target_roas <= 0:
            raise StoreError("--target-roas must be greater than 0.")
        goals["target_roas"] = args.target_roas
    if args.monthly_budget is not None:
        goals["monthly_budget_cents"] = money_to_cents(str(args.monthly_budget))
    if args.leads_goal is not None:
        if args.leads_goal <= 0:
            raise StoreError("--leads-goal must be greater than 0.")
        goals["leads_goal"] = args.leads_goal
    if not goals:
        raise StoreError("Nothing to set: pass at least one of --target-cpa, "
                         "--target-roas, --monthly-budget, --leads-goal.")
    save_store(data, args.store)
    print(f"Goals updated for {client['name']}.")
    return cmd_goals_show(args)


def cmd_goals_show(args) -> int:
    data = _load(args)
    _, client = get_client(data, args.client)
    goals = client.get("goals") or {}
    currency = client.get("currency", "USD")
    if not goals:
        print(f"No goals set for {client['name']} yet. Use: goals set "
              f"--client {args.client} --target-cpa 30 --target-roas 4")
        return 0
    print(f"Goals for {client['name']}:")
    if goals.get("target_cpa_cents"):
        print(f"  Target CPA:      {fmt_money(goals['target_cpa_cents'], currency)}")
    if goals.get("target_roas"):
        print(f"  Target ROAS:     {fmt_roas(goals['target_roas'])}")
    if goals.get("monthly_budget_cents"):
        print(f"  Monthly budget:  {fmt_money(goals['monthly_budget_cents'], currency)}")
    if goals.get("leads_goal"):
        print(f"  Leads goal:      {fmt_number(goals['leads_goal'])} / month")
    return 0


def _report_data(args):
    data = _load(args)
    slug, client = get_client(data, args.client)
    if args.month:
        year, month = parse_month(args.month)
    else:  # default: latest month present in the data, else current month
        months = sorted({r["date"][:7] for r in client["records"]})
        year, month = parse_month(months[-1]) if months else \
            (date.today().year, date.today().month)
    return slug, client, build_report_data(client, year, month)


def cmd_report(args) -> int:
    slug, client, report = _report_data(args)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{slug}-report-{report['month']}"
    outputs = {
        f"{stem}.html": render_html(report),
        f"{stem}.md": render_markdown(report),
        f"{stem}.json": render_json(report),
        f"{stem}.csv": render_csv(report),
        f"{stem}-email.txt": render_email(report),
    }
    for filename, content in outputs.items():
        path = out_dir / filename
        path.write_text(content, encoding="utf-8")
        print(f"Wrote {path}")
    kpis = report["kpis"]
    print(f"{client['name']} {report['month_label']}: spend "
          f"{fmt_money(kpis['spend_cents'], client['currency'])}, "
          f"{fmt_number(kpis['conversions'])} conversions, "
          f"ROAS {fmt_roas(kpis['roas'])} "
          f"({fmt_change(report['changes']['spend_cents'])} spend vs "
          f"{report['previous_month_label']}).")
    return 0


def cmd_summary(args) -> int:
    slug, client, report = _report_data(args)
    currency = client.get("currency", "USD")
    kpis, changes = report["kpis"], report["changes"]
    print(f"{client['name']} — {report['month_label']} "
          f"(vs {report['previous_month_label']})")
    rows = [("Spend", fmt_money(kpis["spend_cents"], currency), "spend_cents"),
            ("Conversions", fmt_number(kpis["conversions"]), "conversions"),
            ("CPA", fmt_money(kpis["cpa_cents"], currency), "cpa_cents"),
            ("Revenue", fmt_money(kpis["revenue_cents"], currency),
             "revenue_cents"),
            ("ROAS", fmt_roas(kpis["roas"]), "roas"),
            ("Clicks", fmt_number(kpis["clicks"]), "clicks"),
            ("Sessions", fmt_number(kpis["sessions"]), "sessions")]
    for label, value, key in rows:
        print(f"  {label:12s} {value:>14s}   {fmt_change(changes[key])}")
    print("\nInsights:")
    for text in generate_insights(report):
        print(f"  - {text}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="report_builder",
        description="Client Marketing Report Builder — white-label monthly "
                    "client reports from Google Ads / Meta Ads / GA4 / "
                    "Search Console CSV exports. Free, offline, stdlib only.")
    parser.add_argument("--store", default=str(DEFAULT_STORE),
                        help="path to the JSON store "
                             f"(default: {DEFAULT_STORE})")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("demo", help="load demo client + Oct/Nov 2026 data")
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("client", help="manage clients")
    client_sub = p.add_subparsers(dest="client_command", required=True)
    p_add = client_sub.add_parser("add", help="add or update a client")
    p_add.add_argument("--name", required=True, help="client name")
    p_add.add_argument("--agency", default="", help="your agency/freelancer name")
    p_add.add_argument("--accent", default="#0A1931",
                       help="brand accent colour, hex like #0A1931")
    p_add.add_argument("--currency", default="USD",
                       help="3-letter currency code (default USD)")
    p_add.set_defaults(func=cmd_client_add)
    p_list = client_sub.add_parser("list", help="list clients")
    p_list.set_defaults(func=cmd_client_list)

    p = sub.add_parser("import", help="import one or more CSV exports")
    p.add_argument("--client", required=True, help="client id or name")
    p.add_argument("--source", choices=sorted(SOURCES),
                   help="force the source instead of auto-detecting")
    p.add_argument("--month", help="YYYY-MM to assign rows with no date column")
    p.add_argument("files", nargs="+", help="CSV file(s) to import")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("goals", help="set or show client goals")
    goals_sub = p.add_subparsers(dest="goals_command", required=True)
    p_set = goals_sub.add_parser("set", help="set goals for a client")
    p_set.add_argument("--client", required=True)
    p_set.add_argument("--target-cpa", type=float,
                       help="target cost per conversion, e.g. 30")
    p_set.add_argument("--target-roas", type=float, help="e.g. 4")
    p_set.add_argument("--monthly-budget", type=float, help="e.g. 5000")
    p_set.add_argument("--leads-goal", type=float,
                       help="conversions/leads per month, e.g. 180")
    p_set.set_defaults(func=cmd_goals_set)
    p_show = goals_sub.add_parser("show", help="show goals for a client")
    p_show.add_argument("--client", required=True)
    p_show.set_defaults(func=cmd_goals_show)

    for name, help_text, func in (
            ("report", "generate HTML/MD/JSON/CSV/email report files",
             cmd_report),
            ("summary", "print a dashboard summary in the terminal",
             cmd_summary),
            ("dashboard", "alias for summary", cmd_summary)):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--client", required=True, help="client id or name")
        p.add_argument("--month", help="YYYY-MM (default: latest month "
                                       "in the data)")
        if name == "report":
            p.add_argument("--out", default="reports",
                           help="output directory (default: reports/)")
        p.set_defaults(func=func)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (StoreError, ImportError_, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
