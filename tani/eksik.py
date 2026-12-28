"""Test dalı: ilk taramada KAP'ın yanıt vermediği haftalar (gün gün, yavaş)."""
import gzip, json, time
from datetime import date, timedelta
from pathlib import Path
from src import kap_akisi
T = str.maketrans({"İ": "i", "I": "ı"})
hata = [h for f in Path("tani/cikti").glob("b_?.json.gz") for h in json.loads(gzip.decompress(f.read_bytes()))["hata"]]
out, kalan = [], []
for a, sinif, _ in hata:
    a = date.fromisoformat(a); b = min(a + timedelta(days=6), date(2026, 12, 28))
    for i in range(6):
        try:
            r = kap_akisi._sor(a, b, sinif, 3); break
        except Exception as e:
            r = None; time.sleep(15)
    if r is None: kalan.append([a.isoformat(), sinif, "yine"]); continue
    for x in r:
        m = f"{x.get('subject') or ''} | {x.get('summary') or ''}".translate(T).lower()
        if x.get("stockCodes") and any(w in m for w in ("sermaye", "bedelli", "bedelsiz", "tahsisli", "rüçhan", "yeni pay alma")):
            out.append([str(x["disclosureIndex"]), x["stockCodes"], x["publishDate"], x.get("subject"), x.get("summary"), sinif])
    time.sleep(3)
Path("cikti").mkdir(exist_ok=True)
Path("cikti/b_ek.json.gz").write_bytes(gzip.compress(json.dumps({"l": out, "hata": kalan}, ensure_ascii=False).encode()))
print(len(hata), "eksik", len(out), "bildirim", "kalan", len(kalan))
