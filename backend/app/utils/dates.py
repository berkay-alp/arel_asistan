"""Tarih yardımcıları: Türkçe tarih ayrıştırma ve UTC dönüşümleri.

Veritabanında tüm zamanlar *saat dilimi bilgisi olmayan UTC* olarak saklanır
(SQLite saat dilimi tutmaz); API'den ISO-8601 + `Z` biçiminde döner.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime

from app.utils.text import ascii_fold

TURKISH_MONTHS = {
    "ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5, "haziran": 6,
    "temmuz": 7, "agustos": 8, "eylul": 9, "ekim": 10, "kasim": 11, "aralik": 12,
}
MONTH_NAMES_TR = [
    "", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
]

_TR_DATE_RE = re.compile(r"(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+)\s+(\d{4})")
_NUMERIC_DATE_RE = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b")


def utcnow() -> datetime:
    """Saat dilimi bilgisi olmayan UTC 'şimdi'."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_naive_utc(value: datetime | None) -> datetime | None:
    """Saat dilimli bir zamanı saat dilimsiz UTC'ye çevirir."""
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def parse_iso(value: str | None) -> datetime | None:
    """ISO-8601 metnini (ör. '2026-10-07T13:56:01+00:00') saat dilimsiz UTC'ye çevirir."""
    if not value:
        return None
    value = value.strip()
    try:
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return datetime.fromisoformat(value)
        return to_naive_utc(datetime.fromisoformat(value))
    except ValueError:
        return None


def parse_http_date(value: str | None) -> datetime | None:
    """HTTP Last-Modified başlığını ayrıştırır."""
    if not value:
        return None
    try:
        return to_naive_utc(parsedate_to_datetime(value))
    except (TypeError, ValueError):
        return None


def parse_turkish_date(text: str | None) -> datetime | None:
    """'7 Ekim 2026' veya '07.10.2026' biçimindeki tarihi ayrıştırır."""
    if not text:
        return None
    match = _TR_DATE_RE.search(text)
    if match:
        day, month_name, year = match.groups()
        month = TURKISH_MONTHS.get(ascii_fold(month_name))
        if month:
            try:
                return datetime(int(year), month, int(day))
            except ValueError:
                return None
    match = _NUMERIC_DATE_RE.search(text)
    if match:
        day, month, year = (int(x) for x in match.groups())
        try:
            return datetime(year, month, day)
        except ValueError:
            return None
    return None


def format_tr_date(value: datetime | date | None) -> str:
    """Tarihi '7 Ekim 2026' biçiminde yazar."""
    if value is None:
        return ""
    return f"{value.day} {MONTH_NAMES_TR[value.month]} {value.year}"


def iso_z(value: datetime | None) -> str | None:
    """Saat dilimsiz UTC zamanı ISO-8601 + 'Z' biçimine çevirir."""
    if value is None:
        return None
    return value.replace(microsecond=0).isoformat() + "Z"


def months_ago(months: int, now: datetime | None = None) -> datetime:
    """Şu andan `months` ay önceki tarih (ayın günü korunarak, gerekirse kırpılarak)."""
    now = now or utcnow()
    year, month = now.year, now.month - months
    while month <= 0:
        month += 12
        year -= 1
    day = min(now.day, 28)
    return now.replace(year=year, month=month, day=day)


def academic_year_start(now: datetime | None = None) -> int:
    """İçinde bulunulan akademik yılın başlangıç yılı (Eylül'den itibaren yeni yıl)."""
    now = now or utcnow()
    return now.year if now.month >= 8 else now.year - 1
