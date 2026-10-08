"""Günlük sohbet: selamlaşma, hal hatır, teşekkür, "sen kimsin" gibi mesajlara belge aramadan anında cevap.

Kural tabanlıdır (LLM çağrısı yok, milisaniyeler içinde cevap). Bilerek sınırlı tutulur:
  * Mesajın tamamı sohbet ifadelerinden oluşuyorsa sohbet cevabı verilir. "Merhaba, devamsızlık sınırı nedir?"
    gibi içinde gerçek bir soru olan mesajlar normal soru-cevap hattına gider.
  * Hava durumu, döviz, maç skoru, yemek tarifi gibi üniversiteyle ilgisi olmayan yaygın istekler kibarca
    reddedilir ve asistanın kapsamı hatırlatılır.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.utils.text import ascii_fold

# (niyet, ASCII'ye katlanmış ve küçük harfe çevrilmiş metinde aranan kalıp) — sıra önemlidir
SMALLTALK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("nasilsin", re.compile(r"\b(nasilsin(iz)?|naber|ne haber|nasil gidiyor|iyi misin(iz)?|keyifler nasil|napiyorsun)\b")),
    ("tesekkur", re.compile(r"\b(tesekkur(ler| ederim| ederiz)?|tsk|tskler|sag ?ol(un|asin)?|eyvallah|cok yardimci oldun|eline saglik)\b")),
    ("veda", re.compile(r"\b(gorusuruz|gorusmek uzere|hosca ?kal|hoscakalin|bye|bay bay|kendine iyi bak|iyi geceler|iyi gunler dilerim)\b")),
    ("kimlik", re.compile(r"\b(sen kimsin|kimsin|adin ne|ismin ne|ne yapabilirsin|neler yapabilirsin|ne ise yarars?in|"
                          r"neler sorabilirim|ne sorabilirim|nasil kullanilir|nasil kullanirim|yardim( eder misin)?|"
                          r"bot musun|yapay zeka misin|robot musun|insan misin)\b")),
    ("selam", re.compile(r"\b(merhaba(lar)?|merhabalar|selam(lar)?|slm|mrb|selamun aleykum|sa|hey|hi|hello|"
                         r"gunaydin|iyi aksamlar|iyi gunler|tunaydin|hayirli (sabahlar|gunler|aksamlar))\b")),
    ("onay", re.compile(r"\b(tamam(dir)?|tamamdir|peki|anladim|anlasildi|ok(ey)?|super|harika|guzel|cok iyi|eyv|"
                        r"evet|hayir|olur|tabii|tabi)\b")),
]

# Sohbet mesajlarında anlamı değiştirmeyen dolgu sözcükleri
FILLER_RE = re.compile(r"\b(ya|abi|abla|hocam|dostum|kanka|bir|bi|sey|soru|sorum|var|lutfen|rica|ederim|ederiz|"
                       r"asistan|arel|bot|sana|seni|size|sizi|ben|biz|de|da|mi|mu|misin|musun|ve|ile|o|bu|cok|"
                       r"cok|iyi|sen|siz)\b")

# Üniversiteyle ilgisi olmayan yaygın istekler (yalnızca kısa mesajlarda ve üniversite kelimesi yoksa)
OFFTOPIC_RE = re.compile(
    r"\b(hava durumu|hava nasil|havalar nasil|yagmur yagacak|kar yagacak|kac derece|sicaklik|"
    r"dolar|euro|avro|doviz|kur ne|borsa|bitcoin|kripto|altin fiyat|"
    r"mac (skoru|sonucu)|maci kim|kim kazandi|futbol|basketbol|galatasaray|fenerbahce|besiktas|"
    r"yemek tarifi|tarif ver|tarifi|ne pisir|siir yaz|sarki (soyle|yaz)|film oner|dizi oner|fikra|saka yap|"
    r"burc|fal bak|piyango|sayisal loto|haberler|gundem|secim)\b")
UNIVERSITY_RE = re.compile(
    r"(sinav|ders|not|kayit|yonetmelik|yonerge|burs|ogrenci|universite|fakulte|bolum|akademik|donem|mezun|"
    r"devam|butunleme|vize|final|transkript|yatay|dikey|anadal|yandal|erasmus|staj|harc|ucret|takvim|kampus|"
    r"yemekhane|kutuphane|yurt|servis|ulasim|arel|hoca|danisman|gno|agno|akts|kredi|diploma|tez|enstitu)")

RESPONSES = {
    "selam": ("Merhaba! Ben **AREL Asistan**. İstanbul Arel Üniversitesi'nin yönetmelik, yönerge, akademik takvim ve "
              "duyurularıyla ilgili sorularınızı kaynak göstererek cevaplıyorum.\n\nÖrneğin *\"Devamsızlık sınırı "
              "nedir?\"* ya da *\"Bütünleme sınavına kimler girebilir?\"* diye sorabilirsiniz."),
    "nasilsin": ("Teşekkür ederim, iyiyim! Size nasıl yardımcı olabilirim? Ders kaydı, sınavlar, devamsızlık, yaz okulu, "
                 "çift anadal, yatay geçiş gibi konularda soru sorabilirsiniz."),
    "tesekkur": "Rica ederim! Başka bir sorunuz olursa buradayım.",
    "veda": "Görüşmek üzere! Derslerinizde başarılar dilerim.",
    "onay": "Anlaştık! Merak ettiğiniz başka bir konu olursa sorabilirsiniz.",
    "kimlik": ("Ben **AREL Asistan**; İstanbul Arel Üniversitesi'nin resmi belgelerine dayanarak soru cevaplayan bir "
               "yapay zekâ asistanıyım. Neler sorabilirsiniz:\n\n"
               "- **Sınavlar:** \"Bütünleme sınavına kimler girebilir?\"\n"
               "- **Devam ve notlar:** \"Devamsızlık sınırı nedir?\", \"DC notu ne anlama gelir?\"\n"
               "- **Programlar:** \"Çift anadal için not ortalaması şartı nedir?\", \"Yaz okulunda kaç ders alabilirim?\"\n"
               "- **Tarihler:** \"Bu dönem kayıt dondurma başvurusu ne zamana kadar?\"\n\n"
               "Her bilginin yanında kaynağını gösteririm. Cevaplarım resmi onay niteliği taşımaz; kesin bilgi için "
               "Öğrenci İşleri Ofisi'ne başvurabilirsiniz."),
    "konu_disi": ("Bu konuda yardımcı olamıyorum; yalnızca İstanbul Arel Üniversitesi'nin yönetmelik, yönerge, akademik "
                  "takvim ve duyurularıyla ilgili soruları cevaplıyorum. Örneğin *\"Yaz okulunda kaç ders alabilirim?\"* "
                  "diye sorabilirsiniz."),
}
TIME_GREETINGS = {"gunaydin": "Günaydın!", "iyi aksamlar": "İyi akşamlar!", "tunaydin": "Tünaydın!"}


@dataclass
class SmallTalk:
    intent: str
    answer: str


def _normalize(text: str) -> str:
    folded = ascii_fold(text)
    folded = re.sub(r"[^\w\s]", " ", folded)  # noktalama ve emojiler
    return " ".join(folded.split())


def detect_smalltalk(question: str) -> SmallTalk | None:
    """Mesaj günlük sohbet veya konu dışı bir istekse hazır cevabı, değilse None döndürür."""
    text = _normalize(question)
    if not text or len(text.split()) > 12:
        return None
    if len(text.split()) <= 8 and OFFTOPIC_RE.search(text) and not UNIVERSITY_RE.search(text):
        return SmallTalk("konu_disi", RESPONSES["konu_disi"])

    remainder, intents = text, []
    for intent, pattern in SMALLTALK_PATTERNS:
        if pattern.search(remainder):
            intents.append(intent)
            remainder = pattern.sub(" ", remainder)
    remainder = FILLER_RE.sub(" ", remainder).strip()
    if not intents or remainder:  # sohbet ifadeleri dışında içerik varsa gerçek bir sorudur
        return None

    # Birden çok niyet varsa en bilgilendirici olanı seç ("merhaba nasılsın" -> nasılsın)
    for intent in ("kimlik", "nasilsin", "tesekkur", "veda", "selam", "onay"):
        if intent in intents:
            answer = RESPONSES[intent]
            if intent == "selam":
                for key, greeting in TIME_GREETINGS.items():
                    if key in text:
                        answer = greeting + answer[len("Merhaba!"):]
                        break
            return SmallTalk(intent, answer)
    return None
