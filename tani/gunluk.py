"""Test dalı: günlük işin gerçek KAP denemesi (2-6 Kasım 2026)."""
import json
from datetime import date
from pathlib import Path
from src import sirket_hedefi as sh, kap_akisi, kap_anlasma as ka, kap_yatirim as ky
d = sh.guncelle({}, date(2026, 11, 2), date(2026, 11, 6), lambda a, b: ky._sor(a, b, kap_akisi), lambda no: ka.bildirim_metni(ka._getir(no)))
Path("cikti").mkdir(exist_ok=True); Path("cikti/gunluk.json").write_text(json.dumps(d, ensure_ascii=False, indent=0))
