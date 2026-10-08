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
