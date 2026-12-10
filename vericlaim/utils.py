"""Small dependency-free helpers shared by agents."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path
from typing import Iterable


ISO_DATE_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
AMOUNT_RE = re.compile(
    r"(?:montant|total|amount|cost|estimate|devis|facture)[^\n:]*[:\s]+"
    r"([0-9][0-9\s.,]*)\s*(?:EUR|€|euros?)?",
    re.IGNORECASE,
)
NUMERIC_RE = re.compile(r"(\d[\d\s.,]*)")


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def slugify(value: str, max_len: int = 48) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalized).strip("-").lower()
    return (slug or "file")[:max_len].strip("-")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_iso_date(value: object) -> date | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    text = str(value).strip()
    match = ISO_DATE_RE.search(text)
    if not match:
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def parse_datetime(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        parsed_date = parse_iso_date(text)
        if parsed_date:
            return datetime.combine(parsed_date, datetime.min.time())
    return None


def parse_amount(value: object) -> float | None:
    """Parse 1 850,00 EUR / 1850.00 / 1850 EUR without locale surprises."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value)
    match = NUMERIC_RE.search(text)
    if not match:
        return None
    raw = match.group(1).replace(" ", "").replace("\u202f", "").replace("\xa0", "")
    if "," in raw and "." in raw:
        # Treat the right-most separator as the decimal separator.
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        left, _, right = raw.rpartition(",")
        raw = f"{left.replace(',', '')}.{right}" if len(right) in (1, 2) else raw.replace(",", "")
    try:
        return round(float(raw), 2)
    except ValueError:
        return None


def extract_amount(text: str) -> tuple[float | None, str | None]:
    for pattern in (
        r"Montant\s+total\s+TTC\s*[:\s]+([0-9][0-9\s.,]*)\s*(?:EUR|€)?",
        r"(?:total|amount|montant)[^\n:]*[:\s]+([0-9][0-9\s.,]*)\s*(?:EUR|€)",
        r"([0-9][0-9\s.,]*)\s*(?:EUR|€)",
    ):
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            amount = parse_amount(match.group(1))
            if amount is not None:
                return amount, match.group(0).strip()
    return None, None


def extract_iso_date(text: str) -> date | None:
    match = ISO_DATE_RE.search(text)
    return parse_iso_date(match.group(0)) if match else None


def relative_difference(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    denominator = max(abs(a), abs(b), 1.0)
    return abs(a - b) / denominator


def money(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:,.2f} EUR".replace(",", " ")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def unique_preserving_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            out.append(value)
    return out
