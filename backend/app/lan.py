"""Telefondan erişim: bilgisayarın yerel ağ adresleri ve bu adres için QR kodu.

Uygulama `LAN_ACCESS=true` ile başlatıldığında (scripts/windows/telefon-erisimi.ps1) yalnızca bu bilgisayardan değil,
aynı Wi-Fi'deki telefonlardan da açılabilir. Yönetim paneli adresi ve QR kodunu gösterir.
"""

from __future__ import annotations

import io
import ipaddress
import socket


def local_ipv4_addresses() -> list[str]:
    """Özel ağ (192.168.x.x, 10.x.x.x, 172.16-31.x.x) IPv4 adresleri; birincil adres başta."""
    found: list[str] = []
    try:  # birincil arayüz: dışarı giden bağlantının yerel adresi (paket gönderilmez)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            found.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    result: list[str] = []
    for ip in found:
        try:
            address = ipaddress.IPv4Address(ip)
        except ValueError:
            continue
        if address.is_private and not address.is_loopback and not address.is_link_local and ip not in result:
            result.append(ip)
    return result


def qr_svg(text: str) -> str | None:
    """Metin için satır içi SVG QR kodu (segno kurulu değilse None)."""
    try:
        import segno
    except ImportError:  # pragma: no cover
        return None
    # xmlns gerekli: arayüz SVG'yi <img src="data:image/svg+xml,..."> olarak gösterir (svg_inline xmlns koymaz)
    buffer = io.BytesIO()
    segno.make(text, error="m").save(buffer, kind="svg", xmldecl=False, scale=5, border=2,
                                     dark="#00326e", light="#ffffff")
    return buffer.getvalue().decode("utf-8")
