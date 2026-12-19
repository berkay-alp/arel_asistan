"""API uç noktası testleri (FastAPI TestClient, LLM ve reranker sahte)."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

ADMIN = {"Authorization": "Bearer test-token"}


@pytest.fixture
def client(container, test_settings):
    # İndeksi sahte siteden doldur
    asyncio.run(container.crawl_manager.run(["mevzuat"], trigger="test"))
    app = create_app(test_settings, container, run_startup_tasks=False, enable_scheduler=False)
    with TestClient(app) as test_client:
        yield test_client


def parse_sse(text: str) -> list[tuple[str, object]]:
    events = []
    for frame in text.replace("\r\n", "\n").split("\n\n"):
        event, data = None, None
        for line in frame.split("\n"):
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:].strip())
        if event:
            events.append((event, data))
    return events


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["documents"] == 3 and body["chunks"] > 0


def test_chat_json_cevap_ve_kaynaklar(client):
    response = client.post("/api/chat", json={"soru": "Bütünleme sınavına kimler girebilir?", "stream": False})
    assert response.status_code == 200
    body = response.json()
    assert body["oturum_id"] and body["message_id"]
    assert body["kaynaklar"], "kaynak listesi boş olmamalı"
    first = body["kaynaklar"][0]
    for key in ("title", "article_no", "url", "quote", "source_type", "citation"):
        assert key in first
    assert first["article_no"] == "5"
    assert "[" in body["cevap"] and "Madde 5" in body["cevap"]  # kaynak gösterimi


def test_chat_sse_akisi(client):
    with client.stream("POST", "/api/chat", json={"soru": "Yaz öğretiminde kaç ders alınabilir?"}) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        text = "".join(response.iter_text())
    events = parse_sse(text)
    names = [e for e, _ in events]
    assert names[0] == "session" and "meta" in names and "token" in names
    assert names.index("sources") < names.index("done")
    done = dict(events)["done"]
    assert done["message_id"] > 0


def test_belgelerde_olmayan_soru_icin_bilgi_bulunamadi(client):
    body = client.post("/api/chat", json={"soru": "Kampüste kaç ağaç var?", "stream": False}).json()
    assert "bilgi bulamadım" in body["cevap"]
    assert body["kaynaklar"] == []


def test_sohbet_mesaji_llm_ve_arama_olmadan_cevaplanir(client, container):
    calls_before = len(container.get_llm().calls)
    body = client.post("/api/chat", json={"soru": "Merhaba, nasılsın?", "stream": False}).json()
    assert body["provider"] == "sohbet" and body["kaynaklar"] == []
    assert "yardımcı" in body["cevap"]
    assert len(container.get_llm().calls) == calls_before


def test_ayni_soru_onbellekten_cevaplanir(client, container):
    question = {"soru": "Yaz öğretiminde kaç ders alınabilir?", "stream": False}
    first = client.post("/api/chat", json=question).json()
    calls = len(container.get_llm().calls)
    second = client.post("/api/chat", json=question).json()
    assert second["cevap"] == first["cevap"] and second["kaynaklar"] == first["kaynaklar"]
    assert len(container.get_llm().calls) == calls  # ikinci kez LLM'e gidilmedi
    container.get_bm25().add([("yeni:0:abc", "yeni içerik", {"document_id": 999})])  # indeks değişti
    client.post("/api/chat", json=question)
    assert len(container.get_llm().calls) > calls  # önbellek geçersizleşti, LLM yeniden çağrıldı


def _answer_calls(container):
    """Sahte LLM'e yapılan çağrılardan cevap üretimi olanlar (bağlam içerenler)."""
    return [c for c in container.get_llm().calls if "<baglam>" in c[-1].content]


def test_konu_degisince_onceki_konu_cevaba_tasinmaz(client, container):
    first = client.post("/api/chat", json={"soru": "Devamsızlık sınırı nedir?", "stream": False}).json()
    second = client.post("/api/chat", json={"soru": "Yaz öğretiminde kaç ders alınabilir?",
                                            "oturum_id": first["oturum_id"], "stream": False}).json()
    assert second["meta"]["standalone_query"] == "Yaz öğretiminde kaç ders alınabilir?"
    messages = _answer_calls(container)[-1]
    assert [m.role for m in messages] == ["system", "user"]  # bağımsız soruda geçmiş verilmez


def test_takip_sorusu_onerileri_akista_gelir(client):
    with client.stream("POST", "/api/chat", json={"soru": "Yaz öğretiminde kaç ders alınabilir?"}) as response:
        body = "".join(response.iter_text())
    assert "event: suggestions" in body and "devamsızlıktan sayılır mı?" in body


def test_takip_sorusu_icin_oturum_gecmisi_kullanilir(client):
    first = client.post("/api/chat", json={"soru": "Devamsızlık sınırı nedir?", "stream": False}).json()
    second = client.post("/api/chat", json={"soru": "Peki yaz okulunda?", "oturum_id": first["oturum_id"],
                                            "stream": False}).json()
    assert second["oturum_id"] == first["oturum_id"]
    assert "Devamsızlık" in second["meta"]["standalone_query"]  # kural tabanlı birleştirme


def test_kaynaklar_istatistik_ve_degisiklikler(client):
    sources = client.get("/api/sources").json()
    assert sources["total"] == 3
    assert {i["source_type"] for i in sources["items"]} == {"yonetmelik", "yonerge"}
    filtered = client.get("/api/sources", params={"type": "yonerge"}).json()
    assert filtered["total"] == 2
    detail = client.get(f"/api/sources/{sources['items'][0]['id']}").json()
    assert detail["chunks"]
    stats = client.get("/api/stats").json()
    assert stats["documents"] == 3 and stats["chunks"] > 0 and stats["last_crawl"]["status"] == "completed"
    assert stats["changed_documents_24h"] == 3
    changes = client.get("/api/changes").json()["items"]
    assert len(changes) == 3 and all(c["change_type"] == "eklendi" for c in changes)


def test_geri_bildirim_kaydedilir(client):
    answer = client.post("/api/chat", json={"soru": "Çift anadal başvuru koşulları", "stream": False}).json()
    response = client.post("/api/feedback", json={"message_id": answer["message_id"], "rating": -1,
                                                  "yorum": "Ortalama şartını daha net yazabilir."})
    assert response.status_code == 200 and response.json()["ok"]
    listing = client.get("/api/admin/feedback", headers=ADMIN).json()
    assert listing["summary"]["down"] == 1
    assert listing["items"][0]["question"] == "Çift anadal başvuru koşulları"


def test_yonetici_girisi_kullanici_adi_ve_sifre(client, test_settings):
    assert client.post("/api/auth/login", json={"kullanici_adi": "beko", "sifre": "yanlis"}).status_code == 401
    assert client.post("/api/auth/login", json={"kullanici_adi": "baska", "sifre": "test-sifre"}).status_code == 401
    response = client.post("/api/auth/login", json={"kullanici_adi": "beko", "sifre": "test-sifre"})
    assert response.status_code == 200
    token = response.json()["token"]
    assert token != test_settings.admin_token
    assert client.get("/api/admin/verify", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    # İmzası bozulmuş anahtar reddedilir
    assert client.get("/api/admin/verify", headers={"Authorization": f"Bearer {token[:-2]}xx"}).status_code == 401


def test_sifre_tanimli_degilse_giris_kapali(test_settings):
    from app.api import deps

    settings = test_settings.model_copy(update={"admin_password": ""})
    assert not deps.check_admin_credentials(settings, "beko", "")
    assert not deps.check_admin_credentials(settings, "beko", "herhangi")


def test_yonetici_oturumu_suresi_dolar(test_settings, monkeypatch):
    from app.api import deps

    token, _ = deps.create_admin_session(test_settings)
    assert deps.verify_admin_session(test_settings, token)
    real_time = deps.time.time
    monkeypatch.setattr(deps.time, "time", lambda: real_time() + test_settings.admin_session_hours * 3600 + 5)
    assert not deps.verify_admin_session(test_settings, token)


def test_giris_denemeleri_sinirlanir(client):
    codes = [client.post("/api/auth/login", json={"kullanici_adi": "beko", "sifre": "x"}).status_code
             for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_yonetim_uclari_token_ister(client, container, monkeypatch):
    assert client.post("/api/admin/crawl", json={"katman": "1"}).status_code == 401
    assert client.get("/api/admin/crawl/status", headers={"Authorization": "Bearer yanlis"}).status_code == 401
    started = []
    monkeypatch.setattr(container.crawl_manager, "start_background",
                        lambda groups, trigger="manual", force=False, only_urls=None: started.append(groups) or True)
    response = client.post("/api/admin/crawl", json={"katman": "1"}, headers=ADMIN)
    assert response.status_code == 202 and started == [["mevzuat"]]
    assert client.post("/api/admin/crawl", json={"katman": "9"}, headers=ADMIN).status_code == 400
    status = client.get("/api/admin/crawl/status", headers=ADMIN).json()
    assert status["runs"] and "progress" in status


def test_hiz_siniri(client):
    for _ in range(20):
        assert client.post("/api/chat", json={"soru": "Kampüste kaç ağaç var?", "stream": False}).status_code == 200
    blocked = client.post("/api/chat", json={"soru": "Kampüste kaç ağaç var?", "stream": False})
    assert blocked.status_code == 429 and "Retry-After" in blocked.headers


def test_gecersiz_istek_reddedilir(client):
    assert client.post("/api/chat", json={"soru": "   "}).status_code == 422
    assert client.post("/api/feedback", json={"rating": 5}).status_code == 422


def test_derlenmis_arayuz_ayni_adresten_sunulur(test_settings, container, tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>AREL Asistan</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    settings = test_settings.model_copy(update={"frontend_dist": dist})
    app = create_app(settings, container, run_startup_tasks=False, enable_scheduler=False)
    with TestClient(app) as client:
        assert "AREL Asistan" in client.get("/").text
        assert "AREL Asistan" in client.get("/admin").text  # tarayıcı tarafı sayfa
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert client.get("/api/olmayan-uc").status_code == 404
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/../.env").status_code in (200, 404) and "ADMIN_TOKEN" not in client.get("/../.env").text
