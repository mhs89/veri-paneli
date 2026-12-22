"""Bütün hisseler: İş Yatırım'dan ve KAP'tan aynı oranlar yan yana; ham kalemlerle (sıkıştırılmış satırlar)."""
import base64, gzip, json, sys, time, traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd
from src import tms29, evren, oranlar as o, kap_denetimi as kd, kap_sinyalleri as ks, kap_bilanco as kb
par, n = int(sys.argv[1]), int(sys.argv[2])
assert kd.dene(lambda: tms29.yukle() or 1 / 0)
ev = evren.evren_verisi(tanilama=False, hesap_oranlar=False)
kodlar = sorted(set(map(str, ev.index)))[par::n]
def y(v): return {k: {q: round(x / 1e3) for q, x in d.items()} for k, d in v.items()}
def bir(k):
    s = {"kod": k}
    try:
        e = ev.loc[k]; sek = e["sektor"] if isinstance(e.get("sektor"), str) else None
        s.update(sek=sek, pdg=float(e["piyasa_degeri_mn_tl"]) * 1e6, fiy=float(e["kapanis_isy"]), hac=float(e.get("hacim_3a_mn_usd") or 0), b100=bool(e["bist100"]))
        for _ in range(3):
            df, g = o.tablo_al(k, sek)
            if not df.empty: break
            time.sleep(5)
        s["grup"] = g
        if not df.empty:
            t = o.tablo_turu(df, g); ky = o.kalemleri_ayikla(df, t); s["nom"] = bool(df.attrs.get("nominal"))
            s["isy"] = o.hesapla(ky, t, s["pdg"], sek, nominal=s["nom"]); s["ki"] = y({a: {q: v for q, v in d.items() if q in sorted(df.columns)[-9:]} for a, d in ky.items()})
    except Exception: s["isy_hata"] = traceback.format_exc()[-200:]
    try:
        b = kd.dene(lambda: ks.bildirimler(k, limit=1000) or 1 / 0)
        s["fr"] = [(x["no"], str(x["tarih"])[:10]) for x in kb.finansal_raporlar(b)][:4]
        r = kd.dene(lambda: kd.raporlari_al(k, bildirimler=b))
        if r:
            s["kap_no"], s["kap_tarih"] = r["no"], r["tarih"]
            s["var"] = [bool(r[a]) for a in ("son", "yil", "gecen")]
            if r["son"]:
                s["bitis"], s["nitelik"], s["bicim"] = r["son"]["bitis"], r["son"]["nitelik"], r["son"]["bicim"]
                s["nomk"] = kd.nominal_mi(r); s["kap"] = kd.hesapla(r, s["pdg"], sek, nominal=s["nomk"] if s["nomk"] is not None else s.get("nom"))
                s["kk"] = y(kd.kalemler(r, bool(s["nomk"] if s["nomk"] is not None else s.get("nom")))); s["ser"] = r["son"]["bil"].get("sermaye")
    except Exception: s["kap_hata"] = traceback.format_exc()[-300:]
    return s
bas = time.time()
with ThreadPoolExecutor(3) as h: S = list(h.map(bir, kodlar))
print(len(S), "hisse", round((time.time() - bas) / 60, 1), "dk", flush=True)
z = base64.b64encode(gzip.compress(json.dumps(S, default=str).encode(), 9)).decode()
for i in range(0, len(z), 4000): print("B64", i // 4000, z[i:i + 4000])
