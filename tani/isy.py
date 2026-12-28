"""Test dalı: İş Yatırım temettü + sermaye artırımı kayıtları (ham), 618 hisse; KAP yıl sonu rapor listesi (2021, 2022)."""
import gzip, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from src import kap_denetimi as kd, tms29
from borsapy._providers.isyatirim import get_isyatirim_provider
C = Path("cikti"); C.mkdir(exist_ok=True)
kodlar = sorted(kd.depo_oku()["rapor"])
p = get_isyatirim_provider()
def bir(k):
    for i in range(4):
        try:
            return k, p._parse_sermaye_response(p._fetch_sermaye_data(k))
        except Exception as e:
            h = str(e)[:100]; time.sleep(2 * (i + 1))
    return k, {"hata": h}
with ThreadPoolExecutor(3) as h: d = dict(h.map(bir, kodlar))
(C / "isy.json.gz").write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode()))
print("isy", len(d), "hata", sum(isinstance(v, dict) for v in d.values()), "bos", sum(v == [] for v in d.values()))
l = {}
for a, b in ((date(2022, 2, 1), date(2022, 8, 31)), (date(2023, 2, 1), date(2023, 8, 31))):
    kd.liste_guncelle(l, a, b)
(C / "liste.json").write_text(json.dumps(l))
tms29.yukle(); (C / "tufe.json").write_text(json.dumps(tms29._ENDEKS))
print("liste", len(l), "tufe", list(tms29._ENDEKS or {})[-2:])
