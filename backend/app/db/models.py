"""SQLAlchemy ORM modelleri.

Tablolar:
    documents          Taranan her belge için metadata ve tarama durumu
    chunks             Belgelerin parçaları (metin + metadata); BM25 ve yeniden
                       indeksleme bu tablodan beslenir
    change_log         Belge ekleme / güncelleme / kaldırma geçmişi
    change_summaries   Güncellenen belgelerde madde bazlı fark ve sade dilli özet
    crawl_runs         Her tarama çalıştırmasının özeti
    chat_messages      Sohbet geçmişi (takip sorularını bağımsız hale getirmek için)
    feedback           👍/👎 geri bildirimleri
    shared_chats       Salt okunur paylaşılan sohbetler (bağlantı ve QR kodu ile)
    simulated_changes  Demo/test için içerik değişikliği simülasyonu
    app_state          Anahtar-değer durum bilgisi (ör. indeks sürümü)
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.utils.dates import utcnow


class Base(DeclarativeBase):
    """Tüm modellerin temel sınıfı."""


class SourceType(str, Enum):
    """Belge (kaynak) türleri."""

    YONETMELIK = "yonetmelik"
    YONERGE = "yonerge"
    PROSEDUR = "prosedur"
    ILKE = "ilke"
    EL_KITABI = "el_kitabi"
    SAYFA = "sayfa"
    DUYURU = "duyuru"
    AKADEMIK_TAKVIM = "akademik_takvim"


SOURCE_TYPE_LABELS = {
    "yonetmelik": "Yönetmelik",
    "yonerge": "Yönerge",
    "prosedur": "Prosedür",
    "ilke": "İlke",
    "el_kitabi": "El Kitabı",
    "sayfa": "Sayfa",
    "duyuru": "Duyuru",
    "akademik_takvim": "Akademik Takvim",
}

# Mevzuat niteliğindeki türler: madde bazlı parçalama ve kaynak önceliği için kullanılır.
LEGAL_SOURCE_TYPES = {"yonetmelik", "yonerge", "prosedur", "ilke"}


class DocStatus(str, Enum):
    AKTIF = "aktif"
    KALDIRILDI = "kaldirildi"
    HATA = "hata"


class ChangeType(str, Enum):
    EKLENDI = "eklendi"
    GUNCELLENDI = "guncellendi"
    KALDIRILDI = "kaldirildi"
    HATA = "hata"


class Document(Base):
    """Taranan bir belge (HTML sayfa, PDF veya mevzuat metni)."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    url: Mapped[str] = mapped_column(String(1000), unique=True, index=True)  # kanonik URL
    fetch_url: Mapped[str | None] = mapped_column(String(1000))  # indirme adresi (ör. mevzuat iframe)
    title: Mapped[str] = mapped_column(String(500), default="")
    source_type: Mapped[str] = mapped_column(String(32), index=True)
    tier: Mapped[int] = mapped_column(Integer, index=True)
    discovery_group: Mapped[str] = mapped_column(String(32), index=True)
    parent_url: Mapped[str | None] = mapped_column(String(1000))
    content_kind: Mapped[str | None] = mapped_column(String(16))  # html | pdf | mevzuat

    content_hash: Mapped[str | None] = mapped_column(String(64))  # temizlenmiş metnin SHA-256'sı
    raw_hash: Mapped[str | None] = mapped_column(String(64))  # indirilen ham baytların SHA-256'sı
    etag: Mapped[str | None] = mapped_column(String(255))
    last_modified: Mapped[str | None] = mapped_column(String(64))  # HTTP Last-Modified
    wp_modified: Mapped[datetime | None] = mapped_column(DateTime)  # WordPress/sitemap değişiklik zamanı
    published_at: Mapped[datetime | None] = mapped_column(DateTime)  # yayın tarihi (duyurular)

    last_crawled_at: Mapped[datetime | None] = mapped_column(DateTime)  # son kontrol
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime)  # içeriğin son indirildiği an
    last_changed_at: Mapped[datetime | None] = mapped_column(DateTime)  # içeriğin son değiştiği an
    status: Mapped[str] = mapped_column(String(16), default=DocStatus.AKTIF.value, index=True)
    error: Mapped[str | None] = mapped_column(Text)

    chunk_ids: Mapped[list] = mapped_column(JSON, default=list)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    page_count: Mapped[int | None] = mapped_column(Integer)
    extraction_method: Mapped[str | None] = mapped_column(String(32))

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Document {self.id} {self.source_type} {self.title[:40]!r}>"


class Chunk(Base):
    """Bir belgenin indekslenen parçası."""

    __tablename__ = "chunks"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    token_count: Mapped[int] = mapped_column(Integer, default=0)

    document: Mapped[Document] = relationship(back_populates="chunks")


class ChangeLog(Base):
    """Belge değişiklik geçmişi."""

    __tablename__ = "change_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int | None] = mapped_column(Integer, index=True)
    url: Mapped[str] = mapped_column(String(1000))
    title: Mapped[str] = mapped_column(String(500), default="")
    source_type: Mapped[str | None] = mapped_column(String(32))
    change_type: Mapped[str] = mapped_column(String(16), index=True)
    detail: Mapped[str | None] = mapped_column(Text)
    old_hash: Mapped[str | None] = mapped_column(String(64))
    new_hash: Mapped[str | None] = mapped_column(String(64))
    chunks_before: Mapped[int | None] = mapped_column(Integer)
    chunks_after: Mapped[int | None] = mapped_column(Integer)
    crawl_run_id: Mapped[int | None] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ChangeSummary(Base):
    """Güncellenen bir belgede neyin değiştiği: madde bazlı fark ve öğrenciler için sade dilli özet."""

    __tablename__ = "change_summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    change_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)  # change_log.id
    document_id: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(500), default="")
    source_type: Mapped[str | None] = mapped_column(String(32))
    diff: Mapped[dict] = mapped_column(JSON, default=dict)  # added / removed / modified (önce-sonra)
    summary: Mapped[str] = mapped_column(Text, default="")  # önce kural tabanlı, sonra LLM özeti
    status: Mapped[str] = mapped_column(String(16), default="bekliyor", index=True)  # bekliyor | hazir | otomatik
    model: Mapped[str | None] = mapped_column(String(100))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class CrawlRun(Base):
    """Bir tarama çalıştırmasının özeti."""

    __tablename__ = "crawl_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    groups: Mapped[list] = mapped_column(JSON, default=list)
    trigger: Mapped[str] = mapped_column(String(32), default="manual")
    status: Mapped[str] = mapped_column(String(16), default="running", index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class ChatMessage(Base):
    """Sohbet mesajı (kullanıcı veya asistan)."""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    standalone_query: Mapped[str | None] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    llm_provider: Mapped[str | None] = mapped_column(String(64))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    top_score: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Feedback(Base):
    """Kullanıcı geri bildirimi."""

    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int | None] = mapped_column(Integer, index=True)
    session_id: Mapped[str | None] = mapped_column(String(64))
    rating: Mapped[int] = mapped_column(Integer)  # +1 / -1
    comment: Mapped[str | None] = mapped_column(Text)
    question: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class SharedChat(Base):
    """Salt okunur paylaşılan sohbet: sunucudaki gerçek sohbet kayıtlarından alınmış bir kopya."""

    __tablename__ = "shared_chats"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # bağlantıdaki tahmin edilemez kimlik
    session_hash: Mapped[str] = mapped_column(String(64), index=True)  # oturum kimliğinin özeti (kimliğin kendisi değil)
    title: Mapped[str] = mapped_column(String(200), default="")
    messages: Mapped[list] = mapped_column(JSON, default=list)
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    views: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class SimulatedChange(Base):
    """Bir belgeye eklenen yapay değişiklik (artımlı güncellemeyi canlı göstermek için)."""

    __tablename__ = "simulated_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    url: Mapped[str] = mapped_column(String(1000), unique=True, index=True)
    patch_text: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AppState(Base):
    """Anahtar-değer durum deposu."""

    __tablename__ = "app_state"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict | list | str | int | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
