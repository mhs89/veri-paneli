"""Test dalı: 2022'den beri geri alım ve kâr payı bildirimlerinin listesi (metinsiz) + eksik haftalar yeniden sorulur."""
import gzip, json, sys, time
from datetime import date, timedelta
from pathlib import Path
from src import kap_akisi
i, n = int(sys.argv[1]), int(sys.argv[2])
a, gunler = date(2022, 1, 1), []
while a <= date(2026, 12, 28):
    b = min(a + timedelta(days=6), date(2026, 12, 28)); gunler.append((a, b)); a = b + timedelta(days=1)
out, kuyruk, tur = [], gunler[i::n], 0
T = str.maketrans({"İ": "i", "I": "ı"})
while kuyruk and tur < 4:
    kalan = []
    for a, b in kuyruk:
        try:
            for x in kap_akisi._sor(a, b, "ODA", 3):
                s = str(x.get("subject") or "").translate(T).lower()
                t = "g" if s.startswith("payların geri alın") else "t" if "kar payı" in s or "kâr payı" in s else None
                if t and x.get("stockCodes"): out.append([t, str(x["disclosureIndex"]), x["stockCodes"], x["publishDate"][:10]])
        except Exception: kalan.append((a, b)); time.sleep(5)
        time.sleep(0.8)
    kuyruk, tur = kalan, tur + 1
    if kuyruk: time.sleep(40)
Path("cikti2").mkdir(exist_ok=True)
Path(f"cikti2/g_{i}.json.gz").write_bytes(gzip.compress(json.dumps({"l": out, "hata": [str(x[0]) for x in kuyruk]}, ensure_ascii=False).encode()))
print(len(out), "eksik hafta", len(kuyruk))
