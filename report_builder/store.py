"""Atomic JSON store for clients, their goals and imported records.

Layout::

    {"clients": {"<slug>": {"name": ..., "agency": ..., "accent": "#0A1931",
                             "currency": "USD", "goals": {...},
                             "records": [ {...}, ... ]}}}

Writes are atomic (write temp file in the same directory, then replace)
and the previous version is kept next to the store as ``<name>.bak``.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

DEFAULT_STORE = Path("data") / "report-builder.json"
ACCENT_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class StoreError(Exception):
    """Raised for store / client problems with a user-readable message."""


def slugify(name: str) -> str:
    """'Bright Smiles Dental!' -> 'bright-smiles-dental'."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    if not slug:
        raise StoreError(f"Cannot make a client id from name: {name!r}")
    return slug


def validate_accent(accent: str) -> str:
    """Return the normalised '#RRGGBB' accent or raise StoreError."""
    accent = (accent or "").strip()
    if not ACCENT_RE.match(accent):
        raise StoreError(
            f"Invalid accent colour {accent!r}: use hex like #0A1931.")
    return accent.upper()


def empty_store() -> dict:
    return {"clients": {}}


def load_store(path: Path | str = DEFAULT_STORE) -> dict:
    """Load the store, returning an empty one if the file does not exist."""
    path = Path(path)
    if not path.exists():
        return empty_store()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StoreError(f"Could not read store {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("clients"), dict):
        raise StoreError(f"Store {path} is not a report-builder store file.")
    return data


def save_store(data: dict, path: Path | str = DEFAULT_STORE) -> Path:
    """Save atomically, keeping the previous version as ``<name>.bak``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copyfile(path, path.with_suffix(path.suffix + ".bak"))
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return path


def add_client(data: dict, name: str, agency: str = "",
               accent: str = "#0A1931", currency: str = "USD") -> str:
    """Add a client and return its slug. Re-adding updates the branding."""
    slug = slugify(name)
    accent = validate_accent(accent)
    currency = (currency or "USD").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise StoreError(f"Invalid currency {currency!r}: use a 3-letter "
                         "code like USD, EUR, GBP or PKR.")
    existing = data["clients"].get(slug)
    if existing is None:
        data["clients"][slug] = {
            "name": name.strip(), "agency": agency.strip(),
            "accent": accent, "currency": currency,
            "goals": {}, "records": [],
        }
    else:  # keep records/goals, refresh branding
        existing.update(name=name.strip(), agency=agency.strip(),
                        accent=accent, currency=currency)
    return slug


def get_client(data: dict, slug_or_name: str) -> tuple[str, dict]:
    """Look a client up by slug or display name; clear error if unknown."""
    slug = slugify(slug_or_name)
    client = data["clients"].get(slug)
    if client is None:
        known = ", ".join(sorted(data["clients"])) or "(none yet)"
        raise StoreError(f"Unknown client {slug_or_name!r}. Known clients: "
                         f"{known}. Add one with: client add --name \"...\"")
    return slug, client


def add_records(client: dict, records: list[dict]) -> tuple[int, int]:
    """Append records, skipping exact duplicates. Returns (added, dupes).

    A record's identity is its content hash (see importer.record_id), so
    re-importing the same CSV adds nothing the second time.
    """
    seen = {r["id"] for r in client["records"]}
    added = dupes = 0
    for record in records:
        if record["id"] in seen:
            dupes += 1
        else:
            seen.add(record["id"])
            client["records"].append(record)
            added += 1
    client["records"].sort(key=lambda r: (r["date"], r["source"],
                                          r["campaign"]))
    return added, dupes
