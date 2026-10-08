"""Zamanlanmış tarama işleri.

    duyurular   her N saatte bir (varsayılan 2)             -> Katman 3
    mevzuat     her gece HH:MM (varsayılan 03:00)            -> Katman 1 + akademik takvim
    haftalik    haftada bir (varsayılan Pazar 04:00)         -> Katman 2 (öğrenci) ve Katman 4

Süreler `.env` ile değiştirilebilir. İşler `max_instances=1` ile tekilleştirilir; ayrıca
CrawlManager'ın kilidi aynı anda iki taramanın çalışmasını engeller (çakışan iş atlanır).
"""

from __future__ import annotations

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.config import Settings
from app.crawler.pipeline import CrawlAlreadyRunning, CrawlManager
from app.utils.dates import iso_z, to_naive_utc

logger = logging.getLogger(__name__)

JOB_DEFINITIONS = {
    "duyurular": (["duyuru"], "Duyurular"),
    "mevzuat": (["mevzuat", "takvim"], "Yönetmelik/yönerge + akademik takvim"),
    "haftalik": (["ogrenci", "akademik"], "Öğrenci rehber sayfaları + akademik birimler"),
}


async def run_crawl_job(manager: CrawlManager, groups: list[str], trigger: str) -> None:
    if manager.is_running:
        logger.info("zamanlanmış tarama atlandı: başka tarama çalışıyor", extra={"trigger": trigger})
        return
    try:
        await manager.run(groups, trigger=trigger)
    except CrawlAlreadyRunning as exc:
        logger.info("zamanlanmış tarama atlandı", extra={"trigger": trigger, "reason": str(exc)})


def create_scheduler(settings: Settings, manager: CrawlManager) -> AsyncIOScheduler:
    tz = settings.timezone
    scheduler = AsyncIOScheduler(timezone=tz)
    common = dict(max_instances=1, coalesce=True, misfire_grace_time=3600, replace_existing=True)
    # Tetikleyici nesneleri zamanlayıcının saat dilimini devralmaz; verilmezse makinenin yerel saat dilimi
    # kullanılır (Docker'da UTC) ve "her gün 03:00" işi İstanbul saatiyle 06:00'da çalışır.
    scheduler.add_job(
        run_crawl_job, IntervalTrigger(hours=settings.announcements_interval_hours, timezone=tz),
        args=[manager, JOB_DEFINITIONS["duyurular"][0], "zamanlayici:duyurular"],
        id="duyurular", name=f"Duyurular (her {settings.announcements_interval_hours:g} saatte bir)", **common,
    )
    scheduler.add_job(
        run_crawl_job, CronTrigger(hour=settings.regulations_cron_hour, minute=settings.regulations_cron_minute,
                                   timezone=tz),
        args=[manager, JOB_DEFINITIONS["mevzuat"][0], "zamanlayici:mevzuat"],
        id="mevzuat",
        name=f"Yönetmelik/yönerge + akademik takvim (her gün {settings.regulations_cron_hour:02d}:{settings.regulations_cron_minute:02d})",
        **common,
    )
    scheduler.add_job(
        run_crawl_job, CronTrigger(day_of_week=settings.weekly_cron_day, hour=settings.weekly_cron_hour, timezone=tz),
        args=[manager, JOB_DEFINITIONS["haftalik"][0], "zamanlayici:haftalik"],
        id="haftalik", name=f"Katman 2 ve 4 sayfaları (haftalık, {settings.weekly_cron_day} {settings.weekly_cron_hour:02d}:00)",
        **common,
    )
    return scheduler


def jobs_info(scheduler: AsyncIOScheduler | None) -> list[dict]:
    if scheduler is None:
        return []
    return [
        {"id": job.id, "name": job.name, "trigger": str(job.trigger),
         "next_run": iso_z(to_naive_utc(job.next_run_time)) if job.next_run_time else None}
        for job in scheduler.get_jobs()
    ]
