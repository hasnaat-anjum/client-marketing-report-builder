# Client Marketing Report Builder

**White-label monthly client reports from CSV exports — free, offline, no
subscriptions.** Import Google Ads, Meta Ads, Google Analytics 4 and Google
Search Console exports, and generate a polished client report (HTML,
Markdown, JSON, CSV and a ready-to-send email summary) with
month-on-month comparison, goal tracking and rule-based insights backed by
real numbers.

Built with the Python standard library only — no dependencies, no API keys,
no accounts, your client data never leaves your machine.

## The problem it fills

Freelancers and small agencies lose hours every month screenshotting ad
platforms and pasting numbers into slides — or pay per client for reporting
tools:

- **AgencyAnalytics** starts around **$20 per client/month**.
- **DashThis** starts around **$44/month**.
- **Looker Studio** is free, but it is Google-only (Meta Ads needs a paid
  connector) and you have to build and maintain every dashboard yourself.

This tool is the missing middle: export the CSVs you already can download
for free from each platform, run one command, send the report. It
auto-detects which platform each CSV came from, de-duplicates re-imports,
and never double-counts conversions that both an ad platform and GA4
report (headline KPIs come from paid channels; sessions come from GA4).

## Who it benefits

- **Freelance marketers** who report to clients monthly and want to look
  like an agency without agency-tool pricing.
- **Small agencies** that need white-label reports (your agency name,
  client name, brand accent colour, currency) for many clients.
- **eBay/marketplace sellers and small businesses** running Google/Meta
  ads who want one honest view of spend, CPA and ROAS.
- Anyone who wants their reporting data local and private.

## Quick start (demo)

```bash
git clone https://github.com/hasnaat-anjum/client-marketing-report-builder.git
cd client-marketing-report-builder

# Load the demo client (Bright Smiles Dental, Oct + Nov 2026 data)
python3 -m report_builder demo

# Terminal dashboard with month-on-month KPIs and insights
python3 -m report_builder summary --client bright-smiles-dental --month 2026-11

# Generate HTML / Markdown / JSON / CSV / email reports into reports/
python3 -m report_builder report --client bright-smiles-dental --month 2026-11 --out reports/
```

Demo headline (November 2026, hand-checkable from `examples/*.csv`):
spend **$4,590.00** (+17.4% vs October), **172 conversions** (+28.4%),
CPA **$26.69**, revenue **$21,800.00**, ROAS **4.75x**, GA4 sessions **4,900**.

## How to use it with a real client

```bash
# 1. Add the client (white-label branding)
python3 -m report_builder client add \
  --name "Acme Dental" --agency "My Agency" \
  --accent "#0A1931" --currency USD

# 2. Import this month's and last month's CSV exports (source auto-detected;
#    re-importing the same file adds nothing — duplicates are skipped)
python3 -m report_builder import --client acme-dental \
  google-ads-nov.csv meta-ads-nov.csv ga4-nov.csv search-console-nov.csv

#    Exports with no date column? Assign them to a month:
python3 -m report_builder import --client acme-dental --month 2026-11 summary-export.csv

#    Force a source if auto-detection ever guesses wrong:
python3 -m report_builder import --client acme-dental --source meta_ads export.csv

# 3. Set goals once; every report checks them
python3 -m report_builder goals set --client acme-dental \
  --target-cpa 30 --target-roas 4 --monthly-budget 5000 --leads-goal 180
python3 -m report_builder goals show --client acme-dental

# 4. Generate the report (defaults to the latest month in the data)
python3 -m report_builder report --client acme-dental --month 2026-11 --out reports/

# 5. Or just look at the numbers
python3 -m report_builder summary --client acme-dental --month 2026-11
python3 -m report_builder client list
```

Data is stored in `data/report-builder.json` (override with the global
`--store PATH` option). Writes are atomic and keep a `.bak` backup.

## What you get

For `--month 2026-11` the report command writes five files:

| File | What it is |
|---|---|
| `acme-dental-report-2026-11.html` | Self-contained white-label report: KPI cards with MoM deltas, insights, goals, inline SVG charts, per-channel and per-campaign tables. No JavaScript, no external assets — email it as-is or print to PDF. |
| `acme-dental-report-2026-11.md` | Same report in Markdown (Notion, GitHub, docs). |
| `acme-dental-report-2026-11.json` | Full structured data for your own tooling. |
| `acme-dental-report-2026-11.csv` | Per-campaign summary + TOTAL row for spreadsheets. |
| `acme-dental-report-2026-11-email.txt` | Plain-text email draft with headline numbers and top insights — copy, paste, send. |

## Features

- **Auto-detects the source** of each CSV from its headers (Google Ads,
  Meta Ads, GA4, Search Console, or a generic fallback) using header
  aliases — `Cost`, `Amount spent` and `Spend` all work.
- **De-duplication:** re-importing the same export adds 0 rows.
- **Bad rows are skipped and counted**, never fatal; missing files and
  unknown clients give clear errors.
- **KPIs:** impressions, clicks, CTR, CPC, CPM, spend, conversions, CPA,
  revenue, ROAS, conversion rate, sessions — current month vs previous
  month, per channel and per campaign.
- **Goal tracking:** target CPA, target ROAS, monthly budget pacing
  (spend vs share of month elapsed), leads goal.
- **Rule-based insights with real numbers:** best/worst campaign by CPA,
  best ROAS, wasted spend on zero-conversion campaigns, biggest MoM
  movers, CTR/CPC changes, channel spend share, goal verdicts.
- **Money in integer cents** internally (parsed with `Decimal`) — totals
  never drift from floating-point rounding.
- **Safe HTML:** all user text is escaped; the accent colour is validated
  as `#RRGGBB` before it reaches the CSS.
- **Atomic JSON store** with a `.bak` backup of the previous version.

## Project structure

```
client-marketing-report-builder/
├── report_builder/
│   ├── cli.py           # argparse CLI: demo / client / import / goals / report / summary
│   ├── importer.py      # CSV parsing, header aliases, source detection, dedup ids
│   ├── metrics.py       # KPI aggregation, MoM comparison, goal tracking, formatting
│   ├── insights.py      # rule-based insights from real numbers
│   ├── report_html.py   # self-contained HTML + inline SVG charts
│   ├── report_text.py   # Markdown / JSON / CSV / email renderers
│   ├── store.py         # atomic JSON store, clients, branding validation
│   └── demo_data.py     # demo client + Oct/Nov 2026 sample exports
├── examples/            # sample CSVs + a generated sample report (HTML/MD/…)
├── tests/               # 122 unittest tests
└── main.py              # convenience entry point (python3 main.py demo)
```

## Technologies

- Python 3.10+ **standard library only** (`csv`, `json`, `argparse`,
  `decimal`, `html`, `hashlib`, `unittest`) — no `requirements.txt` needed.
- Inline SVG charts generated in pure Python.

## Run the tests

```bash
python3 -m unittest discover -t . -s tests -v
# Ran 122 tests ... OK
```

## Notes & limits

- Headline KPIs cover paid channels (Google Ads / Meta Ads / generic);
  GA4 and Search Console appear in the channel/campaign tables and
  sessions come from GA4, so conversions are never double-counted.
- Date columns in common formats are understood (`2026-11-01`,
  `1 Nov 2026`, `2026-11`, ranges). Ambiguous slash dates are read as
  `DD/MM/YYYY` first.
- Currency is a label for formatting; amounts are taken as exported, so
  import exports in one currency per client.

## License

MIT — see [LICENSE](LICENSE). Built by
[Hasnaat Anjum](https://github.com/hasnaat-anjum) as part of a daily
open-source project series for freelancers, sellers and marketers.
