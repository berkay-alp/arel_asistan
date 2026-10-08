"""Zamanlanmış tarama işleri.

    duyurular   her N saatte bir (varsayılan 1)                       -> Katman 3
    mevzuat     her gün belirtilen saatlerde (varsayılan 03:00, 15:00) -> Katman 1 + akademik takvim
    haftalik    haftanın belirtilen günleri (varsayılan Çar, Paz 04:00) -> Katman 2 (öğrenci) ve Katman 4

Süreler `.env` ile değiştirilebilir. İşler `max_instances=1` ile tekilleştirilir; ayrıca
CrawlManager'ın kilidi aynı anda iki taramanın çalışmasını engeller (çakışan iş atlanır).

Bilgisayar kapalıyken kaçırılan işler: uygulama açıldığında son başarılı taraması aralığından eski olan
gruplar tek bir "telafi" taramasında güncellenir (`overdue_groups`).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.crawler.discovery import ALL_GROUPS
from app.crawler.pipeline import CrawlAlreadyRunning, CrawlManager
from app.db.models import CrawlRun
from app.utils.dates import iso_z, to_naive_utc, utcnow

logger = logging.getLogger(__name__)

JOB_DEFINITIONS = {
    "duyurular": (["duyuru"], "Duyurular"),
    "mevzuat": (["mevzuat", "takvim"], "Yönetmelik/yönerge + akademik takvim"),
    "haftalik": (["ogrenci", "akademik"], "Öğrenci rehber sayfaları + akademik birimler"),
}
DAY_NAMES = {"mon": "Pzt", "tue": "Sal", "wed": "Çar", "thu": "Per", "fri": "Cum", "sat": "Cmt", "sun": "Paz"}
# Telafi taramasında dikkate alınmayan çalıştırmalar (ağa çıkmayan yeniden işleme, tek belgelik simülasyon)
NOT_A_REAL_CRAWL = ("yeniden-isleme", "simulasyon")
CATCH_UP_GRACE = timedelta(minutes=15)


def _parts(value: str) -> list[str]:
    return [p.strip() for p in str(value).split(",") if p.strip()]


def _hours_label(settings: Settings) -> str:
    times = [f"{int(h):02d}:{settings.regulations_cron_minute:02d}" for h in _parts(settings.regulations_cron_hour)]
    return " ve ".join(times)


def _days_label(settings: Settings) -> str:
    return ", ".join(DAY_NAMES.get(d.lower(), d) for d in _parts(settings.weekly_cron_day))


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
        id="mevzuat", name=f"Yönetmelik/yönerge + akademik takvim (her gün {_hours_label(settings)})", **common,
    )
    scheduler.add_job(
        run_crawl_job, CronTrigger(day_of_week=settings.weekly_cron_day, hour=settings.weekly_cron_hour, timezone=tz),
        args=[manager, JOB_DEFINITIONS["haftalik"][0], "zamanlayici:haftalik"],
        id="haftalik",
        name=f"Katman 2 ve 4 sayfaları ({_days_label(settings)} {settings.weekly_cron_hour:02d}:00)",
        **common,
    )
    return scheduler


def max_ages(settings: Settings) -> dict[str, timedelta]:
    """Her grubun en fazla ne kadar eski kalabileceği (iki planlı çalışma arasındaki en uzun süre)."""
    daily_runs = max(len(_parts(settings.regulations_cron_hour)), 1)
    weekly_runs = max(len(_parts(settings.weekly_cron_day)), 1)
    regulations = timedelta(hours=24 / daily_runs)
    weekly = timedelta(days=7 / weekly_runs)
    return {"duyuru": timedelta(hours=settings.announcements_interval_hours),
            "mevzuat": regulations, "takvim": regulations, "ogrenci": weekly, "akademik": weekly}


def overdue_groups(settings: Settings, db: Session, now: datetime | None = None) -> list[str]:
    """Son gerçek taraması planlanan aralıktan eski kalmış gruplar (bilgisayar kapalıyken kaçırılanlar)."""
    now = now or utcnow()
    last: dict[str, datetime] = {}
    runs = db.scalars(select(CrawlRun).where(CrawlRun.status == "completed")
                      .order_by(CrawlRun.started_at.desc()).limit(500))
    for run in runs:
        if any(marker in (run.trigger or "") for marker in NOT_A_REAL_CRAWL):
            continue
        for group in run.groups or []:
            last.setdefault(group, run.started_at)
    ages = max_ages(settings)
    return [g for g in ALL_GROUPS if g not in last or now - last[g] > ages[g] + CATCH_UP_GRACE]


def jobs_info(scheduler: AsyncIOScheduler | None) -> list[dict]:
    if scheduler is None:
        return []
    return [
        {"id": job.id, "name": job.name, "trigger": str(job.trigger),
         "next_run": iso_z(to_naive_utc(job.next_run_time)) if job.next_run_time else None}
        for job in scheduler.get_jobs()
    ]
