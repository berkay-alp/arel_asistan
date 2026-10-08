# Sürüm geçmişi

AREL Asistan'daki her önemli geliştirme ayrı bir sürüm olarak etiketlenir (git etiketleri `v1`, `v2`, …; GitHub'da
**Tags** altında). Uygulamada başlıktaki sürüm rozetine (ör. **v5**) tıklayınca bu notların kısa hâli açılır.

**Eski bir sürümü açmak:** masaüstündeki **AREL Asistan - Sürümler** kısayolu veya
`.\scripts\windows\surumler.ps1`. Seçilen sürüm güncel sürümün yanında kendi adresinde açılır (v1 →
http://localhost:8001, v2 → http://localhost:8002, …); güncel sürüm http://localhost:8000'de çalışmaya devam eder.
Eski sürümler güncel verilerin bir kopyasıyla çalışır, tarama yapmaz ve güncel verilere dokunmaz.

| Sürüm | Tarih | Başlık |
|---|---|---|
| [v5](#v5--yönetmelik-kütüphanesi) | 8 Ekim 2026 | Yönetmelik kütüphanesi |
| [v4](#v4--hesaplayıcılar) | 8 Ekim 2026 | Hesaplayıcılar |
| [v3](#v3--arayüz-ve-öğrenci-özellikleri) | 8 Ekim 2026 | Arayüz ve öğrenci özellikleri |
| [v2](#v2--hız-günlük-sohbet-ve-dockersız-kullanım) | 8 Ekim 2026 | Hız, günlük sohbet ve Docker'sız kullanım |
| [v1](#v1--temel-rag-sistemi) | 8 Ekim 2026 | Temel RAG sistemi |

## v5 — Yönetmelik kütüphanesi

*8 Ekim 2026*

- **Kütüphane** (başlıkta "Kütüphane"): asistanın cevaplarında kullandığı yönetmelik, yönerge, prosedür, ilke, el
  kitabı ve akademik takvimler türüne göre gruplu; cevaplarda en çok kaynak gösterilen belgeler "Sık başvurulanlar"da.
- **Madde madde okuma:** arama için parçalara bölünmüş maddeler yeniden birleştirilir; içindekiler (okunan madde
  işaretli), bölüm başlıkları, giriş (Resmî Gazete bilgisi) ve ekler. Her maddenin kendi bağlantısı var
  (ör. `/kutuphane/8#madde-25`).
- **Arama:** tüm belgelerin metninde Türkçe karakterden bağımsız arama (ör. "kayit dondurma" = "kayıt dondurma");
  madde başlığında geçen sonuçlar öne çıkar, her sonuçta ilgili madde ve alıntı. Belge içinde arama, vurgulama ve
  eşleşmeler arasında gezinme (Enter / Shift+Enter).
- **Sohbetle bağlantı:** cevaptaki bir kaynağın panelinde "Kütüphanede tamamını oku"; kütüphanedeki her maddede
  "Asistana sor" (soru yeni bir sohbette sorulur).
- Akademik takvimler etkinlik tablosu olarak; PDF'ten çıkarılan el kitaplarında düzen uyarısı.

**Teknik:** `backend/app/library.py` (bölüm birleştirme, Türkçe karakterden bağımsız arama ve sıralama, kaynak
gösterim sayıları), `GET /api/library`, `/api/library/search`, `/api/library/{id}`; arama bölümleri belge değişene
kadar bellekte tutulur (ilk aramadan sonra ~10 ms). Arayüzde `LibraryPage.tsx`, `DocumentPage.tsx`, `lib/fold.ts`.
Yeni testler: `tests/test_library.py`.

**Gösterim:** Kütüphane → arama kutusuna "kayıt dondurma" → ilk sonuçta Madde 43 "Kayıt dondurma" → tıklayınca
belge o maddede açılır ve vurgulanır → "Asistana sor" → soru sohbette cevaplanır. Sohbette bir cevabın kaynağını açıp
"Kütüphanede tamamını oku" ile ters yönü gösterin.

## v4 — Hesaplayıcılar

*8 Ekim 2026*

- **Not ortalaması hesaplayıcı** (Araçlar → Not ortalaması): derslerin AKTS'si ve harf notlarıyla dönem ortalaması
  (YNO); önceki genel ortalama ve AKTS girilirse yeni genel ortalama (GNO). Tekrar edilen derste eski not çıkarılır,
  en son not geçerli olur. Hedef ortalama için bu dönem gereken ortalamayı, onur/yüksek onur aralığını ve mezuniyet
  için gereken en düşük GNO'yu gösterir.
- **Devamsızlık hesaplayıcı** (Araçlar → Devamsızlık): dersin haftalık saatine ve yarıyıl süresine göre toplam
  devamsızlık hakkı, kullanılan ve kalan saat; sınıra yaklaşınca uyarı.
- **Kurallar yönetmelikten okunur:** harf notu katsayıları (Önlisans ve Lisans Yönetmeliği Madde 28), devam şartı
  (Madde 25), ortalama hesabı (Madde 38), onur dereceleri (Madde 41), mezuniyet şartı (Madde 46) ve yarıyıl süresi
  (Madde 19) her istekte seçilen programın yönetmeliğinden ayrıştırılır; lisansüstü, tıp ve hazırlık için kendi
  yönetmelik/yönergeleri kullanılır. Her sonucun yanındaki madde rozetine tıklayınca maddenin tam metni açılır.
- Ortalama veya devamsızlıkla ilgili sorulara verilen cevabın altında ilgili hesaplayıcıya bağlantı; açılış
  ekranında hesaplayıcı kısayolları.
- **Sürüm notları ve eski sürümler:** başlıkta sürüm rozeti ve sürüm notları penceresi; eski sürümleri yan yana
  açan `scripts/windows/surumler.ps1`.

**Teknik:** `backend/app/processing/academic_rules.py` aynı üniversitenin üç farklı tablo biçimini (aralık-harf-katsayı,
harf-katsayı-aralık, aralık-katsayı-harf) ayrıştırır; `GET /api/tools/rules?program=...` kuralları kaynak maddeleriyle
döndürür; arayüzde `frontend/src/pages/ToolsPage.tsx`. Yeni testler: `tests/test_academic_rules.py`,
`tests/test_version.py`.

**Gösterim:** Araçlar → "Ön lisans / Lisans" → dört derse AKTS ve not girin → dönem ortalaması anında hesaplanır →
"Harf notları ve katsayılar" altındaki **Madde 28** rozetine tıklayın → katsayıların yönetmelikteki hâli açılır.
Programı "Lisansüstü" yapın → not seçeneklerinden DC/DD/FD kalkar (o yönetmelikte yok).

## v3 — Arayüz ve öğrenci özellikleri

*8 Ekim 2026*

- İstanbul Arel Üniversitesi logosu; cevaptaki kaynak etiketleri tıklanabilir numaralara (1, 2) dönüştü, altta
  belge başına tek satırlık sade kaynakça.
- Program seçimi (ön lisans/lisans, lisansüstü, hazırlık, tıp): cevaplar o programın yönetmeliğine odaklanır.
- Her cevaptan sonra takip sorusu önerileri, tarayıcıda saklanan sohbet geçmişi.
- Mikrofonla soru sorma ve cevabı sesli dinleme; cevabı kaynaklarıyla kopyalama ve yazdırma.
- Açılış ekranında akademik takvimden yaklaşan tarihler ve son duyurular; İngilizce sorulara İngilizce cevap.
- Düzeltmeler: konu değişince önceki konuya bağlanma ve "kısa cevap ver" talimatına uymama hataları.
- Yönetim panelinde kullanım istatistikleri, cevaplanamayan sorular ve telefondan erişim (QR kodu).

## v2 — Hız, günlük sohbet ve Docker'sız kullanım

*8 Ekim 2026*

- Gemini ile hızlı cevap ("düşünme" kapalı), kota/yoğunlukta yedek model zinciri, açılışta modellerin ısıtılması.
- Selamlaşma, teşekkür, "sen kimsin" gibi mesajlara anında cevap; konu dışı isteklere kibar kapsam hatırlatması;
  cevap önbelleği.
- Daha sık tarama (duyurular saatte bir, mevzuat günde iki kez) ve bilgisayar kapalıyken kaçırılan taramaların
  açılışta telafisi.
- Docker'sız Windows kullanımı: arayüz ve API tek adreste (http://localhost:8000), başlat/durdur betikleri, Windows
  açılışında otomatik başlatma.

## v1 — Temel RAG sistemi

*8 Ekim 2026*

- arel.edu.tr ve mevzuat.gov.tr taraması (robots.txt'ye uyan, hız sınırlı), HTML/PDF metin çıkarma ve OCR.
- Mevzuata duyarlı (madde bazlı) parçalama, `multilingual-e5-large` embedding, ChromaDB + BM25 hibrit arama (RRF) ve
  `bge-reranker-v2-m3` ile yeniden sıralama.
- Kaynak gösteren, bilgi yoksa uydurmayan cevaplar; sağlayıcıdan bağımsız LLM katmanı (Gemini, OpenAI, Anthropic,
  Ollama).
- React sohbet arayüzü ve yönetim paneli; zamanlayıcıyla artımlı güncelleme ve değişiklik geçmişi.
- Değerlendirme betiği (RAGAS uyumlu), 62 test, Docker Compose kurulumu.
