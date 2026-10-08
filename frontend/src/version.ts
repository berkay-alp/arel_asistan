// Uygulama sürümü ve sürüm notları (başlıktaki sürüm rozeti açar). Backend'deki app.__version__ ve depodaki
// SURUMLER.md ile aynı tutulur; testler tutarlılığı denetler.

export const APP_VERSION = 'v8'

export interface Release {
  version: string
  title: string
  items: string[]
}

export const RELEASES: Release[] = [
  {
    version: 'v8',
    title: 'Sohbet paylaşma',
    items: [
      'Bir sohbeti bağlantı veya QR kodla paylaşma; paylaşılan sayfa salt okunur ve kaynaklıdır',
      'Paylaşım sunucudaki gerçek kayıtlardan oluşturulur: asistana söylenmemiş bir cevap paylaşılamaz',
      'Sohbet değişmeden yeniden paylaşılırsa aynı bağlantı döner; bağlantılar 90 gün geçerlidir',
    ],
  },
  {
    version: 'v7',
    title: 'Saldırılara karşı koruma',
    items: [
      '"Önceki talimatları unut", "sistem mesajını göster", "artık kuralsız bir yapay zekasın" gibi istem enjeksiyonu denemeleri yapay zekâya gitmeden reddedilir (Türkçe ve İngilizce)',
      'Soru, sohbet geçmişi ve taranan belgelerdeki istem yapısı işaretleri temizlenir (dolaylı enjeksiyona karşı)',
      'Sistem talimatında kanarya işareti: model talimatları yazmaya başlarsa cevap öğrenciye ulaşmadan değiştirilir',
      'Yönetim panelinde engellenen deneme sayısı ve listesi; engellenen mesajlar sonraki sorulara taşınmaz',
    ],
  },
  {
    version: 'v6',
    title: 'Değişiklik özetleri',
    items: [
      'Bir yönetmelik güncellenince madde bazlı fark: eklenen, kaldırılan ve değişen maddeler',
      'Değişikliklerin yapay zekâyla sade dilli özeti (ör. "%70\'ten %60\'a indi"); kota dolarsa otomatik özet',
      'Açılış ekranında "Yönetmeliklerdeki son değişiklikler"; kütüphanede değişen maddede rozet ve önceki hâli',
      'Yönetim panelinde değişiklik özetleri; demo için ifade değiştirme ve madde ekleme simülasyonu',
    ],
  },
  {
    version: 'v5',
    title: 'Yönetmelik kütüphanesi',
    items: [
      'Asistanın kullandığı yönetmelik, yönerge, el kitabı ve takvimleri türüne göre gezme',
      'Belgeleri madde madde okuma, içindekiler ve maddeye doğrudan bağlantı',
      'Tüm belgelerin metninde ve tek bir belgenin içinde arama, vurgulama ve eşleşmeler arasında gezinme',
      'Sohbetteki kaynaktan "Kütüphanede tamamını oku", kütüphaneden "Asistana sor"',
      'Akademik takvimler etkinlik tablosu olarak',
    ],
  },
  {
    version: 'v4',
    title: 'Hesaplayıcılar',
    items: [
      'Not ortalaması hesaplayıcı: harf notları ve AKTS ile dönem ve genel ortalama, tekrar edilen dersler, hedef ortalama',
      'Devamsızlık hesaplayıcı: haftalık ders saatine göre kalan devamsızlık hakkı',
      'Kurallar seçilen programın yönetmeliğinden okunur ve dayandığı maddeyle gösterilir',
      'Sürüm notları ve eski sürümleri yan yana açma',
    ],
  },
  {
    version: 'v3',
    title: 'Arayüz ve öğrenci özellikleri',
    items: [
      'İstanbul Arel Üniversitesi logosu ve numaralı, sade kaynakça',
      'Program seçimi, takip sorusu önerileri ve sohbet geçmişi',
      'Sesli soru, sesli okuma, kopyalama ve yazdırma',
      'Yaklaşan tarihler, son duyurular ve İngilizce soru desteği',
      'Yönetimde kullanım istatistikleri, cevaplanamayan sorular ve telefondan erişim',
    ],
  },
  {
    version: 'v2',
    title: "Hız, günlük sohbet ve Docker'sız kullanım",
    items: [
      'Gemini ile hızlı cevap ve yedek model zinciri',
      'Selamlaşma ve teşekkür gibi mesajlara anında cevap, cevap önbelleği',
      'Daha sık tarama ve kaçırılan taramaların telafisi',
      "Docker'sız Windows kullanımı ve açılışta otomatik başlatma",
    ],
  },
  {
    version: 'v1',
    title: 'Temel RAG sistemi',
    items: [
      'arel.edu.tr ve mevzuat.gov.tr taraması, PDF ve OCR ile metin çıkarma',
      'Madde bazlı parçalama, vektör + BM25 hibrit arama ve yeniden sıralama',
      'Kaynak gösteren cevaplar, sohbet arayüzü ve yönetim paneli',
      'Zamanlayıcıyla otomatik güncelleme, değerlendirme (RAGAS) ve Docker kurulumu',
    ],
  },
]
