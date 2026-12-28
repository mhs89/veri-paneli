"""Test dalı: 2023 ve 2024 yıl sonu finansal raporlarının KAP bildirim listesi + tarama ekranı + TÜFE."""
import json
from datetime import date
from pathlib import Path
from src import kap_denetimi as kd, tms29, evren
Path("cikti").mkdir(exist_ok=True)
l = {}
for a, b in ((date(2024, 2, 1), date(2024, 8, 31)), (date(2025, 1, 15), date(2025, 8, 31))):
    kd.liste_guncelle(l, a, b)
Path("cikti/liste.json").write_text(json.dumps(l))
tms29.yukle(); Path("cikti/tufe.json").write_text(json.dumps(tms29._ENDEKS))
df = evren.evren_verisi(tanilama=False, hesap_oranlar=False); df.to_csv("cikti/evren.csv")
print(len(l), sum(map(len, l.values())), len(tms29._ENDEKS or {}), df.shape)
