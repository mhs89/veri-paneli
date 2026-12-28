"""Test dalı: listenin alınamayan Kasım-Aralık 2026 günleri + bulunanların metni."""
import gzip, json, sys, time, subprocess
from datetime import date, timedelta
from pathlib import Path
from src import kap_akisi
T = str.maketrans({"İ": "i", "I": "ı"})
KEL = ("geleceğe", "beklenti", "hedef", "öngörü", "projeksiyon", "yatırımcı sunum", "analist", "sonuç sunum", "sonuçları sunum", "finansal sonuç", "bilgilendirme sunum")
i = int(sys.argv[1]); a = date(2026, 11, 1) + timedelta(days=15 * i); son = min(a + timedelta(days=14), date(2026, 12, 28)); out = []
while a <= son:
    b = min(a + timedelta(days=2), son)
    for x in kap_akisi._sor(a, b, "ODA", 8):
        m = f"{x.get('subject') or ''} | {x.get('summary') or ''}".translate(T).lower()
        if x.get("stockCodes") and any(w in m for w in KEL) and "fiyat tespit" not in m:
            out.append([str(x["disclosureIndex"]), x["stockCodes"], x["publishDate"], x.get("subject"), x.get("summary"), "ODA", x.get("attachmentCount")])
    a = b + timedelta(days=1); time.sleep(2)
Path("cikti").mkdir(exist_ok=True)
Path(f"cikti/l_k{i}.json.gz").write_bytes(gzip.compress(json.dumps({"l": out, "hata": []}, ensure_ascii=False).encode()))
Path(f"tani/is_k{i}.json").write_text(json.dumps([[x[0], int("Gelece" in x[3])] for x in out]))
subprocess.run([sys.executable, "tani/metin.py", "0", "1", f"k{i}"], check=True)
