"""Zamanlayıcı testleri: işler tanımlı mı, tetikleniyor mu, çakışan tarama atlanıyor mu?"""

from __future__ import annotations

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.config import Settings
from app.scheduler.jobs import create_scheduler, jobs_info, run_crawl_job


class FakeManager:
    """CrawlManager yerine geçen, çağrıları kaydeden sahte nesne."""

    def __init__(self, running: bool = False) -> None:
        self.calls: list[tuple[list[str], str]] = []
        self._running = running

    @property
    def is_running(self) -> bool:
        return self._running

    async def run(self, groups, trigger="manual", **_kwargs):
        self.calls.append((list(groups), trigger))
        return {"status": "completed"}


@pytest.mark.asyncio
async def test_zamanlayici_isleri_tanimli_ve_duyuru_isi_tetiklenir(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path, announcements_interval_hours=1 / 3600,  # 1 saniye
                        regulations_cron_hour=3, weekly_cron_day="sun", weekly_cron_hour=4)
    manager = FakeManager()
    scheduler = create_scheduler(settings, manager)
    scheduler.start()
    try:
        info = {job["id"]: job for job in jobs_info(scheduler)}
        assert set(info) == {"duyurular", "mevzuat", "haftalik"}
        assert all(job["next_run"] for job in info.values())
        assert "03:00" in info["mevzuat"]["name"]
        await asyncio.sleep(2.5)
    finally:
        scheduler.shutdown(wait=False)
    assert (["duyuru"], "zamanlayici:duyurular") in manager.calls


@pytest.mark.asyncio
async def test_calisan_tarama_varken_zamanlanmis_is_atlanir():
    manager = FakeManager(running=True)
    await run_crawl_job(manager, ["duyuru"], "zamanlayici:duyurular")
    assert manager.calls == []


def test_cron_isleri_ayarlardaki_saat_diliminde_calisir(tmp_path):
    """Gece işi makinenin değil ayarlardaki saat diliminin 03:00'ünde çalışır (Docker konteynerinin yerel saati UTC'dir)."""
    tz = ZoneInfo("America/New_York")  # makinenin yerel saat diliminden farklı olması için
    settings = Settings(_env_file=None, data_dir=tmp_path, timezone="America/New_York",
                        regulations_cron_hour=3, regulations_cron_minute=0)
    scheduler = create_scheduler(settings, FakeManager())
    trigger = scheduler.get_job("mevzuat").trigger
    fire = trigger.get_next_fire_time(None, datetime.now(tz))
    assert (fire.astimezone(tz).hour, fire.astimezone(tz).minute) == (3, 0)


def test_yeni_siklik_ayarlari_ve_etiketler(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path)
    scheduler = create_scheduler(settings, FakeManager())
    names = {job.id: job.name for job in scheduler.get_jobs()}
    assert "her 1 saatte bir" in names["duyurular"]
    assert "03:00 ve 15:00" in names["mevzuat"]
    assert "Çar, Paz 04:00" in names["haftalik"]
    tz = ZoneInfo("Europe/Istanbul")
    trigger = scheduler.get_job("mevzuat").trigger
    first = trigger.get_next_fire_time(None, datetime(2026, 10, 8, 4, 0, tzinfo=tz))
    assert first.astimezone(tz).hour == 15  # 03:00'ten sonraki çalışma aynı gün 15:00


def test_kacirilan_taramalar_telafi_icin_bulunur(test_settings, db_engine):
    from datetime import timedelta

    from app.db.models import CrawlRun
    from app.db.session import session_scope
    from app.scheduler.jobs import overdue_groups
    from app.utils.dates import utcnow

    now = utcnow()
    with session_scope() as db:
        db.add_all([
            CrawlRun(groups=["duyuru"], trigger="zamanlayici:duyurular", status="completed",
                     started_at=now - timedelta(minutes=30)),
            CrawlRun(groups=["mevzuat", "takvim"], trigger="zamanlayici:mevzuat", status="completed",
                     started_at=now - timedelta(hours=20)),
            CrawlRun(groups=["ogrenci", "akademik"], trigger="zamanlayici:haftalik", status="completed",
                     started_at=now - timedelta(days=1)),
            # ağa çıkmayan yeniden işleme ve başarısız çalıştırma "taranmış" sayılmaz
            CrawlRun(groups=["mevzuat"], trigger="cli:yeniden-isleme", status="completed", started_at=now),
            CrawlRun(groups=["takvim"], trigger="manuel", status="failed", started_at=now),
        ])
    with session_scope() as db:
        assert overdue_groups(test_settings, db, now) == ["mevzuat", "takvim"]
