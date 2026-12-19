"""İstek gövdeleri için Pydantic şemaları (alan adları Türkçe API sözleşmesine uygundur)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    soru: str = Field(..., min_length=1, max_length=1000, description="Öğrencinin sorusu")
    oturum_id: str | None = Field(default=None, max_length=64, description="Sohbet oturumu kimliği")
    stream: bool = Field(default=True, description="False ise cevap tek JSON olarak döner")
    program: Literal["onlisans_lisans", "lisansustu", "hazirlik", "tip"] | None = Field(
        default=None, description="Öğrencinin programı: cevaplar bu programın kurallarına odaklanır")

    @field_validator("soru")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Soru boş olamaz")
        return value


class FeedbackRequest(BaseModel):
    message_id: int | None = Field(default=None, description="Değerlendirilen asistan mesajının kimliği")
    oturum_id: str | None = Field(default=None, max_length=64)
    rating: Literal[1, -1] = Field(..., description="1 = 👍, -1 = 👎")
    yorum: str | None = Field(default=None, max_length=2000)


class LoginRequest(BaseModel):
    kullanici_adi: str = Field(..., min_length=1, max_length=100)
    sifre: str = Field(..., min_length=1, max_length=200)


class CrawlRequest(BaseModel):
    katman: str = Field(default="all", description="1, 2, 3, 4, all veya grup adları (mevzuat,takvim,...)")
    force: bool = Field(default=False, description="lastmod/304 kısayollarını atla (içerik hash'i yine kontrol edilir)")


class SimulateRequest(BaseModel):
    document_id: int
    action: Literal["apply", "revert"] = "apply"
    metin: str | None = Field(default=None, max_length=1500,
                              description="Eklenecek metin (ör. 'MADDE 54 – (1) ...'); boşsa test paragrafı eklenir")
