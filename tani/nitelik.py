import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import kap_bilanco as kb, kap_sinyalleri as ks
for k in ("EKGYO", "GARAN", "KRDMD"):
    for x in kb.finansal_raporlar(ks.bildirimler(k, limit=1000))[:4]:
        try:
            o = kb.indir(x["no"]); print("NITELIK", k, x["tarih"].date(), o and (o["nitelik"], o["bitis"], o["kum"].get("satis"), o["kum"]["net"], o["kum"]["net_toplam"], o["bil"]["ozkaynak"]), flush=True)
        except Exception as e: print("NITELIK", k, x["no"], repr(e)[:100])
