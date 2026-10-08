"""Akademik takvim tablolarından tarihli etkinlikleri çıkarır (ana ekrandaki "Yaklaşan tarihler" kartı için).

Takvim sayfalarındaki tablo satırları indekste şu biçimdedir:
    GÜZ YARIYILI: Ders Ekleme-Bırakma İşlemleri | Başlangıç Tarihi: 28 Eylül 2026 Pazartesi | Bitiş Tarihi: 09 Ekim 2026 Cuma
    Yılbaşı | 01 Ocak 2027 Cuma
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from app.utils.dates import format_tr_date, parse_turkish_date
from app.utils.text import ascii_fold, tr_lower, tr_upper

YEAR_RE = re.compile(r"(20\d{2})\s*[-–]\s*(20\d{2})")
SEMESTER_RE = re.compile(r"(YARIYIL|DÖNEM|DONEM|YAZ OKULU|MODÜL|MODUL)", re.IGNORECASE)
# Tablonun sütun başlığı olan önekler ("Akademik Faaliyet: ...") atılır
COLUMN_LABELS = ("akademik faaliyet", "faaliyet", "etkinlik", "aciklama")
ONGOING_SPAN_DAYS = 45  # bundan uzun süren etkinlik (ör. dönem boyu dersler) bitişine 14 günden az kalmadıkça gösterilmez

# Programa göre hangi takvim gösterilir (belge adında aranan ifade, ASCII'ye katlanmış)
PROGRAM_CALENDARS = {
    None: "lisans-onlisans", "onlisans_lisans": "lisans-onlisans", "lisansustu": "lisansustu",
    "hazirlik": "hazirlik", "tip": "tip fakultesi",
}


@dataclass
class CalendarEvent:
    title: str
    start: datetime
    end: datetime
    semester: str | None = None

    def to_dict(self, today: datetime) -> dict:
        ongoing = self.start.date() <= today.date() <= self.end.date()
        same_day = self.start.date() == self.end.date()
        if same_day:
            label = format_tr_date(self.start)
        elif self.start.year == self.end.year and self.start.month == self.end.month:
            label = f"{self.start.day}–{format_tr_date(self.end)}"
        else:
            label = f"{format_tr_date(self.start)} – {format_tr_date(self.end)}"
        return {
            "title": self.title, "semester": self.semester, "start": self.start.date().isoformat(),
            "end": self.end.date().isoformat(), "label": label, "ongoing": ongoing,
            "days_left": (self.start.date() - today.date()).days if not ongoing else 0,
            "days_to_end": (self.end.date() - today.date()).days,
        }


def _tidy(title: str) -> str:
    """Tamamı büyük harf başlıkları cümle düzenine çevirir ("DERSLERİN BAŞLAMASI" -> "Derslerin başlaması")."""
    title = " ".join(title.split()).strip(" :-–")
    letters = [c for c in title if c.isalpha()]
    if letters and all(c.isupper() for c in letters):
        lower = tr_lower(title)
        title = tr_upper(lower[:1]) + lower[1:]
    return title


def parse_calendar_events(texts: list[str]) -> list[CalendarEvent]:
    """Takvim chunk metinlerinden (tekrarsız) etkinlik listesi."""
    seen: set[tuple] = set()
    events: list[CalendarEvent] = []
    for text in texts:
        for line in text.splitlines():
            if "|" not in line:
                continue
            parts = [p.strip() for p in line.split("|")]
            dates = [d for d in (parse_turkish_date(p) for p in parts[1:]) if d]
            if not dates:
                continue
            title, semester = parts[0], None
            head, sep, rest = title.partition(":")
            if sep and rest.strip() and ascii_fold(head).strip() in COLUMN_LABELS:
                title = rest
            elif sep and SEMESTER_RE.search(head) and rest.strip():
                semester, title = _tidy(head), rest
            title = _tidy(title)
            if not title or len(title) > 160:
                continue
            start, end = dates[0], dates[-1]
            if end < start:
                if (start - end).days > 300 and end.month < start.month:
                    end = end.replace(year=end.year + 1)  # kaynakta yıl yazım hatası: "23 Aralık 2026 – 6 Ocak 2026"
                else:
                    start, end = end, start
            key = (ascii_fold(title), start, end)
            if key in seen:
                continue
            seen.add(key)
            events.append(CalendarEvent(title, start, end, semester))
    return events


def upcoming_events(events: list[CalendarEvent], today: datetime, limit: int = 5,
                    horizon_days: int = 90) -> list[dict]:
    """Yaklaşan son günler ve başlangıçlar: devam edenler bitiş, gelecektekiler başlangıç tarihine göre sıralanır."""
    items = []
    for event in events:
        if event.end.date() < today.date():
            continue
        ongoing = event.start.date() <= today.date()
        long_running = (event.end - event.start).days > ONGOING_SPAN_DAYS
        if ongoing and long_running and (event.end.date() - today.date()).days > 14:
            continue  # dönem boyu süren etkinlik: bilgi değeri düşük
        key_date = event.end if ongoing else event.start
        if (key_date.date() - today.date()).days > horizon_days:
            continue
        items.append((key_date, event))
    items.sort(key=lambda item: item[0])
    return [event.to_dict(today) for _, event in items[:limit]]


def calendar_year(title: str) -> int:
    match = YEAR_RE.search(title)
    return int(match.group(1)) if match else 0


def pick_calendar(documents: list[tuple[int, str, str]], program: str | None) -> tuple[int, str, str] | None:
    """(id, başlık, url) listesinden programa uygun en güncel akademik takvim belgesi."""
    needle = PROGRAM_CALENDARS.get(program, PROGRAM_CALENDARS[None])
    matches = [d for d in documents if needle in ascii_fold(d[1]) and "yaz okulu" not in ascii_fold(d[1])]
    if not matches and program:  # o programın takvimi yoksa genel takvim
        return pick_calendar(documents, None)
    return max(matches, key=lambda d: calendar_year(d[1]), default=None)
