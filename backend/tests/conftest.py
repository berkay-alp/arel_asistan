"""Ortak pytest fixture'ları.

Her test kendi geçici veri dizinini (SQLite, ChromaDB, BM25) kullanır; gerçek
`.env` dosyası okunmaz, internet ve GPU gerekmez (HashingEmbedder + sahte LLM).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from app.config import Settings  # noqa: E402
from app.db.session import configure_engine, init_db  # noqa: E402
from app.indexing.embedder import HashingEmbedder  # noqa: E402
from app.services import ServiceContainer  # noqa: E402
from tests.helpers import FakeLLM, FakeReranker, build_default_site  # noqa: E402


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        llm_provider="extractive",
        reranker_enabled=False,
        scheduler_enabled=False,
        auto_crawl_on_empty=False,
        admin_token="test-token",
        admin_username="beko",
        admin_password="test-sifre",
        requests_per_second=1000.0,
        crawl_pause_every=0,
        max_retries=0,
        retry_backoff_base=0.01,
        save_raw_files=False,
        ocr_enabled=False,
        query_rewrite_enabled=False,
        log_json=False,
        rate_limit_per_minute=20,
        no_answer_threshold=0.2,
    )
    settings.ensure_dirs()
    return settings


@pytest.fixture
def db_engine(test_settings: Settings):
    engine = configure_engine(path=test_settings.sqlite_path)
    init_db()
    yield engine
    engine.dispose()


@pytest.fixture
def site():
    return build_default_site()


@pytest.fixture
def container(test_settings: Settings, db_engine, site) -> ServiceContainer:
    """Sahte bileşenlerle kurulmuş servis kabı."""
    return ServiceContainer(
        test_settings,
        embedder=HashingEmbedder(),
        llm=FakeLLM(),
        reranker=FakeReranker(),
        http_transport=site.transport,
        reranker_disabled=False,
    )
