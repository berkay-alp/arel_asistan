# Değerlendirme sonuçları

Oluşturulma: 2026-12-19T20:42:34.902330Z · Test seti: 42 cevaplanabilir + 8 cevapsız soru · LLM: gemini:gemini-3.5-flash

## Ana sistem

| Yapılandırma | Hit@1 | Hit@5 | MRR@10 |
|---|---|---|---|
| Ana sistem (madde bazlı + hibrit + reranker) | 0.643 | 0.929 | 0.761 |

## Cevapsız sorularda reddetme

| Doğru reddetme (eşik kapısı) | Gereksiz reddetme | Eşik | En yüksek cevapsız skoru | En düşük cevaplanabilir skoru |
|---|---|---|---|---|
| %100 | %0 | 0.080 | 0.007 | 0.743 |

LLM cevaplarında doğru reddetme: %100 · gereksiz reddetme: %0

Cevaplanabilir sorularda LLM (gemini:gemini-3.5-flash) ile üretilen cevap: 1/42 (41 cevap LLM hatası nedeniyle alıntı modunda) · ortalama süre 2.3 sn (arama + yeniden sıralama + üretim)

## Deney (a): Sabit boyutlu vs madde bazlı parçalama (hibrit + reranker)

| Yapılandırma | Hit@1 | Hit@5 | MRR@10 | Chunk sayısı |
|---|---|---|---|---|
| Sabit boyutlu (800/120 token) | 0.452 | 0.738 | 0.556 | 1482 |
| Madde bazlı (mevzuata duyarlı) | 0.667 | 0.929 | 0.778 | 2852 |

## Deney (b): Arama yöntemi (madde bazlı indeks)

| Yapılandırma | Hit@1 | Hit@5 | MRR@10 |
|---|---|---|---|
| Yalnızca vektör | 0.405 | 0.762 | 0.553 |
| Yalnızca BM25 | 0.262 | 0.691 | 0.453 |
| Hibrit (vektör + BM25, RRF) | 0.333 | 0.762 | 0.514 |
| Hibrit + reranker | 0.667 | 0.929 | 0.778 |

## Deney (c): Embedding modeli (madde bazlı indeks)

| Yapılandırma | Hit@1 | Hit@5 | MRR@10 |
|---|---|---|---|
| multilingual-e5-large · vektör | 0.405 | 0.762 | 0.553 |
| bge-m3 · vektör | 0.357 | 0.786 | 0.533 |
| multilingual-e5-large · hibrit+reranker | 0.667 | 0.929 | 0.778 |
| bge-m3 · hibrit+reranker | 0.667 | 0.905 | 0.768 |

_Hit@k: beklenen kaynak ilk k sonuçta mı · MRR@10: ilk doğru sonucun sırasının tersinin ortalaması._
