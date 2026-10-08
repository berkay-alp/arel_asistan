"""Sohbet paylaşma: sunucudaki gerçek kayıtlardan salt okunur kopya, bağlantı ve QR kodu."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.db.models import SharedChat
from app.db.session import session_scope
from app.main import create_app
from app.utils.dates import utcnow


@pytest.fixture()
def client(container, test_settings):
    asyncio.run(container.crawl_manager.run(["mevzuat"], trigger="test"))  # kaynaklı cevap için küçük indeks
    app = create_app(test_settings, container, run_startup_tasks=False, enable_scheduler=False)
    with TestClient(app) as c:
        yield c


def _chat(client, question: str, session: str | None = None) -> dict:
    return client.post("/api/chat", json={"soru": question, "stream": False, "oturum_id": session}).json()


def test_sohbet_paylasilir_ve_salt_okunur_acilir(client):
    first = _chat(client, "Çift anadal başvuru koşulları nelerdir?")
    session = first["oturum_id"]
    shared = client.post("/api/share", json={"oturum_id": session}).json()
    assert shared["path"] == f"/paylasim/{shared['id']}" and shared["url"].endswith(shared["path"])
    assert 'xmlns="http://www.w3.org/2000/svg"' in shared["qr_svg"] and len(shared["id"]) >= 10

    body = client.get(f"/api/share/{shared['id']}").json()
    assert body["title"] == "Çift anadal başvuru koşulları nelerdir?" and body["views"] == 1
    roles = [m["role"] for m in body["messages"]]
    assert roles == ["user", "assistant"]
    answer = body["messages"][1]
    assert answer["content"] == first["cevap"] and answer["sources"] and "scores" not in answer["sources"][0]
    assert session not in str(body)  # oturum kimliği paylaşımda yok
    assert client.get(f"/api/share/{shared['id']}").json()["views"] == 2

    again = client.post("/api/share", json={"oturum_id": session}).json()
    assert again["id"] == shared["id"]  # sohbet değişmedi: aynı bağlantı
    _chat(client, "Peki Erasmus için not ortalaması kaç olmalı?", session)
    newer = client.post("/api/share", json={"oturum_id": session}).json()
    assert newer["id"] != shared["id"]  # yeni mesajla yeni kopya
    assert len(client.get(f"/api/share/{newer['id']}").json()["messages"]) == 4


def test_gecersiz_ve_suresi_dolan_paylasimlar(client):
    assert client.post("/api/share", json={"oturum_id": "olmayan-oturum-123"}).status_code == 404
    assert client.get("/api/share/yok-boyle-bir-sey").status_code == 404
    session = _chat(client, "Merhaba")["oturum_id"]
    shared = client.post("/api/share", json={"oturum_id": session}).json()
    with session_scope() as db:
        db.get(SharedChat, shared["id"]).expires_at = utcnow() - timedelta(minutes=1)
    assert client.get(f"/api/share/{shared['id']}").status_code == 404
