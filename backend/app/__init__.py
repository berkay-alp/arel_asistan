"""AREL Asistan — İstanbul Arel Üniversitesi yönetmelik ve bilgi soru-cevap asistanı (RAG).

Paket yapısı:
    api/         FastAPI router'ları (sohbet, kaynaklar, yönetim, geri bildirim)
    crawler/     Site keşfi ve nazik tarama (robots, sitemap, mevzuat.gov.tr)
    processing/  HTML/PDF metin çıkarma, OCR, temizleme ve mevzuata duyarlı parçalama
    indexing/    Embedding, ChromaDB vektör deposu, BM25 ve artımlı indeksleyici
    retrieval/   Sorgu yeniden yazma, hibrit arama, reranker ve cevap hattı
    llm/         Sağlayıcıdan bağımsız LLM katmanı ve promptlar
    scheduler/   APScheduler ile periyodik tarama işleri
    db/          SQLAlchemy modelleri ve oturum yönetimi
    utils/       Ortak yardımcılar (URL, metin, tarih, loglama, hız sınırı)
"""

__version__ = "5.0.0"  # arayüzdeki sürüm (frontend/src/version.ts) ve SURUMLER.md ile aynı tutulur
