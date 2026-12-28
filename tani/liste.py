"""Test dalı: 2023'ten beri şirketin geleceğe dönük beklenti/hedef bildirimleri: KAP listesi (metinsiz)."""
import gzip, json, sys, time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from src import kap_akisi
i, n = int(sys.argv[1]), int(sys.argv[2])
a, gunler = date(2023, 1, 1), []
while a <= date(2026, 12, 28):
    b = min(a + timedelta(days=6), date(2026, 12, 28)); gunler.append((a, b)); a = b + timedelta(days=1)
T = str.maketrans({"İ": "i", "I": "ı"})
KEL = ("geleceğe", "beklenti", "hedef", "öngörü", "projeksiyon", "guidance", "bütçe", "yatırımcı sunum", "analist", "sonuç sunum", "sonuçları sunum", "finansal sonuç", "bilgilendirme sunum", "kar tahmin")
out, konu, hata = [], Counter(), []
for a, b in gunler[i::n]:
    for sinif in ("ODA", "DG"):
        try:
            for x in kap_akisi._sor(a, b, sinif, 5):
                m = f"{x.get('subject') or ''} | {x.get('summary') or ''}".translate(T).lower()
                if x.get("stockCodes") and any(w in m for w in KEL):
                    out.append([str(x["disclosureIndex"]), x["stockCodes"], x["publishDate"], x.get("subject"), x.get("summary"), sinif, x.get("attachmentCount")])
                    konu[str(x.get("subject"))] += 1
        except Exception as e:
            hata.append([a.isoformat(), sinif, str(e)[:80]])
        time.sleep(1)
Path("cikti").mkdir(exist_ok=True)
Path(f"cikti/l_{i}.json.gz").write_bytes(gzip.compress(json.dumps({"l": out, "hata": hata}, ensure_ascii=False).encode()))
print(len(out), "hata", len(hata), konu.most_common(6))
