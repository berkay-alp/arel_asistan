"""Mevzuata duyarlı parçalama (legal-aware chunking) — projenin çekirdek bileşeni.

Yönetmelik ve yönergeler "MADDE 1 –", "MADDE 12-", "Madde 5:" gibi kalıplara göre
madde madde bölünür:

  * Her chunk tek bir maddeyi içerir.
  * Chunk'ın başına belge adı, bulunduğu bölüm ("İKİNCİ BÖLÜM – Öğrenci Kabulü ile
    İlgili Esaslar") ve madde başlığı (maddenin üstündeki başlık satırı, ör.
    "Devam zorunluluğu") eklenir. Böylece bağlamından koparılan bir madde bile
    hangi belgeye ve konuya ait olduğunu taşır.
  * Embedding penceresini aşan uzun maddeler fıkra sınırlarından ((1), (2) ...)
    bölünür; her parçaya madde numarası ve başlığı tekrar eklenir.

Madde algılama sıra doğrulamalıdır: numarası bir öncekinden küçük ya da çok büyük
atlayan "MADDE N" satırları (metin içi atıflar) madde başlangıcı sayılmaz.

Madde yapısı olmayan belgelerde (sayfalar, duyurular, el kitabı) başlık ve
paragraf sınırlarına saygı gösteren özyinelemeli parçalama (LangChain
`RecursiveCharacterTextSplitter`, ~800 token, 120 token örtüşme) kullanılır.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.db.models import LEGAL_SOURCE_TYPES
from app.processing.cleaner import (
    ARTICLE_START_RE,
    BULLET_RE,
    ITEM_MARK_RE,
    PAGE_NUMBER_RE,
    PARAGRAPH_MARK_RE,
    article_number,
    is_all_caps_heading,
    is_article_start,
    is_section_heading,
    join_split_markers,
    reflow,
)
from app.utils.text import approx_token_count, ascii_fold, collapse_ws

HEADING_MARK_RE = re.compile(r"^#{1,6}\s+")
ANNEX_RE = re.compile(r"^\s*(?:EK|Ek)\s*[-–:]?\s*\d+\b(?!\s*[-–]?\s*(?:MADDE|Madde))|^\s*EKLER\s*$")
SEPARATORS = ["\n## ", "\n\n", "\n", ". ", "; ", ", ", " ", ""]
# Belge türüne göre daha küçük parça boyutu (token). Akademik takvim satırları kendi başına anlamlıdır;
# küçük parçalar hem embedding penceresine (512) sığar hem de tarih sorularında isabeti artırır.
DEFAULT_TYPE_CHUNK_SIZES = {"akademik_takvim": 300}


@dataclass
class ChunkData:
    """Üretilen bir chunk."""

    text: str
    meta: dict[str, Any]
    token_count: int


@dataclass
class ChunkerInput:
    """Parçalayıcının girdisi: belge bilgileri + sayfa metinleri."""

    title: str
    source_type: str
    url: str
    tier: int
    pages: list[tuple[int | None, str]]  # (sayfa_no, metin); HTML için tek eleman (None, metin)
    published_at: str | None = None
    updated_at: str | None = None


@dataclass
class _Line:
    page: int | None
    text: str
    heading: bool = False


@dataclass
class _Article:
    kind: str  # "" | "Geçici" | "Ek"
    number: int
    start: int
    title: str
    title_start: int
    section: str | None = None
    end: int = -1

    @property
    def label(self) -> str:
        return f"{self.kind} Madde {self.number}".strip()

    @property
    def number_text(self) -> str:
        return f"{self.kind} {self.number}".strip()


@dataclass
class _Group:
    page: int | None
    lines: list[str] = field(default_factory=list)


def _plain(text: str) -> str:
    return HEADING_MARK_RE.sub("", text).strip()


def _norm_kind(raw: str | None) -> str:
    if not raw:
        return ""
    raw = raw.strip().upper().replace("İ", "I")
    return "Geçici" if raw.startswith("GE") else "Ek"


def _is_title_candidate(text: str) -> bool:
    s = _plain(text)
    if not s or len(s) > 100 or len(s.split()) > 14:
        return False
    if not any(c.isalpha() for c in s):
        return False
    if s.endswith((".", ";", ",", ":")):
        return False
    if (is_article_start(s) or is_section_heading(s) or PARAGRAPH_MARK_RE.match(s)
            or ITEM_MARK_RE.match(s) or BULLET_RE.match(s) or PAGE_NUMBER_RE.match(s)):
        return False
    return True


class LegalChunker:
    """Madde bazlı (veya sabit boyutlu) parçalayıcı."""

    def __init__(
        self,
        token_counter: Callable[[str], int] = approx_token_count,
        chunk_size: int = 800,
        chunk_overlap: int = 120,
        article_max_tokens: int = 480,
        strategy: str = "legal",
        type_chunk_sizes: dict[str, int] | None = None,
    ) -> None:
        self.count = token_counter
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.article_max_tokens = article_max_tokens
        self.strategy = strategy
        # Sabit boyutlu (karşılaştırma) stratejisinde tüm belgeler aynı boyutla bölünür.
        self.type_chunk_sizes = {} if strategy == "fixed" else (
            DEFAULT_TYPE_CHUNK_SIZES if type_chunk_sizes is None else type_chunk_sizes)
        self._splitters: dict[int, RecursiveCharacterTextSplitter] = {}
        self._splitter = self._splitter_for(chunk_size)

    def _splitter_for(self, size: int) -> RecursiveCharacterTextSplitter:
        if size not in self._splitters:
            overlap = min(self.chunk_overlap, size // 5) if size < self.chunk_size else self.chunk_overlap
            self._splitters[size] = RecursiveCharacterTextSplitter(
                chunk_size=size,
                chunk_overlap=overlap,
                length_function=self.count,
                separators=SEPARATORS,
                keep_separator="end",
                add_start_index=True,
                strip_whitespace=True,
            )
        return self._splitters[size]

    # ------------------------------------------------------------------ genel akış
    def chunk(self, doc: ChunkerInput) -> list[ChunkData]:
        lines = self._prepare_lines(doc.pages)
        chunks: list[ChunkData] = []
        if self.strategy == "legal":
            candidates = self._find_article_candidates(lines)
            min_articles = 2 if doc.source_type in LEGAL_SOURCE_TYPES else 5
            if len(candidates) >= min_articles:
                chunks = self._chunk_legal(doc, lines, candidates)
        if not chunks:
            chunks = self._chunk_recursive(doc, lines, chunk_type="metin")
        for index, chunk in enumerate(chunks):
            chunk.meta["chunk_index"] = index
        return chunks

    def _prepare_lines(self, pages: list[tuple[int | None, str]]) -> list[_Line]:
        lines: list[_Line] = []
        for page_no, text in pages:
            raw_lines = join_split_markers((text or "").split("\n"))
            for raw in raw_lines:
                stripped = raw.strip()
                is_heading = bool(HEADING_MARK_RE.match(stripped))
                lines.append(_Line(page_no, stripped, is_heading))
            lines.append(_Line(page_no, ""))
        return lines

    # ------------------------------------------------------------------ madde algılama
    def _find_article_candidates(self, lines: list[_Line]) -> list[tuple[int, str, int]]:
        candidates: list[tuple[int, str, int]] = []
        last: dict[str, int] = {"": 0, "Geçici": 0, "Ek": 0}
        for index, line in enumerate(lines):
            match = ARTICLE_START_RE.match(_plain(line.text))
            if not match:
                continue
            kind = _norm_kind(match.group("kind"))
            number = article_number(match)
            previous = last[kind]
            if number <= previous:
                continue  # geri atıf veya tekrar
            if previous and number > previous + 6:
                continue  # büyük atlama: büyük olasılıkla metin içi atıf
            candidates.append((index, kind, number))
            last[kind] = number
        return candidates

    def _find_sections(self, lines: list[_Line]) -> dict[int, tuple[str, int | None]]:
        """Bölüm başlıkları: satır no -> (bölüm metni, bölüm adı satırı)."""
        sections: dict[int, tuple[str, int | None]] = {}

        def next_nonempty(start: int) -> int | None:
            for j in range(start, min(start + 4, len(lines))):
                if lines[j].text.strip():
                    return j
            return None

        for index, line in enumerate(lines):
            text = _plain(line.text)
            if not is_section_heading(text):
                continue
            heading = collapse_ws(text)
            name_idx = None
            j = next_nonempty(index + 1)
            if j is not None:
                candidate = _plain(lines[j].text)
                if not is_article_start(candidate) and len(candidate) <= 100 and not is_section_heading(candidate):
                    k = next_nonempty(j + 1)
                    # j'den sonra hemen madde geliyorsa j madde başlığıdır, bölüm adı değil.
                    if k is None or not is_article_start(_plain(lines[k].text)):
                        name_idx = j
                        if len(heading.split()) <= 3:
                            heading = f"{heading} – {collapse_ws(candidate)}"
            sections[index] = (heading, name_idx)
        return sections

    def _lookback_title(self, lines: list[_Line], article_idx: int, blocked: set[int]) -> tuple[str, int]:
        j = article_idx - 1
        while j >= 0 and not lines[j].text.strip():
            j -= 1
        if j < 0 or j in blocked or not _is_title_candidate(lines[j].text):
            return "", article_idx
        first = _plain(lines[j].text)
        if first[0].isupper() or first[0].isdigit():
            return collapse_ws(first), j
        # Küçük harfle başlıyorsa iki satıra bölünmüş bir başlığın devamıdır.
        k = j - 1
        if k >= 0 and k not in blocked and _is_title_candidate(lines[k].text):
            second = _plain(lines[k].text)
            if second[0].isupper():
                return collapse_ws(f"{second} {first}"), k
        return "", article_idx

    # ------------------------------------------------------------------ madde bazlı parçalama
    def _chunk_legal(self, doc: ChunkerInput, lines: list[_Line], candidates: list[tuple[int, str, int]]) -> list[ChunkData]:
        sections = self._find_sections(lines)
        section_lines = set(sections) | {name for _, name in sections.values() if name is not None}
        articles: list[_Article] = []
        for index, kind, number in candidates:
            title, title_start = self._lookback_title(lines, index, section_lines)
            articles.append(_Article(kind, number, index, title, title_start))

        section_starts = sorted(sections)
        for i, article in enumerate(articles):
            if i + 1 < len(articles):
                end = articles[i + 1].title_start
            else:
                end = self._last_article_end(lines, article)
            between = [s for s in section_starts if article.start < s < end]
            article.end = min(between) if between else end
            preceding = [s for s in section_starts if s < article.start]
            article.section = sections[preceding[-1]][0] if preceding else None

        chunks: list[ChunkData] = []
        # Giriş (ilk maddeden önceki metin: belge adı, kabul tarihi vb.)
        preamble_end = articles[0].title_start
        before = [s for s in section_starts if s < preamble_end]
        if before:
            preamble_end = min(before)
        preamble = [l for l in lines[:preamble_end] if l.text.strip()]
        # Yalnızca belge adını ("T.C. ... YÖNETMELİĞİ") tekrarlayan girişler atlanır.
        title_key = re.sub(r"[^a-z0-9]", "", ascii_fold(doc.title))
        informative = [
            l for l in preamble
            if (key := re.sub(r"[^a-z0-9]", "", ascii_fold(_plain(l.text))))
            and key not in title_key and key not in ("tc", "istanbularelüniversitesi", "istanbularelüniversites")
            and not title_key.endswith(key)
        ]
        if informative and self.count(" ".join(l.text for l in informative)) >= 15:
            chunks.extend(self._chunk_recursive(doc, preamble, chunk_type="giris"))

        for article in articles:
            chunks.extend(self._article_chunks(doc, lines, article))

        # Ekler (son maddeden sonra)
        trailing = [l for idx, l in enumerate(lines[articles[-1].end:], start=articles[-1].end)
                    if l.text.strip() and idx not in section_lines]
        if trailing and self.count(" ".join(l.text for l in trailing)) >= 20:
            chunks.extend(self._chunk_recursive(doc, trailing, chunk_type="ek", section="Ekler"))
        return chunks

    @staticmethod
    def _last_article_end(lines: list[_Line], article: _Article) -> int:
        """Son maddenin bittiği yer: 'EK-1' başlığı ya da madde devamı olmayan yeni bir sayfa.

        Yönergelerin sonunda çoğu zaman başlıksız dilekçe/form sayfaları bulunur; bunlar
        son maddeye ("Yürütme") eklenmemeli.
        """
        start_page = lines[article.start].page
        for j in range(article.start + 1, len(lines)):
            text = _plain(lines[j].text)
            if not text:
                continue
            if ANNEX_RE.match(text):
                return j
            if lines[j].page is not None and start_page is not None and lines[j].page != start_page:
                continuation = (PARAGRAPH_MARK_RE.match(text) or ITEM_MARK_RE.match(text)
                                or text[0].islower() or BULLET_RE.match(text))
                if not continuation:
                    return j
                start_page = lines[j].page
        return len(lines)

    def _header(self, doc: ChunkerInput, section: str | None, article_line: str | None) -> str:
        parts = [doc.title]
        if section:
            parts.append(section)
        if article_line:
            parts.append(article_line)
        return "\n".join(p for p in parts if p)

    def _meta(self, doc: ChunkerInput, **extra: Any) -> dict[str, Any]:
        meta = {
            "belge_adi": doc.title,
            "belge_turu": doc.source_type,
            "url": doc.url,
            "katman": doc.tier,
            "madde_no": None,
            "madde_basligi": None,
            "bolum": None,
            "sayfa_no": None,
            "yayin_tarihi": doc.published_at,
            "son_guncelleme": doc.updated_at,
            "chunk_type": "metin",
            "parca": None,
        }
        meta.update(extra)
        return meta

    def _article_chunks(self, doc: ChunkerInput, lines: list[_Line], article: _Article) -> list[ChunkData]:
        body_lines = [l for l in lines[article.start:article.end]]
        # Fıkra grupları (her grup bir fıkra; sayfa numarası korunur)
        groups: list[_Group] = []
        for line in body_lines:
            text = _plain(line.text)
            if not groups or (PARAGRAPH_MARK_RE.match(text) and groups[-1].lines):
                groups.append(_Group(page=line.page))
            groups[-1].lines.append(text)
        group_texts = [(g.page, reflow("\n".join(g.lines))) for g in groups]
        group_texts = [(p, t) for p, t in group_texts if t]
        if not group_texts:
            return []

        title_line = f"{article.label} – {article.title}" if article.title else article.label
        header = self._header(doc, article.section, title_line)
        body = "\n".join(t for _, t in group_texts)
        full = f"{header}\n\n{body}"
        base_meta = dict(madde_no=article.number_text, madde_basligi=article.title or None,
                         bolum=article.section, sayfa_no=group_texts[0][0], chunk_type="madde")
        total = self.count(full)
        if total <= self.article_max_tokens:
            return [ChunkData(full, self._meta(doc, **base_meta), total)]

        # Uzun madde: fıkra sınırlarından böl.
        budget = max(self.article_max_tokens - self.count(header) - 16, 64)
        parts: list[tuple[int | None, str]] = []
        current: list[str] = []
        current_page: int | None = None
        for page, text in group_texts:
            pieces = [text]
            if self.count(text) > budget:
                pieces = self._split_text(text, budget)
            for piece in pieces:
                candidate = "\n".join(current + [piece])
                if current and self.count(candidate) > budget:
                    parts.append((current_page, "\n".join(current)))
                    current, current_page = [piece], page
                else:
                    if not current:
                        current_page = page
                    current.append(piece)
        if current:
            parts.append((current_page, "\n".join(current)))

        chunks: list[ChunkData] = []
        for k, (page, text) in enumerate(parts, start=1):
            part_header = self._header(doc, article.section, f"{title_line} (parça {k}/{len(parts)})")
            chunk_text = f"{part_header}\n\n{text}"
            meta = self._meta(doc, **{**base_meta, "sayfa_no": page, "chunk_type": "madde_parca",
                                      "parca": f"{k}/{len(parts)}"})
            chunks.append(ChunkData(chunk_text, meta, self.count(chunk_text)))
        return chunks

    def _split_text(self, text: str, budget: int) -> list[str]:
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=budget, chunk_overlap=min(self.chunk_overlap, budget // 4),
            length_function=self.count, separators=SEPARATORS[1:], keep_separator="end",
        )
        return [p for p in splitter.split_text(text) if p.strip()]

    # ------------------------------------------------------------------ özyinelemeli parçalama
    def _chunk_recursive(self, doc: ChunkerInput, lines: list[_Line], chunk_type: str,
                         section: str | None = None) -> list[ChunkData]:
        # Sayfa bazında yeniden akıt, karakter ofsetlerinden sayfa numarasını takip et.
        page_offsets: list[int] = []
        page_numbers: list[int | None] = []
        headings: list[tuple[int, str]] = []
        full = ""
        unset = object()
        current_page: object = unset
        buffer: list[str] = []

        def flush() -> None:
            nonlocal full, buffer
            if not buffer:
                return
            block = reflow("\n".join(buffer))
            if block:
                page_offsets.append(len(full))
                page_numbers.append(None if current_page is unset else current_page)  # type: ignore[arg-type]
                # başlıkları (## veya büyük harfli satırlar) ofsetleriyle kaydet
                offset = len(full)
                for line in block.split("\n"):
                    plain = _plain(line)
                    if plain and (HEADING_MARK_RE.match(line) or is_all_caps_heading(plain)) and len(plain) <= 90:
                        headings.append((offset, plain))
                    offset += len(line) + 1
                full += block + "\n\n"
            buffer = []

        for line in lines:
            if line.page != current_page:
                flush()
                current_page = line.page
            text = line.text
            if line.heading:
                text = "## " + _plain(text)
            buffer.append(text)
        flush()
        if not full.strip():
            return []

        size = self.type_chunk_sizes.get(doc.source_type, self.chunk_size)
        documents = self._splitter_for(size).create_documents([full])
        heading_offsets = [o for o, _ in headings]
        chunks: list[ChunkData] = []
        total = len(documents)
        for k, piece in enumerate(documents, start=1):
            start = piece.metadata.get("start_index", 0) or 0
            idx = bisect.bisect_right(page_offsets, start) - 1
            page = page_numbers[idx] if idx >= 0 else None
            h_idx = bisect.bisect_right(heading_offsets, start) - 1
            heading = section or (headings[h_idx][1] if h_idx >= 0 else None)
            if heading and collapse_ws(heading).lower() == collapse_ws(doc.title).lower():
                heading = None
            content = "\n".join(_plain(l) if HEADING_MARK_RE.match(l) else l for l in piece.page_content.split("\n"))
            header = self._header(doc, heading, None)
            chunk_text = f"{header}\n\n{content.strip()}"
            meta = self._meta(doc, bolum=heading, sayfa_no=page, chunk_type=chunk_type,
                              parca=f"{k}/{total}" if total > 1 else None)
            chunks.append(ChunkData(chunk_text, meta, self.count(chunk_text)))
        return chunks
