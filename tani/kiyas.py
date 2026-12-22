"""Bütün hisseler: İş Yatırım'dan ve KAP'tan aynı oranlar yan yana; ham kalemlerle (sıkıştırılmış satırlar)."""
import base64, gzip, json, sys, time, traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd
from src import tms29, evren, oranlar as o, kap_denetimi as kd, kap_sinyalleri as ks, kap_bilanco as kb
LISTE = json.loads(Path('kap_liste.json').read_text())
import os
TOHUM = json.loads(gzip.decompress(Path('tani/tohum.json.gz').read_bytes()))['rapor'] if os.path.exists('tani/tohum.json.gz') else {}
par, n = int(sys.argv[1]), int(sys.argv[2])
kd.dene(lambda: tms29.yukle() or 1 / 0, 8, 15)
ev = kd.dene(lambda: (lambda e: e if len(e) > 550 and e['piyasa_degeri_mn_tl'].notna().sum() > 550 and e['sektor'].notna().sum() > 300 else 1 / 0)(evren.evren_verisi(tanilama=False, hesap_oranlar=False)), 6, 15)
kodlar = sorted(set(map(str, ev.index)), key=lambda k: (k in TOHUM, k))[par::n]   # önce indirilecekler, eşit dağılsın
if os.environ.get('KODLAR'): kodlar = os.environ['KODLAR'].split()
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
        s["fr"] = LISTE.get(k)
        r = TOHUM.get(k) if k in TOHUM and TOHUM[k]['imza'] == kd._imza(LISTE[k]) else kd.rapor_sec(LISTE.get(k) or {}, lambda no: kd.dene(lambda: kb.indir(no)))
        if r:
            s["kap_no"], s["kap_tarih"], s["donem"] = r["no"], r["tarih"], r["donem"]
            s["var"] = [bool(r[a]) for a in ("son", "yil", "gecen")]
            if r["son"]:
                s["bitis"], s["nitelik"], s["bicim"] = r["son"]["bitis"], r["son"]["nitelik"], r["son"]["bicim"]
                s["nomk"] = kd.nominal_mi(r); n = s["nomk"] if s["nomk"] is not None else bool(s.get("nom")); s["kap"] = kd.hesapla(r, s["pdg"], sek, nominal=n)
                s["kk"] = y(kd.kalemler(r, bool(n))); s["ser"] = r["son"]["bil"].get("sermaye"); s["ham"] = r
        s["son"], s["kontrol"] = kd.kontrol(k, s.get("isy") or {}, ky if s.get("isy") else {}, r, s.get("pdg"), s.get("sek"), bool(s.get("nom")))
    except Exception: s["kap_hata"] = traceback.format_exc()[-300:]
    return s
bas = time.time()
with ThreadPoolExecutor(3) as h: S = list(h.map(bir, kodlar))
print(len(S), "hisse", round((time.time() - bas) / 60, 1), "dk", flush=True)
z = base64.b64encode(gzip.compress(json.dumps(S, default=str).encode(), 9)).decode()
for i in range(0, len(z), 4000): print("B64", i // 4000, z[i:i + 4000])
