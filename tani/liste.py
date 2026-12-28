"""Test dalı: 2021 ve 2022 yıl sonu finansal raporlarının KAP bildirim listesi + TÜFE."""
import json
from datetime import date
from pathlib import Path
from src import kap_denetimi as kd, tms29
Path("cikti").mkdir(exist_ok=True); l = {}
for a, b in ((date(2022, 2, 1), date(2022, 6, 30)), (date(2023, 2, 1), date(2023, 6, 30))):
    kd.liste_guncelle(l, a, b)
Path("cikti/liste.json").write_text(json.dumps(l))
tms29.yukle(); Path("cikti/tufe.json").write_text(json.dumps(tms29._ENDEKS))
print("liste", len(l), "tufe", list(tms29._ENDEKS or {})[-2:])
