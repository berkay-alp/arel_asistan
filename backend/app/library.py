"""Yönetmelik kütüphanesi: belgeleri madde madde okunur hâle getirme ve metin içinde arama.

Parçalar (chunk) arama için bölünmüştür; kütüphanede okunabilirlik için yeniden birleştirilir:
    - "madde" ve "madde_parca": aynı maddenin ardışık parçaları tek bir maddede toplanır
    - "giris": yayın bilgisi (Resmî Gazete tarihi/sayısı, kabul kararı)
    - "ek": belge sonundaki ekler (formlar, tablolar) tek bölümde
    - "metin": madde yapısı olmayan belgeler (el kitabı, takvim) başlıklarına göre bölümler
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ChatMessage, Chunk
from app.llm.prompts import _body_without_header
from app.retrieval.hybrid_search import MAIN_REGULATION_RE, SCOPE_RULES
from app.utils.text import ascii_fold

LIBRARY_TYPES = ("yonetmelik", "yonerge", "prosedur", "ilke", "el_kitabi", "akademik_takvim")
PROGRAM_TAGS = ("Lisansüstü", "Tıp Fakültesi", "Hazırlık", "Uzaktan eğitim")  # SCOPE_RULES sırasıyla
SNIPPET_RADIUS = 90


def article_key(number: str) -> str:
    """"28" -> "madde-28", "Geçici 1" -> "madde-gecici-1" (arayüzdeki bağlantılarla aynı kural)."""
    return "madde-" + re.sub(r"[^a-z0-9]+", "-", ascii_fold(str(number))).strip("-")


@dataclass
class Section:
    key: str
    kind: str  # madde | giris | ek | metin
    number: str | None
    title: str
    part: str | None
    paragraphs: list[str] = field(default_factory=list)
    chunk_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"key": self.key, "kind": self.kind, "number": self.number, "title": self.title, "part": self.part,
                "text": "\n".join(self.paragraphs).strip(), "chunk_ids": self.chunk_ids}


def build_sections(chunks: list[Chunk]) -> list[Section]:
    """Sıralı parçalardan okunabilir bölümler (maddeler birleştirilmiş)."""
    sections: list[Section] = []
    used_keys: Counter[str] = Counter()

    def unique(key: str) -> str:
        used_keys[key] += 1
        return key if used_keys[key] == 1 else f"{key}-{used_keys[key]}"

    for chunk in sorted(chunks, key=lambda c: c.position):
        meta = chunk.meta or {}
        kind = meta.get("chunk_type") or "metin"
        body = _body_without_header(chunk.text).strip()
        last = sections[-1] if sections else None
        if kind in ("madde", "madde_parca") and meta.get("madde_no"):
            number = str(meta["madde_no"])
            if last and last.kind == "madde" and last.number == number:
                last.paragraphs.append(body)
                last.chunk_ids.append(chunk.id)
                continue
            sections.append(Section(unique(article_key(number)), "madde", number, meta.get("madde_basligi") or "",
                                    meta.get("bolum"), [body], [chunk.id]))
        elif kind in ("giris", "ek"):
            if last and last.kind == kind:
                last.paragraphs.append(body)
                last.chunk_ids.append(chunk.id)
                continue
            title = "Giriş" if kind == "giris" else "Ekler"
            sections.append(Section(unique(kind if kind == "giris" else "ekler"), kind, None, title, None,
                                    [body], [chunk.id]))
        else:
            heading = (meta.get("bolum") or meta.get("madde_basligi") or "").strip()
            if last and last.kind == "metin" and last.part == (heading or None):  # aynı başlığın devamı
                last.paragraphs.append(body)
                last.chunk_ids.append(chunk.id)
                continue
            index = sum(1 for s in sections if s.kind == "metin") + 1
            sections.append(Section(unique(f"bolum-{index}"), "metin", None, heading or f"Bölüm {index}",
                                    heading or None, [body], [chunk.id]))
    return sections


def program_tag(title: str) -> str | None:
    folded = ascii_fold(title)
    if MAIN_REGULATION_RE.search(folded):
        return "Ön lisans / Lisans"
    for (pattern, _), tag in zip(SCOPE_RULES, PROGRAM_TAGS, strict=False):
        if pattern.search(folded):
            return tag
    return None


def query_terms(query: str) -> list[str]:
    return [t for t in re.split(r"[^\w]+", ascii_fold(query)) if len(t) >= 2]


def _snippet(body: str, folded: str, terms: list[str]) -> str:
    """İlk eşleşmenin çevresinden alıntı (Türkçe karakterli metin ile katlanmış metin aynı uzunlukta)."""
    position = min((folded.find(t) for t in terms if folded.find(t) >= 0), default=0)
    start = max(0, position - SNIPPET_RADIUS)
    end = min(len(body), position + SNIPPET_RADIUS * 2)
    text = " ".join(body[start:end].split())
    return ("…" if start > 0 else "") + text + ("…" if end < len(body) else "")


@dataclass(frozen=True)
class Searchable:
    """Aramaya hazır bölüm: metin ve Türkçe karakterleri katlanmış kopyası (aynı uzunlukta)."""

    key: str
    number: str | None
    title: str
    text: str
    folded: str
    folded_title: str


def searchable(sections: list[Section]) -> list[Searchable]:
    out = []
    for section in sections:
        text = section.to_dict()["text"]
        folded = ascii_fold(text)
        if len(folded) != len(text):  # nadir: katlama uzunluğu değiştirdiyse alıntı konumu yine de güvenli olsun
            folded = folded[:len(text)].ljust(len(text))
        out.append(Searchable(section.key, section.number, section.title, text, folded, ascii_fold(section.title)))
    return out


def section_score(item: Searchable, terms: list[str]) -> int:
    """3: madde başlığında, 2: ifade aynen geçiyor, 1: tüm kelimeler geçiyor, 0: eşleşme yok."""
    if not all(t in item.folded or t in item.folded_title for t in terms):
        return 0
    if all(t in item.folded_title for t in terms):
        return 3
    phrase = " ".join(terms)
    return 2 if len(terms) > 1 and phrase in " ".join(item.folded.split()) else 1


def search_sections(items: list[Searchable], terms: list[str], limit: int = 3) -> tuple[int, int, list[dict]]:
    """(eşleşen bölüm sayısı, en iyi skor, en ilgili `limit` bölüm alıntılarıyla)."""
    scored = [(section_score(item, terms), i, item) for i, item in enumerate(items)]
    scored = [s for s in scored if s[0]]
    best = sorted(scored, key=lambda s: (-s[0], s[1]))[:limit]
    hits = [{"key": item.key, "number": item.number, "title": item.title,
             "snippet": _snippet(item.text, item.folded, terms)} for _, _, item in best]
    return len(scored), (best[0][0] if best else 0), hits


def cited_documents(db: Session, limit: int = 400) -> Counter[int]:
    """Son cevaplarda kaynak gösterilen belgeler (kaç cevapta geçtiği)."""
    counter: Counter[int] = Counter()
    rows = db.scalars(select(ChatMessage.sources).where(ChatMessage.role == "assistant")
                      .order_by(ChatMessage.id.desc()).limit(limit))
    for sources in rows:
        ids = {s.get("document_id") for s in (sources or []) if isinstance(s, dict) and s.get("document_id")}
        counter.update(int(i) for i in ids)
    return counter
