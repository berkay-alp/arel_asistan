"""Uygulama ayarları.

Tüm ayarlar ortam değişkenlerinden veya proje kökündeki `.env` dosyasından okunur
(pydantic-settings). Değişken adları büyük/küçük harfe duyarsızdır; örneğin
`LLM_PROVIDER=ollama` ayarı `settings.llm_provider` alanına karşılık gelir.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> backend/ -> proje kökü
BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent

# Sağlayıcıya göre varsayılan model adları (LLM_MODEL boşsa kullanılır).
DEFAULT_LLM_MODELS: dict[str, str] = {
    "gemini": "gemini-3.5-flash",
    "openai": "gpt-4.1-mini",
    "anthropic": "claude-haiku-5-5",
    "ollama": "qwen3.5:4b",
    "extractive": "extractive",
}

LLMProviderName = Literal["gemini", "openai", "anthropic", "ollama", "extractive"]


class Settings(BaseSettings):
    """Uygulamanın tüm yapılandırması tek bir yerde."""

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ------------------------------------------------------------------ Genel
    app_name: str = "AREL Asistan"
    environment: str = "development"
    log_level: str = "INFO"
    log_json: bool = True
    data_dir: Path = PROJECT_ROOT / "data"
    # Hugging Face model önbelleği; boşsa HF varsayılanı (~/.cache/huggingface) kullanılır.
    hf_home: Path | None = None

    # ------------------------------------------------------------------ Tarayıcı
    site_base_url: str = "https://arel.edu.tr"
    seed_url: str = "https://arel.edu.tr/universite-hakkinda-yonetmelik-ve-yonergeler/"
    announcements_url: str = "https://arel.edu.tr/duyurular/"
    calendar_url: str = "https://arel.edu.tr/akademik-takvim/"
    user_agent: str = "AREL-Asistan-Bot/1.0 (Universite bitirme projesi)"
    # Bazı devlet sitelerinin WAF'ı "bot" içeren User-Agent'lara hiç cevap vermiyor;
    # bu alan adları için yine kendini tanıtan ama "bot" kelimesi geçmeyen bir kimlik kullanılır.
    user_agent_overrides: dict[str, str] = {
        "mevzuat.gov.tr": "AREL-Asistan/1.0 (Universite bitirme projesi)",
        "resmigazete.gov.tr": "AREL-Asistan/1.0 (Universite bitirme projesi)",
    }
    request_timeout: float = 30.0
    max_retries: int = 3
    retry_backoff_base: float = 1.5
    # Alan adı başına istek hızı. Şartnamedeki üst sınır 1 istek/sn'dir; arel.edu.tr'nin güvenlik
    # duvarı uzun süreli 1 istek/sn trafiği bot olarak işaretleyebildiğinden varsayılan daha naziktir.
    requests_per_second: float = 0.5
    # Her N istekte bir mola (güvenlik duvarının zaman penceresi sınırına takılmamak için); 0 = kapalı
    crawl_pause_every: int = 40
    crawl_pause_seconds: float = 90.0
    max_concurrency: int = 2
    respect_robots: bool = True
    announcement_months: int = 6
    calendar_years: int = 2  # güncel + önceki akademik yıl
    max_download_mb: int = 50
    max_attachments_per_page: int = 10
    save_raw_files: bool = True

    # ------------------------------------------------------------------ Belge işleme
    ocr_enabled: bool = True
    ocr_lang: str = "tur"
    tesseract_cmd: str | None = None
    ocr_min_chars_per_page: int = 25
    chunking_strategy: Literal["legal", "fixed"] = "legal"
    chunk_size_tokens: int = 800
    chunk_overlap_tokens: int = 120
    article_max_tokens: int = 480  # embedding penceresine (512) sığması için

    # ------------------------------------------------------------------ Embedding
    embedding_model: str = "intfloat/multilingual-e5-large"
    embedding_device: str = "auto"  # auto | cpu | cuda
    embedding_batch_size: int = 16
    embedding_max_seq_length: int = 512
    # Boş bırakılırsa modele göre otomatik seçilir (e5 için "query: " / "passage: ").
    embedding_query_prefix: str | None = None
    embedding_passage_prefix: str | None = None

    # ------------------------------------------------------------------ Reranker
    reranker_enabled: bool = True
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    reranker_max_length: int = 512
    rerank_candidates: int = 20
    # CPU'da (GPU yoksa) cross-encoder yavaştır: daha az aday ve daha kısa girdi ile çalışılır.
    reranker_cpu_max_length: int = 384
    rerank_cpu_candidates: int = 10

    # ------------------------------------------------------------------ Arama
    vector_top_k: int = 20
    bm25_top_k: int = 20
    rrf_k: int = 60
    final_top_k: int = 5
    # En iyi reranker skoru (0-1) bu eşiğin altındaysa "bilgi bulamadım" denir.
    no_answer_threshold: float = 0.08

    # ------------------------------------------------------------------ LLM
    llm_provider: LLMProviderName = "gemini"
    llm_model: str | None = None
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1500
    llm_timeout: float = 90.0
    llm_fallback_to_extractive: bool = True
    # Varsayılan model yoğunsa/hata verirse sırayla denenecek modeller (virgülle ayrılmış)
    gemini_fallback_models: str = "gemini-3-flash-preview,gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.8-flash"
    # "Düşünme" bütçesi: 0 = kapalı (RAG cevabı için gereksiz ve yavaş); boş bırakılırsa modelin varsayılanı
    gemini_thinking_budget: int | None = 0
    google_api_key: str | None = Field(
        default=None, validation_alias=AliasChoices("GOOGLE_API_KEY", "GEMINI_API_KEY")
    )
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    anthropic_api_key: str | None = None
    ollama_base_url: str = "http://localhost:11434"
    query_rewrite_enabled: bool = True
    history_messages: int = 5

    # ------------------------------------------------------------------ Zamanlayıcı
    scheduler_enabled: bool = True
    timezone: str = "Europe/Istanbul"
    announcements_interval_hours: float = 1.0
    # Virgülle birden çok saat/gün verilebilir: "3,15" -> her gün 03:00 ve 15:00; "wed,sun" -> çarşamba ve pazar
    regulations_cron_hour: str = "3,15"
    regulations_cron_minute: int = 0
    weekly_cron_day: str = "wed,sun"
    weekly_cron_hour: int = 4
    # Bilgisayar kapalıyken kaçırılan taramalar uygulama açılınca telafi edilir
    catch_up_missed_crawls: bool = True
    auto_crawl_on_empty: bool = True

    # ------------------------------------------------------------------ API
    # Yönetim paneli girişi: kullanıcı adı + şifre. Başarılı girişte süreli, imzalı bir oturum anahtarı verilir.
    # Şifre kodda tutulmaz: .env içindeki ADMIN_PASSWORD ile verilir; boşsa panele şifreyle giriş kapalıdır.
    admin_username: str = "admin"
    admin_password: str = ""
    admin_session_hours: float = 12.0
    # Betikler/komut satırı için (Makefile, tasks.ps1): `Authorization: Bearer <ADMIN_TOKEN>`;
    # ayrıca oturum anahtarlarını imzalamakta kullanılır.
    admin_token: str = "degistir-beni"
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8080",
        "http://localhost:3000",
    ]
    rate_limit_per_minute: int = 20
    enable_test_endpoints: bool = True  # değişiklik simülasyonu uç noktası
    # Derlenmiş arayüz (frontend/dist) varsa API ile aynı adresten sunulur: Docker'sız tek adres (localhost:8000)
    serve_frontend: bool = True
    # Telefondan erişim: true ise başlatma betiği uygulamayı yerel ağa açar (0.0.0.0) ve panel QR kodu gösterir
    lan_access: bool = False
    public_port: int = 8000
    frontend_dist: Path = PROJECT_ROOT / "frontend" / "dist"

    # ------------------------------------------------------------------ Doğrulayıcılar
    @field_validator("hf_home", "tesseract_cmd", "llm_model", "embedding_query_prefix",
                     "embedding_passage_prefix", "openai_base_url", mode="before")
    @classmethod
    def _empty_to_none(cls, value):
        """Boş string'leri None'a çevirir (.env'de `ANAHTAR=` biçimi için)."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("regulations_cron_hour", "weekly_cron_day", mode="before")
    @classmethod
    def _cron_list(cls, value):
        """3 veya "3, 15" gibi değerleri APScheduler'ın beklediği "3,15" biçimine çevirir."""
        return ",".join(part.strip() for part in str(value).split(",") if part.strip())

    @field_validator("google_api_key", "openai_api_key", "anthropic_api_key", mode="before")
    @classmethod
    def _empty_key_to_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    # ------------------------------------------------------------------ Türetilmiş yollar
    @property
    def resolved_data_dir(self) -> Path:
        path = self.data_dir
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path

    @property
    def sqlite_path(self) -> Path:
        return self.resolved_data_dir / "sqlite" / "arel.db"

    @property
    def chroma_dir(self) -> Path:
        return self.resolved_data_dir / "chroma"

    @property
    def raw_dir(self) -> Path:
        return self.resolved_data_dir / "raw"

    @property
    def bm25_path(self) -> Path:
        return self.resolved_data_dir / "bm25" / "bm25_index.pkl"

    @property
    def lock_path(self) -> Path:
        return self.resolved_data_dir / "crawl.lock"

    @property
    def eval_dir(self) -> Path:
        return BACKEND_DIR / "eval"

    @property
    def eval_results_dir(self) -> Path:
        return self.eval_dir / "results"

    @property
    def effective_llm_model(self) -> str:
        """LLM_MODEL boşsa sağlayıcının varsayılan modelini döndürür."""
        return self.llm_model or DEFAULT_LLM_MODELS.get(self.llm_provider, "")

    def ensure_dirs(self) -> None:
        """Veri dizinlerini oluşturur."""
        for path in (self.sqlite_path.parent, self.chroma_dir, self.raw_dir, self.bm25_path.parent):
            path.mkdir(parents=True, exist_ok=True)

    def apply_environment(self) -> None:
        """Üçüncü parti kütüphanelerin okuduğu ortam değişkenlerini ayarlar."""
        if self.hf_home:
            hf = self.hf_home if self.hf_home.is_absolute() else PROJECT_ROOT / self.hf_home
            os.environ.setdefault("HF_HOME", str(hf))
        # ChromaDB'nin anonim telemetrisini kapat.
        os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
        # Windows'ta sembolik bağlantı uyarısını sustur.
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Ayar nesnesini bir kez oluşturup önbellekte tutar."""
    settings = Settings()
    settings.apply_environment()
    return settings
