"""Hesaplayıcılar için yönetmelikten okunan kurallar: harf notu katsayıları, devam şartı, onur dereceleri.

Kurallar koda sabit yazılmaz; öğrencinin programına ait yönetmeliğin ilgili maddesinden (ör. Önlisans ve Lisans
Yönetmeliği Madde 28 harf notu tablosu, Madde 25 devam şartı) her istekte okunur. Yönetmelik değişip yeniden
taranınca hesaplayıcı da kendiliğinden değişir. Madde bulunamaz veya ayrıştırılamazsa yaygın değerler
"varsayılan" olarak işaretlenip kullanılır (arayüz bunu belirtir).

Üç farklı tablo biçimi desteklenir (aynı üniversitenin farklı yönetmelikleri):
    "Not Aralığı: 90-100 | Harf Notu: AA | Katsayı: 4,00"    (aralık, harf, katsayı)
    "AA 4,00 90 – 100 BA 3,50 85 – 89"                        (harf, katsayı, aralık)
    "90-100 4,00 AA 80-89 3,50 BA"                            (aralık, katsayı, harf)
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.utils.text import ascii_fold

# Programın kurallarını içeren belge (başlık, ASCII'ye katlanmış hâliyle aranır)
PROGRAM_REGULATIONS: dict[str, re.Pattern[str]] = {
    "onlisans_lisans": re.compile(r"on ?lisans ve lisans egitim.?ogretim ve sinav yonetmeligi"),
    "lisansustu": re.compile(r"lisansustu egitim.?ogretim ve sinav yonetmeligi"),
    "tip": re.compile(r"tip fakultesi egitim.?ogretim ve sinav yonetmeligi"),
    "hazirlik": re.compile(r"hazirlik sin\w* egitim ve ogretim sinav yonergesi"),
}
DEFAULT_PROGRAM = "onlisans_lisans"

GRADE_LETTERS = ("AA", "BA", "BB", "CB", "CC", "DC", "DD", "FD", "FF")
DEFAULT_GRADES = [("AA", 4.0, 90, 100), ("BA", 3.5, 85, 89), ("BB", 3.0, 80, 84), ("CB", 2.5, 75, 79),
                  ("CC", 2.0, 70, 74), ("DC", 1.5, 60, 69), ("DD", 1.0, 50, 59), ("FD", 0.5, 40, 49),
                  ("FF", 0.0, 0, 39)]
DEFAULT_ATTENDANCE = (70, 80)  # teorik / uygulama için en az devam yüzdesi
DEFAULT_WEEKS = 14

_TOKEN_RE = re.compile(
    r"(?P<range>\b\d{1,3}\s*[-–]\s*\d{1,3}\b)"
    r"|(?P<coef>\b[0-4](?:[,.]\d{1,2})?\b)"
    r"|(?P<grade>\b(?:AA|BA|BB|CB|CC|DC|DD|FD|FF)\b)"
)
_GPA_RANGE_RE = re.compile(r"(\d[,.]\d{2})\s*[-–]\s*(\d[,.]\d{2})")
_THEORY_RE = re.compile(r"teori\w*[^%]{0,60}?%\s*(\d{2})")
_PRACTICE_RE = re.compile(r"(?:uygulam\w*|pratig\w*|pratik\w*|laboratuvar\w*)[^%]{0,60}?%\s*(\d{2})")
_SINGLE_RATE_RE = re.compile(r"%\s*(\d{2})\S*\s+devam|devam\w*[^%]{0,40}?%\s*(\d{2})")
_WORKDAYS_RE = re.compile(r"yariyil[^.]{0,60}?(\d{2,3})\s*is gunu")
_WEEKS_RE = re.compile(r"yariyil[^.]{0,60}?(\d{2})\s*hafta")
_MIN_GPA_RE = re.compile(r"\bg?no\S*\s+en az\s*(\d[,.]\d{2})")


@dataclass(frozen=True)
class RuleChunk:
    """Kuralın okunduğu parça (arayüzde "maddeyi aç" için kaynak bilgisi)."""

    chunk_id: str
    text: str
    meta: dict = field(default_factory=dict, hash=False, compare=False)


@dataclass(frozen=True)
class GradeRow:
    letter: str
    coefficient: float
    min_score: int
    max_score: int

    def to_dict(self) -> dict:
        return {"letter": self.letter, "coefficient": self.coefficient, "min": self.min_score, "max": self.max_score}


def _number(text: str) -> float:
    return float(text.replace(",", "."))


def _row(triple: list[tuple[str, str]]) -> GradeRow:
    parts = dict(triple)
    low, high = (int(x) for x in re.split(r"\s*[-–]\s*", parts["range"]))
    return GradeRow(parts["grade"], _number(parts["coef"]), min(low, high), max(low, high))


def _valid(rows: list[GradeRow]) -> bool:
    letters = [r.letter for r in rows]
    coefficients = [r.coefficient for r in rows]
    return (len(rows) >= 4 and len(set(letters)) == len(letters) and letters[0] == "AA"
            and all(0 <= c <= 4 for c in coefficients)
            and all(a > b for a, b in zip(coefficients, coefficients[1:], strict=False)))


def parse_grade_table(text: str) -> list[GradeRow]:
    """Metindeki harf notu tablosunu satırlara ayırır; tablo yoksa boş liste.

    Her satır bir aralık, bir katsayı ve bir harften oluşur; sıraları tablodan tabloya değişir. Her harften
    başlayarak (0-2 öğe geriden) ardışık üçlüler denenir, kuralları sağlayan en uzun dizi seçilir. Böylece
    tablodan önceki "(2)", "0.00 ile 4.00" gibi sayılar veya metin içinde geçen "(DD)" yanıltmaz.
    """
    tokens = [(m.lastgroup or "", m.group()) for m in _TOKEN_RE.finditer(text)]
    best: list[GradeRow] = []
    for i, (kind, _) in enumerate(tokens):
        if kind != "grade":
            continue
        for back in (0, 1, 2):
            start = i - back
            if start < 0:
                continue
            rows: list[GradeRow] = []
            for j in range(start, len(tokens) - 2, 3):
                triple = tokens[j:j + 3]
                if {k for k, _ in triple} != {"range", "coef", "grade"}:
                    break
                rows.append(_row(triple))
            if len(rows) > len(best) and _valid(rows):
                best = rows
    return best


def parse_attendance(text: str) -> tuple[int | None, int | None]:
    """(teorik derslerde en az devam %, uygulamada en az devam %); tek oran varsa ikisi de o."""
    folded = ascii_fold(text)
    theory = _THEORY_RE.search(folded)
    practice = _PRACTICE_RE.search(folded)
    if theory or practice:
        return (int(theory.group(1)) if theory else None, int(practice.group(1)) if practice else None)
    single = _SINGLE_RATE_RE.search(folded)
    if single:
        rate = int(single.group(1) or single.group(2))
        return rate, rate
    return None, None


def parse_honors(text: str) -> dict[str, tuple[float, float]]:
    """{"honor": (3.0, 3.49), "high_honor": (3.5, 4.0)} — aralıktan sonra gelen ilk "onur" ifadesine göre."""
    folded = ascii_fold(text)
    found: dict[str, tuple[float, float]] = {}
    for match in _GPA_RANGE_RE.finditer(folded):
        after = folded[match.end():match.end() + 160]
        nxt = _GPA_RANGE_RE.search(after)
        if nxt:
            after = after[:nxt.start()]
        label = re.search(r"(yuksek )?onur", after)
        if label:
            key = "high_honor" if label.group(1) else "honor"
            found.setdefault(key, (_number(match.group(1)), _number(match.group(2))))
    return found


def parse_semester_weeks(text: str) -> int | None:
    folded = ascii_fold(text)
    workdays = _WORKDAYS_RE.search(folded)
    if workdays:
        return round(int(workdays.group(1)) / 5)
    weeks = _WEEKS_RE.search(folded)
    return int(weeks.group(1)) if weeks else None


def parse_min_graduation_gpa(text: str) -> float | None:
    match = _MIN_GPA_RE.search(ascii_fold(text))
    return _number(match.group(1)) if match else None


def _heading(chunk: RuleChunk) -> str:
    return ascii_fold(str(chunk.meta.get("madde_basligi") or ""))


def _first(chunks: list[RuleChunk], heading: str, parse, *, fallback: bool = True):
    """Başlığında `heading` geçen maddelerden, sonra (fallback ise) diğer parçalardan `parse` sonucu dolu ilki."""
    titled = [c for c in chunks if heading in _heading(c)]
    rest = [c for c in chunks if c not in titled] if fallback else []
    for chunk in titled + rest:
        value = parse(chunk.text)
        if value:
            return value, chunk
    return None, None


def _attendance(text: str) -> tuple[int | None, int | None] | None:
    rates = parse_attendance(text)
    return rates if any(rates) else None


def _describes_average(text: str) -> bool:
    folded = ascii_fold(text)
    return "ortalama" in folded and "akts" in folded


def extract_rules(chunks: list[RuleChunk]) -> dict:
    """Bir yönetmeliğin parçalarından hesaplayıcı kuralları (her biri kaynağıyla)."""
    grades, grade_chunk = _first(chunks, "basari not", parse_grade_table)
    attendance, attendance_chunk = _first(chunks, "devam", _attendance)
    weeks, weeks_chunk = _first(chunks, "yil", parse_semester_weeks)
    # Onur ve mezuniyet eşikleri yalnızca kendi maddelerinden okunur (ders yükü maddesindeki "GNO en az 1,85" gibi
    # başka eşikler karışmasın)
    honors, honors_chunk = _first(chunks, "onur", parse_honors, fallback=False)
    min_gpa, gpa_chunk = _first(chunks, "mezuniyet", parse_min_graduation_gpa, fallback=False)
    _, average_chunk = _first(chunks, "ortalama", _describes_average, fallback=False)
    na_note = bool(grade_chunk) and _na_counts_as_ff(chunks, grade_chunk)

    theory, practice = attendance or (None, None)
    return {
        "grades": {
            "rows": [r.to_dict() for r in grades] if grades else None,
            "na_as_ff": na_note,
            "chunk": grade_chunk,
        },
        "attendance": {
            "theory_min_pct": theory or practice, "practice_min_pct": practice or theory, "chunk": attendance_chunk,
        },
        "semester_weeks": {"weeks": weeks, "chunk": weeks_chunk},
        "honors": {**(honors or {}), "chunk": honors_chunk},
        "graduation": {"min_gpa": min_gpa, "chunk": gpa_chunk},
        "average": {"chunk": average_chunk},
    }


def _na_counts_as_ff(chunks: list[RuleChunk], grade_chunk: RuleChunk) -> bool:
    """Harf notu maddesinde "NA ... FF gibi işlem görür" hükmü var mı (NA ortalamaya 0 olarak girer)."""
    article = grade_chunk.meta.get("madde_no")
    same_article = [c for c in chunks if article and c.meta.get("madde_no") == article] or [grade_chunk]
    return any(re.search(r"\bna\b[^.]{0,120}\bff\b[^.]{0,100}islem gorur", ascii_fold(c.text)) for c in same_article)


def find_regulation(titles: Iterable[tuple[int, str]], program: str | None) -> int | None:
    """Programın yönetmeliğinin belge kimliği."""
    pattern = PROGRAM_REGULATIONS.get(program or DEFAULT_PROGRAM, PROGRAM_REGULATIONS[DEFAULT_PROGRAM])
    for doc_id, title in titles:
        if pattern.search(ascii_fold(title)):
            return doc_id
    return None
