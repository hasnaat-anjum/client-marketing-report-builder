"""CSV importer with source auto-detection via header aliases.

Supported exports: Google Ads, Meta Ads (Ads Manager), Google Analytics 4,
Google Search Console, plus a generic fallback for any CSV with recognisable
date / campaign / clicks / cost style columns.  Real exports disagree wildly
on header names ("Cost", "Amount spent", "Spend"), so every field has a list
of aliases and headers are normalised before matching.

Money is parsed with Decimal and stored as integer cents.  Bad rows are
skipped and counted, never fatal; a missing file or a file with no
recognisable columns is a clear error.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

SOURCES = {
    "google_ads": "Google Ads",
    "meta_ads": "Meta Ads",
    "ga4": "Google Analytics 4",
    "search_console": "Google Search Console",
    "generic": "Other / Generic",
}
# Sources whose spend/conversions/revenue count toward the paid headline KPIs.
# GA4 and Search Console are traffic sources: counting their conversions in
# the headline too would double-count the same leads the ad platforms report.
PAID_SOURCES = {"google_ads", "meta_ads", "generic"}


class ImportError_(Exception):
    """User-readable import problem (named to avoid shadowing ImportError)."""


# Field -> header aliases (already normalised: lowercase, no punctuation).
ALIASES: dict[str, list[str]] = {
    "date": ["date", "day", "month", "reporting starts", "start date",
             "date range"],
    "campaign": ["campaign", "campaign name", "session campaign",
                 "campaign id name"],
    "channel": ["session default channel group", "default channel group",
                "channel", "session source medium", "source medium",
                "session source"],
    "query": ["query", "top queries", "page", "landing page"],
    "impressions": ["impressions", "impr", "impressions total"],
    "clicks": ["clicks", "link clicks", "clicks all", "outbound clicks"],
    "spend": ["cost", "amount spent", "spend", "total cost", "ad spend",
              "amount spent usd", "cost usd"],
    "conversions": ["conversions", "results", "purchases", "leads",
                    "key events", "all conv", "conversions all",
                    "website purchases", "offline conversions"],
    "revenue": ["conv value", "conversion value", "purchases conversion value",
                "total revenue", "revenue", "all conv value",
                "website purchases conversion value", "purchase value"],
    "sessions": ["sessions", "session starts"],
    "position": ["position", "average position"],
}

# Header fingerprints used to detect the source. Order matters: most
# specific first.
_SIGNATURES: list[tuple[str, set[str]]] = [
    ("meta_ads", {"amount spent"}),
    ("meta_ads", {"campaign name", "link clicks"}),
    ("ga4", {"session default channel group"}),
    ("ga4", {"sessions", "key events"}),
    ("ga4", {"session campaign", "sessions"}),
    ("search_console", {"query", "position"}),
    ("search_console", {"top queries"}),
    ("google_ads", {"campaign", "cost", "impr"}),
    ("google_ads", {"campaign", "cost", "conversions"}),
    ("google_ads", {"campaign", "conv value"}),
]

_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d %b %Y", "%b %d %Y",
                 "%d-%b-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y",
                 "%Y-%m", "%b %Y", "%B %Y")
_TOTAL_WORDS = {"total", "totals", "grand total", "account total", "--"}


def normalise_header(header: str) -> str:
    """'Amount spent (USD)' -> 'amount spent usd'; 'Conv. value' -> 'conv value'."""
    text = header.strip().lower().lstrip("\ufeff")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def detect_source(headers: list[str]) -> str:
    """Detect the export source from raw CSV headers."""
    normalised = {normalise_header(h) for h in headers if h.strip()}
    for source, fingerprint in _SIGNATURES:
        if fingerprint <= normalised:
            return source
    return "generic"


def map_columns(headers: list[str]) -> dict[str, str]:
    """Map field name -> original header, using the alias table."""
    by_normalised: dict[str, str] = {}
    for header in headers:
        if header.strip():
            by_normalised.setdefault(normalise_header(header), header)
    mapping: dict[str, str] = {}
    for field, aliases in ALIASES.items():
        for alias in aliases:
            if alias in by_normalised:
                mapping[field] = by_normalised[alias]
                break
    return mapping


def parse_number(raw: str | None) -> Decimal | None:
    """Parse '1,234.56', '$1,200', '12.5%', '(300)' -> Decimal; None if blank.

    Raises ValueError on text that is not a number at all.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if text in ("", "-", "--", "—"):
        return None
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").replace(",", "").replace("%", "")
    text = re.sub(r"^[^\d.+-]+", "", text)      # currency symbols / codes
    text = re.sub(r"[^\d.]+$", "", text)
    if text in ("", ".", "-", "+"):
        raise ValueError(f"not a number: {raw!r}")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"not a number: {raw!r}") from exc
    return -value if negative else value


def money_to_cents(raw: str | None) -> int:
    """'$1,234.565' -> 123457 (integer cents, half-up via Decimal)."""
    value = parse_number(raw)
    if value is None:
        return 0
    return int((value * 100).to_integral_value(rounding="ROUND_HALF_UP"))


def parse_count(raw: str | None) -> int:
    value = parse_number(raw)
    return 0 if value is None else int(value.to_integral_value(
        rounding="ROUND_HALF_UP"))


def parse_conversions(raw: str | None) -> float:
    """Conversions may be fractional (attribution models); keep 2 decimals."""
    value = parse_number(raw)
    return 0.0 if value is None else round(float(value), 2)


def parse_date(raw: str | None) -> date | None:
    """Parse common export date formats; a bare month means its 1st day."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    # Google Ads sometimes exports ranges like "2026-11-01 - 2026-11-30";
    # take the start of the range.
    text = re.split(r"\s+-\s+", text)[0].strip().strip('"')
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def record_id(record: dict) -> str:
    """Stable content hash used for de-duplication on re-import."""
    key = "|".join(str(record[k]) for k in
                   ("date", "source", "campaign", "impressions", "clicks",
                    "spend_cents", "conversions", "revenue_cents",
                    "sessions"))
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _campaign_name(row: dict, mapping: dict[str, str], source: str) -> str:
    for field in ("campaign", "channel", "query"):
        header = mapping.get(field)
        if header and str(row.get(header) or "").strip():
            return str(row[header]).strip()
    return {"ga4": "All traffic", "search_console": "All queries"}.get(
        source, "Unnamed campaign")


def parse_csv_text(text: str, source: str | None = None,
                   default_date: date | None = None) -> dict:
    """Parse CSV text into records.

    Returns {"source", "records", "skipped", "skip_reasons"}.
    ``source`` overrides auto-detection.  ``default_date`` is used for rows
    (or whole files) with no date column, e.g. a monthly summary export.
    """
    # Some exports (Google Ads UI) prepend title/date-range lines before the
    # real header row. Drop leading lines until one contains a comma and a
    # recognisable header word.
    lines = text.lstrip("\ufeff").splitlines()
    start = 0
    known = {a for aliases in ALIASES.values() for a in aliases}
    for i, line in enumerate(lines[:10]):
        cells = [normalise_header(c) for c in next(csv.reader([line]))] \
            if line.strip() else []
        if known.intersection(cells):
            start = i
            break
    reader = csv.DictReader(io.StringIO("\n".join(lines[start:])))
    if not reader.fieldnames or not any(h and h.strip()
                                        for h in reader.fieldnames):
        raise ImportError_("CSV has no header row.")
    detected = source or detect_source(reader.fieldnames)
    if detected not in SOURCES:
        raise ImportError_(f"Unknown source {detected!r}. Choose one of: "
                           + ", ".join(SOURCES))
    mapping = map_columns(reader.fieldnames)
    if not ({"impressions", "clicks", "spend", "sessions", "conversions"}
            & set(mapping)):
        raise ImportError_(
            "No recognisable metric columns found. Headers seen: "
            + ", ".join(h for h in reader.fieldnames if h))
    if "date" not in mapping and default_date is None:
        raise ImportError_(
            "CSV has no date column. Re-run with --month YYYY-MM so the "
            "rows can be assigned to that month.")

    records, skipped, reasons = [], 0, []
    for row in reader:
        try:
            campaign = _campaign_name(row, mapping, detected)
            if campaign.strip().lower() in _TOTAL_WORDS:
                skipped += 1
                reasons.append("total row")
                continue
            row_date = (parse_date(row.get(mapping["date"]))
                        if "date" in mapping else None) or default_date
            if row_date is None:
                raise ValueError("missing/unparseable date")
            record = {
                "date": row_date.isoformat(),
                "source": detected,
                "channel": SOURCES[detected],
                "campaign": campaign,
                "impressions": parse_count(row.get(mapping.get(
                    "impressions", ""))),
                "clicks": parse_count(row.get(mapping.get("clicks", ""))),
                "spend_cents": money_to_cents(row.get(mapping.get(
                    "spend", ""))),
                "conversions": parse_conversions(row.get(mapping.get(
                    "conversions", ""))),
                "revenue_cents": money_to_cents(row.get(mapping.get(
                    "revenue", ""))),
                "sessions": parse_count(row.get(mapping.get("sessions", ""))),
            }
        except ValueError as exc:
            skipped += 1
            if len(reasons) < 5:
                reasons.append(str(exc))
            continue
        record["id"] = record_id(record)
        records.append(record)
    return {"source": detected, "records": records, "skipped": skipped,
            "skip_reasons": reasons}


def import_csv_file(path: Path | str, source: str | None = None,
                    default_date: date | None = None) -> dict:
    path = Path(path)
    if not path.exists():
        raise ImportError_(f"File not found: {path}")
    if not path.is_file():
        raise ImportError_(f"Not a file: {path}")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise ImportError_(f"Could not read {path}: {exc}") from exc
    result = parse_csv_text(text, source=source, default_date=default_date)
    result["path"] = str(path)
    return result
