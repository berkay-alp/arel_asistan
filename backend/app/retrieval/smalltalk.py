"""Günlük sohbet: selamlaşma, hal hatır, teşekkür, "sen kimsin" gibi mesajlara belge aramadan anında cevap.

Kural tabanlıdır (LLM çağrısı yok, milisaniyeler içinde cevap). Bilerek sınırlı tutulur:
  * Mesajın tamamı sohbet ifadelerinden oluşuyorsa sohbet cevabı verilir. "Merhaba, devamsızlık sınırı nedir?"
    gibi içinde gerçek bir soru olan mesajlar normal soru-cevap hattına gider.
  * Hava durumu, döviz, maç skoru, yemek tarifi gibi üniversiteyle ilgisi olmayan yaygın istekler kibarca
    reddedilir ve asistanın kapsamı hatırlatılır.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.utils.text import ascii_fold

# (niyet, ASCII'ye katlanmış ve küçük harfe çevrilmiş metinde aranan kalıp) — sıra önemlidir
SMALLTALK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("nasilsin", re.compile(r"\b(nasilsin(iz)?|naber|ne haber|nasil gidiyor|iyi misin(iz)?|keyifler nasil|napiyorsun)\b")),
    ("tesekkur", re.compile(r"\b(tesekkur(ler| ederim| ederiz)?|tsk|tskler|sag ?ol(un|asin)?|eyvallah|cok yardimci oldun|eline saglik)\b")),
    ("veda", re.compile(r"\b(gorusuruz|gorusmek uzere|hosca ?kal|hoscakalin|bay bay|kendine iyi bak|iyi geceler|iyi gunler dilerim)\b")),
    ("kimlik", re.compile(r"\b(sen kimsin|kimsin|adin ne|ismin ne|ne yapabilirsin|neler yapabilirsin|ne ise yarars?in|"
                          r"neler sorabilirim|ne sorabilirim|nasil kullanilir|nasil kullanirim|yardim( eder misin)?|"
                          r"bot musun|yapay zeka misin|robot musun|insan misin)\b")),
    ("selam", re.compile(r"\b(merhaba(lar)?|merhabalar|selam(lar)?|slm|mrb|selamun aleykum|sa|"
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

# İngilizce sohbet (Erasmus / uluslararası öğrenciler); desenler küçük harfli metinde aranır
EN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("nasilsin", re.compile(r"\b(how are you( doing)?|how s it going|how are things|what s up|whats up)\b")),
    ("tesekkur", re.compile(r"\b(thanks( a lot)?|thank you( very much| so much)?|thx|cheers|appreciate it)\b")),
    ("veda", re.compile(r"\b(bye|goodbye|good bye|see you|see ya|good night|take care)\b")),
    ("kimlik", re.compile(r"\b(who are you|what are you|what can you do|what can i ask( you)?|how do i use (this|you)|"
                          r"help me|can you help( me)?|are you a bot|are you human)\b")),
    ("selam", re.compile(r"\b(hello|hi|hey|good morning|good afternoon|good evening|greetings)\b")),
    ("onay", re.compile(r"\b(okay|got it|cool|sure|alright|all right|great|nice|perfect)\b")),
]
EN_FILLER_RE = re.compile(r"\b(a|the|there|you|so|much|very|again|please|assistant|arel|bot|everyone|all|"
                          r"and|ok|oh|well|dear|i|im|am|fine|good)\b")
EN_OFFTOPIC_RE = re.compile(
    r"\b(weather|temperature|will it rain|exchange rate|dollar|euro|bitcoin|crypto|stock market|football|soccer|"
    r"match score|who won|recipe|cook|tell me a joke|joke|poem|song|movie|horoscope|lottery|news)\b")
EN_UNIVERSITY_RE = re.compile(
    r"(exam|course|class|grade|gpa|semester|registration|attendance|absence|summer school|major|minor|transfer|"
    r"erasmus|scholarship|tuition|fee|campus|library|dorm|graduat|diploma|thesis|student|university|arel|faculty)")
EN_RESPONSES = {
    "selam": ("Hello! I'm **AREL Asistan**. I answer questions about İstanbul Arel University's regulations, "
              "academic calendar and announcements, citing the official documents.\n\nFor example, you can ask "
              "*\"How many absences are allowed?\"* or *\"Who can take the makeup exam?\"*"),
    "nasilsin": ("I'm doing well, thank you! How can I help you? You can ask about course registration, exams, "
                 "attendance, summer school, double major or transfers."),
    "tesekkur": "You're welcome! I'm here if you have any other questions.",
    "veda": "See you! Good luck with your studies.",
    "onay": "Great! Feel free to ask if there's anything else you'd like to know.",
    "kimlik": ("I'm **AREL Asistan**, an AI assistant that answers questions based on İstanbul Arel University's "
               "official documents (regulations, directives, academic calendar, announcements). Every answer shows "
               "its sources. For definitive information, please contact the Student Affairs Office."),
    "konu_disi": ("Sorry, I can't help with that. I only answer questions about İstanbul Arel University's "
                  "regulations, academic calendar and announcements. For example: *\"How many courses can I take in "
                  "summer school?\"*"),
}
SUGGESTIONS = {
    "tr": ["Devamsızlık sınırı nedir?", "Bütünleme sınavına kimler girebilir?", "Yaz okulunda kaç ders alabilirim?"],
    "en": ["How many absences are allowed?", "Who can take the makeup exam?",
           "How many courses can I take in summer school?"],
}
SUGGEST_FOR = {"selam", "kimlik", "nasilsin", "konu_disi"}
INTENT_ORDER = ("kimlik", "nasilsin", "tesekkur", "veda", "selam", "onay")


@dataclass
class SmallTalk:
    intent: str
    answer: str
    language: str = "tr"
    suggestions: list[str] = field(default_factory=list)


def _normalize(text: str) -> str:
    folded = ascii_fold(text)
    folded = re.sub(r"[^\w\s]", " ", folded)  # noktalama ve emojiler
    return " ".join(folded.split())


def _match_intents(text: str, patterns, filler: re.Pattern[str]) -> list[str] | None:
    """Mesajın tamamı sohbet ifadelerinden oluşuyorsa niyet listesi, aksi halde None."""
    remainder, intents = text, []
    for intent, pattern in patterns:
        if pattern.search(remainder):
            intents.append(intent)
            remainder = pattern.sub(" ", remainder)
    if not intents or filler.sub(" ", remainder).strip():  # sohbet dışında içerik varsa gerçek bir sorudur
        return None
    return intents


def _result(intent: str, answer: str, language: str) -> SmallTalk:
    suggestions = SUGGESTIONS[language] if intent in SUGGEST_FOR else []
    return SmallTalk(intent, answer, language, list(suggestions))


def detect_smalltalk(question: str) -> SmallTalk | None:
    """Mesaj günlük sohbet veya konu dışı bir istekse hazır cevabı, değilse None döndürür."""
    text = _normalize(question)
    if not text or len(text.split()) > 12:
        return None
    short = len(text.split()) <= 8
    if short and OFFTOPIC_RE.search(text) and not UNIVERSITY_RE.search(text):
        return _result("konu_disi", RESPONSES["konu_disi"], "tr")
    if short and EN_OFFTOPIC_RE.search(text) and not EN_UNIVERSITY_RE.search(text) and not UNIVERSITY_RE.search(text):
        return _result("konu_disi", EN_RESPONSES["konu_disi"], "en")

    intents = _match_intents(text, EN_PATTERNS, EN_FILLER_RE)
    if intents:
        intent = next(i for i in INTENT_ORDER if i in intents)
        return _result(intent, EN_RESPONSES[intent], "en")

    intents = _match_intents(text, SMALLTALK_PATTERNS, FILLER_RE)
    if not intents:
        return None
    # Birden çok niyet varsa en bilgilendirici olanı seç ("merhaba nasılsın" -> nasılsın)
    intent = next(i for i in INTENT_ORDER if i in intents)
    answer = RESPONSES[intent]
    if intent == "selam":
        for key, greeting in TIME_GREETINGS.items():
            if key in text:
                answer = greeting + answer[len("Merhaba!"):]
                break
    return _result(intent, answer, "tr")
