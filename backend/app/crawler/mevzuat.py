"""mevzuat.gov.tr ve resmigazete.gov.tr bağlantıları.

Yönetmelikler sayfasındaki bağlantılar şu biçimdedir:

    https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=39715&MevzuatTur=8&MevzuatTertip=5

Bu sayfa yönetmelik metnini bir `<iframe>` içinde gösterir; metnin kendisi şu
adrestedir (Word'den dışa aktarılmış HTML):

    https://www.mevzuat.gov.tr/anasayfa/MevzuatFihristDetayIframe?MevzuatTur=8&MevzuatNo=39715&MevzuatTertip=5

Tarayıcı yalnızca Arel'in yönetmelik sayfasından bağlantı verilen mevzuat
belgelerini indirir; mevzuat.gov.tr'nin geri kalanı taranmaz.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from app.utils.urls import host_matches, url_host

MEVZUAT_DOMAIN = "mevzuat.gov.tr"
RESMIGAZETE_DOMAIN = "resmigazete.gov.tr"


def is_mevzuat_url(url: str) -> bool:
    return host_matches(url_host(url), MEVZUAT_DOMAIN)


def is_resmigazete_url(url: str) -> bool:
    return host_matches(url_host(url), RESMIGAZETE_DOMAIN)


def is_legislation_url(url: str) -> bool:
    """Bağlantı resmi mevzuat kaynağına mı gidiyor?"""
    return is_mevzuat_url(url) or is_resmigazete_url(url)


def mevzuat_params(url: str) -> tuple[str, str, str] | None:
    """(MevzuatNo, MevzuatTur, MevzuatTertip) üçlüsünü döndürür."""
    query = {k.lower(): v[0] for k, v in parse_qs(urlsplit(url).query).items() if v}
    number = query.get("mevzuatno")
    if not number:
        return None
    return number, query.get("mevzuattur", "8"), query.get("mevzuattertip", "5")


def mevzuat_text_url(url: str) -> str:
    """Yönetmelik metnini içeren iframe adresi (metin HTML olarak buradan alınır)."""
    params = mevzuat_params(url)
    if not params:
        return url
    number, tur, tertip = params
    return (f"https://www.mevzuat.gov.tr/anasayfa/MevzuatFihristDetayIframe"
            f"?MevzuatTur={tur}&MevzuatNo={number}&MevzuatTertip={tertip}")


def mevzuat_pdf_url(url: str) -> str | None:
    """Aynı metnin PDF sürümü (bilgi amaçlı; ETag/Last-Modified destekler)."""
    params = mevzuat_params(url)
    if not params:
        return None
    number, tur, tertip = params
    folder = {"1": "kanun", "7": "yonetmelik", "8": "yonetmelik", "9": "yonetmelik"}.get(tur, "yonetmelik")
    return f"https://www.mevzuat.gov.tr/MevzuatMetin/{folder}/{tur}.{tertip}.{number}.pdf"


def resolve_fetch_url(url: str) -> str:
    """Belgenin metninin gerçekten indirileceği adres."""
    if is_mevzuat_url(url) and mevzuat_params(url):
        return mevzuat_text_url(url)
    return url
