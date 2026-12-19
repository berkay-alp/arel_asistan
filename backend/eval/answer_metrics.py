"""LLM yargıcı gerektirmeyen cevap metrikleri (kota harcamaz, yerelde çalışır).

Kullanım (backend/ dizininde):
    python eval/answer_metrics.py results/cevaplar.json [--test-set eval/test_set.json]

Metrikler (yalnızca cevaplanabilir sorular):
- atif_orani: Cevabın en az bir [n] kaynak atfı içermesi.
- dogru_kaynak_orani: Cevabın atıf yaptığı bağlamlardan en az birinin beklenen maddenin anahtar ifadesini içermesi.
- anlamsal_benzerlik: Cevap ile beklenen cevap arasındaki kosinüs benzerliği (multilingual-e5-large, "query: " önekli).
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import statistics
import unicodedata
from pathlib import Path

FOLD = str.maketrans("ıİşŞğĞüÜöÖçÇâÂîÎûÛ", "iissgguuoocc aaiiuu".replace(" ", ""))


def norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("İ", "i").replace("I", "ı").lower().translate(FOLD)
    return re.sub(r"\s+", " ", text)


def as_list(value) -> list[str]:
    if isinstance(value, list):
        return value
    try:
        return list(ast.literal_eval(value))
    except (ValueError, SyntaxError):
        return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("answers")
    ap.add_argument("--test-set", default=str(Path(__file__).with_name("test_set.json")))
    ap.add_argument("--model", default="intfloat/multilingual-e5-large")
    args = ap.parse_args()

    rows = json.loads(Path(args.answers).read_text(encoding="utf-8-sig"))
    ts = json.loads(Path(args.test_set).read_text(encoding="utf-8-sig"))
    expected = {q["id"]: q.get("beklenen_kaynaklar", []) for q in ts["sorular"]}
    rows = [r for r in rows if str(r["cevaplanabilir"]) == "True" or r["cevaplanabilir"] is True]

    def matches(citation: str, source: dict) -> bool:
        """Atıf beklenen belgeyi (anlamlı sözcüklerinin en az yarısı) ve madde numarasını içeriyor mu?"""
        c = norm(citation)
        words = [w for w in re.findall(r"\w+", norm(source["belge"])) if len(w) > 3]
        hit = sum(w in c for w in words) / max(len(words), 1)
        madde = re.search(r"madde\s*(\d+)", c)
        return hit >= 0.5 and (not source.get("madde") or (madde and madde.group(1) == str(source["madde"])))

    cited, correct, per = 0, 0, []
    for r in rows:
        cites = re.findall(r"\[([^\[\]]{3,200})\]", r["cevap"])
        cited += bool(cites)
        ok = any(matches(c, s) for c in cites for s in expected.get(r["id"], []))
        correct += ok
        per.append({"id": r["id"], "atif_sayisi": len(cites), "dogru_kaynak": ok})

    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(args.model)
    a = model.encode(["query: " + r["cevap"] for r in rows], normalize_embeddings=True)
    b = model.encode(["query: " + r["beklenen_cevap"] for r in rows], normalize_embeddings=True)
    sims = [float((x * y).sum()) for x, y in zip(a, b)]
    for p, s in zip(per, sims):
        p["benzerlik"] = round(s, 4)

    n = len(rows)
    out = {"n": n, "atif_orani": round(cited / n, 4), "dogru_kaynak_orani": round(correct / n, 4),
           "anlamsal_benzerlik": round(statistics.mean(sims), 4),
           "ortalama_sure_sn": round(statistics.mean(float(r["sure_sn"]) for r in rows), 2),
           "yanlis_kaynak": [p["id"] for p in per if not p["dogru_kaynak"]]}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
