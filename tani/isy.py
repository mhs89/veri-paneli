"""Test dalı: İş Yatırım temettü + sermaye artırımı kayıtları (ham); şirket sayfası (~26 sn) yalnız bir kez açılır."""
import gzip, json, sys, time
from pathlib import Path
from src import kap_denetimi as kd
from borsapy._providers.isyatirim import get_isyatirim_provider
i, n = int(sys.argv[1]), int(sys.argv[2])
kodlar = sorted(kd.depo_oku()["rapor"])[i::n]
p, d, t = get_isyatirim_provider(), {}, time.time()
p._get_session_for_stock("THYAO"); print("oturum", round(time.time() - t), flush=True)
p._get_session_for_stock = lambda s: None
def bir(k):
    for a in range(3):
        try: return p._parse_sermaye_response(p._fetch_sermaye_data(k))
        except Exception as e: h = str(e)[:120]; time.sleep(1 + 2 * a)
    return {"hata": h}
for j, k in enumerate(kodlar):
    if time.time() - t > 900: break
    d[k] = bir(k)
    if j in (0, 5, 40): print(j, k, round(time.time() - t), flush=True)
    time.sleep(0.3)
TUT = ("SHT_KODU", "SHHE_TARIH", "SHHE_NAKIT_TM_TUTAR", "SHHE_NAKIT_TM_ORAN", "SHHE_BDLI_ORAN", "SHHE_BDLI_TUTAR", "SHHE_BDSZ_IK_ORAN", "SHHE_BDSZ_TM_ORAN", "HSP_BOLUNME_ONCESI_SERMAYE", "HSP_BOLUNME_SONRASI_SERMAYE", "SHHE_HS_KODU")
ilk = next((v[0] for v in d.values() if isinstance(v, list) and v), {})
print("alanlar", sorted(ilk))
d = {k: [{a: x.get(a) for a in x if a.startswith(("SHT", "SHHE", "HSP"))} for x in v] if isinstance(v, list) else v for k, v in d.items()}
Path("cikti2").mkdir(exist_ok=True)
Path(f"cikti2/isy_{i}.json.gz").write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode()))
print("isy", len(d), "/", len(kodlar), "hata", sum(isinstance(v, dict) for v in d.values()), "bos", sum(v == [] for v in d.values()), round(time.time() - t))
