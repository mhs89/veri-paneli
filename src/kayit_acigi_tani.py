"""Yalnız test dalı: fiyatı inmeyen hisse yüzünden kayda geçmiş listeler etkilenmiş mi? Çıktı şifreli; kayda yazmaz."""
import contextlib, io, json, re, time
from datetime import date

import pandas as pd

from src import adil_test as at, evren, ileri_kayit as ik, kagit_test_sepeti as kts, toplam_getiri as tg

tg.isy_verisi = lambda k: ({}, {})
hata = io.StringIO()
bas = time.monotonic()
with contextlib.redirect_stderr(hata):
    kapanis, endeks, _, _, tutar = ik.veri_al()
sure = time.monotonic() - bas
m = hata.getvalue()
dusen = re.findall(r"\[uyari\] (\w+) uzun fiyat: (\w+)", m)
ev = evren.evren_verisi(tanilama=False)
ks = ik.kayitlar()
out = {"sure_dk": round(sure / 60, 1), "hisse": len(kapanis.columns), "fiyati_dusen": dusen, "429": m.count("429 Too Many"),
       "kayitlar": [{"tarih": k["tarih"], "hafta": k["hafta"], "liste_hafta": k.get("liste_hafta"), "evren": len(k.get("evren") or [])} for k in ks]}
son = kapanis.index[-1]
ust = ev["hacim_3a_mn_usd"].dropna().nlargest(250).index
yeni, tam_k, tam_t = [], kapanis.copy(), tutar.copy()
for a in [x for x in ust if x not in kapanis or pd.isna(kapanis.at[son, x])] + [k for k, _ in dusen if k not in ust]:
    for d in range(4):
        try:
            h = kts._fiyat_iste(a); break
        except Exception as e:
            h = False; time.sleep(5 * (d + 1))
    if h is None: yeni.append(a)
    elif h is not False:
        h = h.reindex(kapanis.index); tam_k[a] = h["Close"]; tam_t[a] = (h["Close"] * h["Volume"]).rolling(26, min_periods=13).mean()
out["kisa_gecmisli_yeni"] = yeni
out["tamamlanan"] = [c for c in tam_k if c not in kapanis]
e1, e2 = at.likit_evren(tutar, kapanis, son, 100), at.likit_evren(tam_t, tam_k, son, 100)
out["bugun_evren_farki"] = {"eksikken_giren": sorted(set(e1) - set(e2)), "dusen": sorted(set(e2) - set(e1))}
for k in ks:
    if not k.get("evren"): continue
    t = pd.Timestamp(k["hafta"]); e = at.likit_evren(tam_t, tam_k, t, 115); kay = set(k["evren"])
    f = {"tam_veride_100de_kayitta_yok": [(x, e.index(x) + 1) for x in e[:100] if x not in kay],
         "kayitta_fazla": [(x, e.index(x) + 1 if x in e else None) for x in k["evren"] if x not in e[:100]]}
    f["M2_kayit"] = k["listeler"].get("M2 ilk 10")
    with contextlib.redirect_stderr(io.StringIO()):
        g = date.fromisoformat(k["tarih"])
        f["M2_simdi_kayit_evreni"] = ik.m2_sec(tam_k, tam_t[[c for c in tam_t if c in kay]], t, g)
        f["M2_simdi_tam_evren"] = ik.m2_sec(tam_k, tam_t, t, g)
    f["listelerde_fiyatsiz"] = {ad: [x for x in v if x not in kapanis] for ad, v in k["listeler"].items()}
    out[k["tarih"]] = f
print(json.dumps(out, ensure_ascii=False))
