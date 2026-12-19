# Değerlendirme sonuçları

Oluşturulma: 2026-10-07T22:59:49.683917Z · Test seti: 42 cevaplanabilir + 8 cevapsız soru · LLM: ollama:qwen3.5:4b

## Ana sistem

| Yapılandırma | Hit@1 | Hit@5 | MRR@10 |
|---|---|---|---|
| Ana sistem (madde bazlı + hibrit + reranker) | 0.714 | 0.976 | 0.821 |

## Cevapsız sorularda reddetme

| Doğru reddetme (eşik kapısı) | Gereksiz reddetme | Eşik | En yüksek cevapsız skoru | En düşük cevaplanabilir skoru |
|---|---|---|---|---|
| %100 | %0 | 0.080 | 0.007 | 0.552 |

LLM cevaplarında doğru reddetme: %100 · gereksiz reddetme: %0

Cevaplanabilir sorularda LLM (ollama:qwen3.5:4b) ile üretilen cevap: 42/42 · ortalama süre 10.69 sn (arama + yeniden sıralama + üretim)

## Deney (a): Sabit boyutlu vs madde bazlı parçalama (hibrit + reranker)

| Yapılandırma | Hit@1 | Hit@5 | MRR@10 | Chunk sayısı |
|---|---|---|---|---|
| Sabit boyutlu (800/120 token) | 0.500 | 0.786 | 0.615 | 1187 |
| Madde bazlı (mevzuata duyarlı) | 0.714 | 0.952 | 0.816 | 2419 |

## Deney (b): Arama yöntemi (madde bazlı indeks)

| Yapılandırma | Hit@1 | Hit@5 | MRR@10 |
|---|---|---|---|
| Yalnızca vektör | 0.429 | 0.786 | 0.582 |
| Yalnızca BM25 | 0.357 | 0.738 | 0.520 |
| Hibrit (vektör + BM25, RRF) | 0.333 | 0.786 | 0.550 |
| Hibrit + reranker | 0.714 | 0.952 | 0.816 |

## Deney (c): Embedding modeli (madde bazlı indeks)

| Yapılandırma | Hit@1 | Hit@5 | MRR@10 |
|---|---|---|---|
| multilingual-e5-large · vektör | 0.429 | 0.786 | 0.582 |
| bge-m3 · vektör | 0.357 | 0.809 | 0.550 |
| multilingual-e5-large · hibrit+reranker | 0.714 | 0.952 | 0.816 |
| bge-m3 · hibrit+reranker | 0.714 | 0.929 | 0.807 |

## RAGAS (yargıç LLM: ollama:qwen3.5:4b)

| Metrik | Ortalama | Geçerli örnek |
|---|---|---|
| Faithfulness (sadakat) | 0.779 | 42/42 |
| Answer relevancy (ilgililik) | 0.841 | 42/42 |
| Context precision | 0.841 | 42/42 |
| Context recall | 0.964 | 42/42 |

_Hit@k: beklenen kaynak ilk k sonuçta mı · MRR@10: ilk doğru sonucun sırasının tersinin ortalaması._
