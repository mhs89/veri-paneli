"""Yalnız tanı: enflasyon düzeltmesi yokken puan ve adil değer kaç hissede değişiyor. Yalnız sayı yazar, hisse kodu yazmaz."""
import time
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from src import adil_aralik as aa, evren as evm, finans_adil as fa, kap_denetimi, oranlar, resmi_veri as rv, tarama, temel_skor, tms29
from src.eder_denetimi import _fiyat

SAT, T0 = [], time.time()
def yaz(s):
    SAT.append(f"[{(time.time() - T0) / 60:.0f} dk] {s}"); open("olcum_ozet.txt", "w").write("\n".join(SAT) + "\n")
asil = tms29.yukle
def ac():
    tms29.yukle = asil; assert tms29.yukle()
def kapat():
    tms29.ayarla(None); tms29.yukle = lambda *a: False
def oran():
    ev = evm.evren_verisi(tanilama=False, hesap_oranlar=False)
    oranlar.kaydet(oranlar.evren_hesapla(ev, None, kap=KAP))
    return pd.read_csv(oranlar.CSV, index_col="kod")
def skor():
    df, _ = tarama.evren_taramasi(temel_skor.kurallari_oku()); df = tarama.kap_ekle(df.drop_duplicates("kod")); df["spekulatif"] = tarama.spekulatif_mi(df)
    a, b = tarama.haftalik_secim(df, temel_skor.kurallari_oku().get("tarama", {}))
    return df.set_index("kod")["skor"], set(a["kod"]) | set(b["kod"])
FIYAT = {}
def adil():
    ev = evm.evren_verisi(tanilama=False); alt = aa.alt_sektor_haritasi(); ev["sektor"] = ev.index.to_series().map(alt).fillna(ev["sektor"])
    v = fa.varsayimlari_getir(); h = pd.to_numeric(ev.get("hacim_3a_mn_usd"), errors="coerce"); kod = [k for k in ev.index if h.get(k, 0) >= .5]
    if not FIYAT:
        with ThreadPoolExecutor(8) as p: FIYAT.update({k: f for k, f in zip(kod, p.map(_fiyat, kod)) if f})
    out = {}
    for k in FIYAT:
        try: out[k] = aa.hesapla(k, ev, FIYAT[k], alt=alt, varsayim=v).get("orta")
        except Exception: out[k] = None
    return pd.Series(out, dtype=float)
def kiyas_oran(a, b, ad):
    o = a.index.intersection(b.index); n = pd.Series(0, index=o)
    for c in ("fk", "duz_fk", "pddd", "roe", "fd_favok", "net_borc_favok", "favok_marji", "net_marj", "net_kar_buyume_reel", "satis_buyume_reel"):
        if c in a and c in b:
            x, y = (pd.to_numeric(t.loc[o, c], errors="coerce") for t in (a, b))
            f = ((x - y).abs() > .01 * x.abs().clip(lower=.01)) | (x.isna() != y.isna()); n += f.astype(int)
            if f.any(): yaz(f"  {c}: {int(f.sum())} hissede farklı, {int((x.notna() & y.isna()).sum())} hissede boş kaldı")
    yaz(f"{ad}: {len(o)} hisseden {int((n > 0).sum())} tanesinde en az bir oran farklı")
def kiyas_skor(a, b, ad):
    (x, l), (y, m) = a, b; o = x.index.intersection(y.index); d = (y[o] - x[o]).dropna().abs()
    yaz(f"{ad}: {len(o)} ortak hisse, puanı 0,05'ten çok değişen {int((d >= .05).sum())}, 0,2'den çok {int((d >= .2).sum())}, en çok {d.max():.2f}; 3,5 sınırını geçen/düşen "
        f"{int(((x[o] >= 3.5) != (y[o] >= 3.5)).sum())}; haftalık 25'likte giren {len(m - l)}, çıkan {len(l - m)}")
def kiyas_adil(a, b, ad):
    o = a.index.intersection(b.index); d = (b[o] / a[o] - 1).dropna().abs()
    yaz(f"{ad}: {len(d)} hisse, adil değeri %1'den çok değişen {int((d > .01).sum())}, %5'ten çok {int((d > .05).sum())}, en çok %{d.max() * 100:.0f}; boş kalan {int((a[o].notna() & b[o].isna()).sum())}")
ac(); yaz(f"Enflasyon kaynağı {rv.tufe().attrs['kaynak']}, düzeltme hazır {rv.duzeltme_hazir()}")
KAP = kap_denetimi.topla(list(map(str, evm.evren_verisi(tanilama=False, hesap_oranlar=False).index)))
OA = oran(); yaz(f"oranlar (düzeltmeli) {len(OA)}"); FA = adil(); SA = skor(); yaz(f"tarama (düzeltmeli) {len(SA[0])} hisse, haftalık liste {len(SA[1])}")
kapat(); SC = skor(); kiyas_skor(SA, SC, "Gece taraması (oranlar düzgün, çeyrekler düzeltmesiz)")
kapat(); OB = oran(); kiyas_oran(OA, OB, "Sabahki oran hesabı"); kiyas_adil(FA, adil(), "Adil değer, sabahki oranlarla")
SB = skor(); kiyas_skor(SA, SB, "Sabahki oranlarla yeni tarama")
ac(); SA2 = skor(); kiyas_skor(SA, SA2, "Kontrol: aynı düzeltmeli tarama iki kez")
yaz("BİTTİ")
