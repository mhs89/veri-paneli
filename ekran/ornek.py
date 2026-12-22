"""Ekran görüntüsü için uygulama, yalnız uydurma örnek veriyle (ORN* kodları gerçek hisse değildir)."""
import datetime as dt, json, os, runpy, sys, tempfile, time
from pathlib import Path
KOK = Path(__file__).resolve().parent.parent
os.chdir(KOK); sys.path[:0] = [str(KOK), str(KOK / "tests")]
import numpy as np, pandas as pd, pytest, streamlit as st

@st.cache_resource
def kur():
    import test_arayuz_duman as t
    kl = Path(tempfile.mkdtemp()); (kl / "makro_son.md").write_text("# Makro 2026-12-21\n\nÖrnek.\n")
    os.environ["RAPOR_KLASORU"] = str(kl)
    f = t.sahte_veri
    f = getattr(f, "_get_wrapped_function", lambda: getattr(f, "__wrapped__", f))()
    mp = pytest.MonkeyPatch(); f(mp, None)
    KOD = [f"ORN{h}" for h in "ABCDEFGHIJKLMNOP"]
    AD = {k: f"ÖRNEK ŞİRKET {k[-1]} A.Ş." for k in KOD}
    import borsapy as bp
    from src import (adil_aralik as aa, birlesik_strateji as bs, canli_takip as ct, etiketler, evren, gun_hareketleri as gh, piyasa,
                     portfoy_kayit as pk, sirket_raporu as sr, veri, veri_sagligi as vs, sektor_durumu as sd, tarama, kuresel, metrikler, temel_skor)
    mp.setattr(bp, "companies", lambda: pd.DataFrame({"ticker": KOD, "name": [AD[k] for k in KOD]}))
    rng = np.random.default_rng(4)
    gun = pd.bdate_range(end="2026-12-21", periods=520)
    fiy = 40 * np.exp(np.cumsum(rng.normal(0.0008, 0.018, 520)))
    fiy = fiy / fiy[-1] * 52.4
    def gecmis(kod, periyot="5y", onbellek=True):
        n = {"5d": 5, "1y": 260}.get(periyot, 520)
        d = pd.DataFrame({"Open": fiy, "High": fiy * 1.01, "Low": fiy * .99, "Close": fiy, "Volume": rng.integers(1e6, 4e6, 520).astype(float)}, index=gun)
        return d.tail(n)
    mp.setattr(veri, "fiyat_gecmisi", gecmis)
    sepet = [{"kod": k, "puan": round(4.4 - i * .08, 2), "bist30": i < 6} for i, k in enumerate(KOD[:10])]
    mp.setattr(bs, "hedef", lambda *a, **k: {"tarih": "2026-12-08", "reel_faiz": 0.059, "kaynak": "takip", "hisseler": sepet,
        "faktor_adaylari": [{"kod": "ORNP", "puan": .84, "bist30": True}], "dagilim": {"hisse": .4, "altin": .2, "fon": .4}})
    df = pd.DataFrame({"kod": KOD, "bolum": ["BIST 100"] * 16, "skor": [4.4 - i * .05 for i in range(16)], "kapanis": [50.0] * 16})
    mp.setattr(ct, "listeler", lambda *a, **k: {dt.date(2026, 12, 21): df})
    mp.setattr(gh, "cek", lambda: pd.DataFrame({"fiyat": np.linspace(10, 90, 16), "degisim": np.linspace(.098, -.07, 16),
        "islem_tl": [5e8] * 16, "gun": [dt.date(2026, 12, 21)] * 16}, index=KOD))
    mp.setattr(piyasa, "ozet", lambda *a, **k: [{"ad": a_, "deger": d, "degisim_gun": g} for a_, d, g in [("BIST 100", 11240.5, .004),
        ("BIST 30", 12410.2, .006), ("BIST Yıldız", 13800.1, -.002), ("Dolar/TL", 44.1234, .001), ("Euro/TL", 51.2345, -.001),
        ("Gram altın", 6120.4, .008), ("Gram gümüş", 92.1, -.01), ("Brent petrol ($)", 68.2, .0)]])
    mp.setattr(pk, "favori_yerel_oku", lambda *a, **k: ["ORNA", "ORNC", "ORNF"])
    mp.setattr(evren, "sektor_haritasi", lambda: {k: "Sanayi" for k in KOD})
    mp.setattr(evren, "endeks_uyeleri", lambda e: KOD)
    aralik = {"kod": "ORNA", "alt": 48.2, "ust": 61.3, "orta": 54.6, "belirsizlik": "orta", "grup": "Sanayi", "uyeler": KOD[:6], "gerekceler": [], "neden": None,
              "yontem": "Örnek.", "modeller": [{"model": "F/K", "bant": (6, 8, 10), "fiyatlar": (48.2, 54.6, 61.3), "hedef": 8, "simdi": 7.7, "kaynak": "örnek", "kullanildi": True, "potansiyel": .04}]}
    mp.setattr(aa, "hesapla", lambda *a, **k: dict(aralik))
    d0 = [dict(ad=a_, tarih=dt.date(2026, 12, 21), gun=1, durum="güncel", siklik="hafta içi her gün") for a_, *_ in vs.KAYNAKLAR]
    if os.environ.get("BOZUK"):
        d0[8].update(tarih=dt.date(2026, 12, 5), gun=17, durum="gecikti")
    mp.setattr(vs, "durum", lambda *a, **k: [dict(x) for x in d0])
    semb = KOD[:8]
    mp.setattr(sr, "piyasa_oranlari", lambda: pd.DataFrame({"fk": [7.7, 9.5, 12, 8, 11, 14, 10, 9], "pddd": [1.1, 1.8, 4, 2, 1.5, 2.2, 3, 1.9],
        "fd_favok": [4.2, 6, 9, 5, 7, 8, 6, 7], "roe": [24, 18, 35, 20, 22, 15, 19, 21], "piyasa_degeri": [43000, 73000, 40000, 9000, 22000, 61000, 18000, 30000],
        "temettu": [2, 0, 5, 1, 3, 2, 0, 1]}, index=semb))
    mp.setattr(sr, "sektorler", lambda: [{"id": "02", "name": "Sanayi"}])
    mp.setattr(sr, "sektor_uyeleri", lambda sid: pd.DataFrame({"symbol": semb, "name": [AD[k].title() for k in semb]}))
    tp = metrikler.topla
    mp.setattr(metrikler, "topla", lambda kod, endeks=None: {**tp(kod), "sektor": "Sanayi", "kapanis": 52.4, "fk": 7.7, "pddd": 1.1, "hedef_ort": 66.0, "hedef_potansiyel": .26})
    from src import kap_sinyalleri as ks
    hs = ks.hisse
    mp.setattr(ks, "hisse", lambda kod: {**hs(kod), "tedbir": False})
    ol = sr.olustur
    def olustur(*a, **k):
        r = ol(*a, **k); r.skor = {**(r.skor or {}), "on_filtre": True, "skor": 3.8, "veri_kapsami": .95, "p_degerleme": 4.1, "p_kalite": 3.9, "p_bilanco": 4.2, "p_trend_goreceli_guc": 3.1, "p_asagi_yon_riski": 3.4}
        r.karar = ("uygun", "Skor 3.80 / 5. Eşik 3.5; kriterlerimize uyuyor.")
        r.oran_maddeleri.append(sr.Madde("FD/FAVÖK", "zayif", "FD/FAVÖK 9,0, sektör ortalaması 6,5. Sektöre göre %38 daha pahalı."))
        return r
    mp.setattr(sr, "olustur", olustur)
    import test_temel_ozet as tt
    class T:
        def __init__(self, kod): self.info = dict(trailingPE=7.7, priceToBook=1.15, enterpriseToEbitda=10.07, marketCap=43e9, floatShares=17.47)
        def get_balance_sheet(self, **k): return tt._bilanco()
        def get_income_stmt(self, **k): return tt._gelir()
        def get_cashflow(self, **k): raise RuntimeError("yok")
    mp.setattr(bp, "Ticker", T)
    st.cache_data.clear()
    return True

_rc = st.set_page_config
kur()
runpy.run_path(str(KOK / "streamlit_app.py"), run_name="__main__")
