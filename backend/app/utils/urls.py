"""URL normalizasyonu ve tekilleştirme.

Aynı belgeye farklı yazımlarla bağlantı verilebilir:

    http://www.arel.edu.tr/akademik-takvim
    https://arel.edu.tr/akademik-takvim/
    https://arel.edu.tr/akademik-takvim/#ust?utm_source=x

Bu yazımların hepsi tek bir kanonik biçime indirgenir:

    https://arel.edu.tr/akademik-takvim/

Kurallar:
  * şema ve alan adı küçük harfe çevrilir, `www.` öneki atılır,
  * bilinen alan adlarında http -> https,
  * varsayılan portlar, `#parça` ve izleme parametreleri (utm_*, fbclid...) atılır,
  * sorgu parametreleri alfabetik sıralanır,
  * yol içindeki `//`, `.` ve `..` çözülür, yüzde kodlaması tek tipe getirilir,
  * arel.edu.tr'de (WordPress) dosya uzantısı olmayan yollara sondaki `/` eklenir
    (kalıcı bağlantı biçimi; böylece gereksiz 301 yönlendirmeleri de önlenir). Diğer
    sitelerde yol olduğu gibi bırakılır (ör. mevzuat.gov.tr/mevzuat?MevzuatNo=...).
"""

from __future__ import annotations

import posixpath
import re
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "yclid", "_ga", "mc_cid", "mc_eid", "ref",
}
# Bu alan adları (ve alt alan adları) için http bağlantılar https'e yükseltilir.
HTTPS_DOMAINS = ("arel.edu.tr", "mevzuat.gov.tr", "resmigazete.gov.tr")
# Sondaki "/" normalizasyonunun uygulandığı (WordPress) alan adları
TRAILING_SLASH_DOMAINS = ("arel.edu.tr",)
_FILE_EXT_RE = re.compile(r"\.[A-Za-z0-9]{1,5}$")
_SAFE_PATH_CHARS = "/-._~!$&'()*+,;=:@%"

DOCUMENT_EXTENSIONS = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx")
SKIP_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".ico", ".tif", ".tiff",
    ".mp4", ".mp3", ".avi", ".mov", ".wmv", ".webm", ".zip", ".rar", ".7z", ".exe",
)


def host_matches(host: str, domain: str) -> bool:
    """`host` alan adı `domain` ile aynı mı ya da onun alt alan adı mı?"""
    host = host.lower()
    return host == domain or host.endswith("." + domain)


def normalize_url(url: str, base: str | None = None) -> str:
    """URL'yi kanonik biçime getirir (tekilleştirme anahtarı ve indirme adresi)."""
    url = (url or "").strip()
    if base:
        url = urljoin(base, url)
    parts = urlsplit(url)
    scheme = (parts.scheme or "https").lower()
    host = (parts.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    if scheme == "http" and any(host_matches(host, d) for d in HTTPS_DOMAINS):
        scheme = "https"
    port = parts.port
    if port is None or (scheme, port) in (("http", 80), ("https", 443)):
        netloc = host
    else:
        netloc = f"{host}:{port}"

    path = unquote(parts.path or "/")
    path = re.sub(r"/{2,}", "/", path)
    if path not in ("", "/"):
        path = posixpath.normpath(path)  # . ve .. çözülür, sondaki / atılır
    if not path.startswith("/"):
        path = "/" + path
    last_segment = path.rsplit("/", 1)[-1]
    wordpress_host = any(host_matches(host, d) for d in TRAILING_SLASH_DOMAINS)
    if wordpress_host and path != "/" and not _FILE_EXT_RE.search(last_segment):
        path += "/"
    path = quote(path, safe=_SAFE_PATH_CHARS)

    query_items = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    query = urlencode(sorted(query_items))
    return urlunsplit((scheme, netloc, path, query, ""))


def url_host(url: str) -> str:
    """URL'nin `www.`'suz, küçük harfli alan adını döndürür."""
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def is_same_site(url: str, domain: str = "arel.edu.tr") -> bool:
    """URL ana sitenin kendisinde mi (alt alan adları hariç)?"""
    return url_host(url) == domain


def has_extension(url: str, extensions: tuple[str, ...]) -> bool:
    path = unquote(urlsplit(url).path).lower()
    return path.endswith(extensions)


def is_document_url(url: str) -> bool:
    """PDF/Office belgesi mi?"""
    return has_extension(url, DOCUMENT_EXTENSIONS)


def is_pdf_url(url: str) -> bool:
    return has_extension(url, (".pdf",))


def is_skippable_asset(url: str) -> bool:
    """Görsel, video, arşiv gibi taranmayacak dosya mı?"""
    return has_extension(url, SKIP_EXTENSIONS)


def dedupe_urls(urls: list[str]) -> list[str]:
    """Sırayı koruyarak kanonik biçime göre tekilleştirir."""
    seen: set[str] = set()
    result: list[str] = []
    for url in urls:
        key = normalize_url(url)
        if key not in seen:
            seen.add(key)
            result.append(key)
    return result


def display_url(url: str) -> str:
    """Yüzde kodlamasını çözerek okunabilir URL döndürür (arayüzde gösterim için)."""
    try:
        return unquote(url)
    except Exception:  # pragma: no cover - savunma amaçlı
        return url
