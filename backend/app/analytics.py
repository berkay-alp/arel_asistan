"""Yönetim paneli için kullanım istatistikleri ve cevaplanamayan sorular.

Kaynak: sohbet mesajları (`chat_messages`) ve geri bildirimler (`feedback`). Bir kullanıcı sorusu, aynı oturumda
kendisinden sonra kaydedilen asistan mesajıyla eşleştirilir (soru önce, cevap sonra kaydedilir).
"""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ChatMessage, Feedback
from app.security import detect_injection
from app.utils.text import ascii_fold

LOCAL_TZ = ZoneInfo("Europe/Istanbul")
NOT_ANSWERED_PROVIDERS = {"esik"}  # eşik kapısı: "bilgi bulamadım"
BLOCKED_PROVIDER = "koruma"  # güvenlik filtresinin engellediği istem enjeksiyonu denemeleri
NOT_FOUND_MARKERS = ("bilgi bulamadim", "couldn't find information")

# (konu, ASCII'ye katlanmış soruda aranan desen) — ilk eşleşen konu sayılır
TOPICS: list[tuple[str, re.Pattern[str]]] = [
    ("Devam / devamsızlık", re.compile(r"devam|devamsiz|attendance|absence")),
    ("Sınavlar ve bütünleme", re.compile(r"sinav|butunleme|\bbut\b|vize|final|mazeret|exam")),
    ("Yaz okulu", re.compile(r"yaz okul|yaz ogretim|summer")),
    ("Çift anadal / yandal", re.compile(r"cift ana ?dal|\bcap\b|yandal|double major|minor")),
    ("Yatay / dikey geçiş", re.compile(r"yatay|dikey|gecis|transfer")),
    ("Kayıt dondurma / ilişik", re.compile(r"dondur|ilisik|kayit sil|azami")),
    ("Notlar ve ortalama", re.compile(r"\bnot\b|notu|notlar|ortalama|gano|agno|\bgno\b|harf|transkript|onur|gpa|grade")),
    ("Kayıt ve ders seçimi", re.compile(r"kayit|ders ekle|ders birak|ders sec|kredi|akts|ders yuku|registration")),
    ("Mezuniyet ve diploma", re.compile(r"mezun|diploma|graduat")),
    ("Erasmus ve değişim", re.compile(r"erasmus|degisim|farabi|mevlana|exchange")),
    ("Burs ve ücretler", re.compile(r"burs|ucret|harc|odeme|indirim|scholarship|tuition|fee")),
    ("Tarihler / akademik takvim", re.compile(r"ne zaman|tarih|takvim|basla|bitis|son gun|deadline|when")),
    ("Staj", re.compile(r"staj|internship")),
    ("Hazırlık / yabancı dil", re.compile(r"hazirlik|ingilizce|yabanci dil|muafiyet|english")),
]
OTHER_TOPIC = "Diğer"


def topic_of(question: str) -> str:
    folded = ascii_fold(question)
    return next((name for name, pattern in TOPICS if pattern.search(folded)), OTHER_TOPIC)


def _normalize(question: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", ascii_fold(question)).split())


def _local_day(value: datetime) -> str:
    return value.replace(tzinfo=ZoneInfo("UTC")).astimezone(LOCAL_TZ).date().isoformat()


def _pairs(db: Session, since: datetime) -> list[tuple[ChatMessage, ChatMessage | None]]:
    """(kullanıcı sorusu, ona verilen asistan cevabı) çiftleri."""
    rows = db.scalars(select(ChatMessage).where(ChatMessage.created_at >= since)
                      .order_by(ChatMessage.session_id, ChatMessage.id)).all()
    pairs: list[tuple[ChatMessage, ChatMessage | None]] = []
    pending: dict[str, ChatMessage] = {}
    for row in rows:
        if row.role == "user":
            if row.session_id in pending:
                pairs.append((pending.pop(row.session_id), None))
            pending[row.session_id] = row
        elif row.session_id in pending:
            pairs.append((pending.pop(row.session_id), row))
    pairs.extend((question, None) for question in pending.values())
    return pairs


def _not_answered(answer: ChatMessage | None) -> bool:
    if answer is None:
        return False
    if answer.llm_provider in NOT_ANSWERED_PROVIDERS:
        return True
    text = ascii_fold(answer.content[:300])
    return answer.llm_provider != "sohbet" and any(marker in text for marker in NOT_FOUND_MARKERS)


def usage_insights(db: Session, days: int = 14, now: datetime | None = None) -> dict:
    now = now or datetime.utcnow()
    since = now - timedelta(days=days)
    pairs = _pairs(db, since)
    feedback = db.scalars(select(Feedback).where(Feedback.created_at >= since)).all()

    day_keys = [(now - timedelta(days=offset)).replace(tzinfo=ZoneInfo("UTC")).astimezone(LOCAL_TZ).date().isoformat()
                for offset in range(days - 1, -1, -1)]
    daily = {key: {"date": key, "questions": 0, "answered": 0, "not_answered": 0, "smalltalk": 0} for key in day_keys}
    topics: Counter[str] = Counter()
    latencies: list[int] = []
    providers: Counter[str] = Counter()
    sessions: set[str] = set()
    blocked = 0
    for question, answer in pairs:
        provider = answer.llm_provider if answer else None
        if provider == BLOCKED_PROVIDER:  # güvenlik filtresi: soru sayılmaz, ayrıca raporlanır
            blocked += 1
            continue
        bucket = daily.get(_local_day(question.created_at))
        sessions.add(question.session_id)
        if bucket is not None:
            bucket["questions"] += 1
            if provider == "sohbet":
                bucket["smalltalk"] += 1
            elif _not_answered(answer):
                bucket["not_answered"] += 1
            elif answer is not None:
                bucket["answered"] += 1
        if provider and provider != "sohbet":
            topics[topic_of(question.content)] += 1
            providers[provider.split(":")[0]] += 1
            if answer and answer.latency_ms:
                latencies.append(answer.latency_ms)

    real = [(q, a) for q, a in pairs if not (a and a.llm_provider in ("sohbet", BLOCKED_PROVIDER))]
    not_answered = sum(1 for _, a in real if _not_answered(a))
    up = sum(1 for f in feedback if f.rating == 1)
    down = sum(1 for f in feedback if f.rating == -1)
    return {
        "days": days,
        "totals": {
            "questions": len(pairs) - blocked, "university_questions": len(real), "sessions": len(sessions),
            "blocked": blocked,
            "not_answered": not_answered,
            "not_answered_rate": round(not_answered / len(real), 4) if real else None,
            "feedback_up": up, "feedback_down": down,
            "satisfaction": round(up / (up + down), 4) if up + down else None,
            "median_latency_ms": int(statistics.median(latencies)) if latencies else None,
        },
        "daily": list(daily.values()),
        # "Diğer" bilgi taşımadığı için sayısı ne olursa olsun listenin sonunda
        "topics": [{"topic": name, "count": count}
                   for name, count in sorted(topics.items(), key=lambda kv: (kv[0] == OTHER_TOPIC, -kv[1]))],
        "providers": dict(providers),
    }


def unanswered_questions(db: Session, days: int = 30, now: datetime | None = None, limit: int = 100) -> dict:
    """"Bilgi bulamadım" denen sorular (gruplanmış) ve 👎 alan cevaplar."""
    now = now or datetime.utcnow()
    since = now - timedelta(days=days)
    groups: dict[str, dict] = {}
    for question, answer in _pairs(db, since):
        if not _not_answered(answer):
            continue
        key = _normalize(question.content)
        item = groups.setdefault(key, {"question": question.content, "count": 0, "last_asked": question.created_at,
                                       "topic": topic_of(question.content), "top_score": answer.top_score})
        item["count"] += 1
        if question.created_at >= item["last_asked"]:
            item["last_asked"], item["question"] = question.created_at, question.content
    not_found = sorted(groups.values(), key=lambda g: (g["count"], g["last_asked"]), reverse=True)[:limit]

    negative = db.scalars(select(Feedback).where(Feedback.created_at >= since, Feedback.rating == -1)
                          .order_by(Feedback.id.desc()).limit(limit)).all()
    blocked = []
    for question, answer in _pairs(db, since):
        if answer is not None and answer.llm_provider == BLOCKED_PROVIDER:
            check = detect_injection(question.content)
            blocked.append({"question": question.content[:300], "created_at": question.created_at.isoformat() + "Z",
                            "category": check.category if check else "sizinti",
                            "category_label": check.label if check else "Talimat sızıntısı (cevapta)"})
    blocked.sort(key=lambda b: b["created_at"], reverse=True)
    by_topic: defaultdict[str, int] = defaultdict(int)
    for item in not_found:
        by_topic[item["topic"]] += item["count"]
    return {
        "days": days,
        "not_found": [{**g, "last_asked": g["last_asked"].isoformat() + "Z"} for g in not_found],
        "negative_feedback": [{"id": f.id, "question": f.question, "answer": (f.answer or "")[:400],
                               "comment": f.comment, "created_at": f.created_at.isoformat() + "Z"} for f in negative],
        "not_found_by_topic": dict(sorted(by_topic.items(), key=lambda kv: -kv[1])),
        "blocked": blocked[:limit],
    }
