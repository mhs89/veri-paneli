"""İzlemedeki dağılım kuralı D (ön kayıt dagilim_5varlik, rastgele yüzdelik %93; Mustafa 13.12.2026 'İzlemeye al').

D: reel faiz < 0 iken (her ayın ilk haftası kontrol, işlem bir hafta sonra) katılım fonunun yarısı dövizde
(%50 USD + %50 EUR, faizsiz). İzleme 13.12.2026'da başlar; D ve canlı dağılım (T) aynı başlangıçtan simüle edilir.
Hisse ayağı burada BIST 100 fiyat endeksi (temettü hariç; iki kuralda aynı). ileri_kayit.main çağırır.
"""
from __future__ import annotations

import sys
from datetime import date

import pandas as pd

KURAL = "D döviz (reel faiz eksiyken fonun yarısı)"
BASLANGIC = date(2026, 12, 13)
DOVIZ_PAYI = 0.5   # reel faiz eksiyken katılım fonunun dövize geçen payı (%50 USD + %50 EUR)
DOVIZ_DAGILIMI = {"USD": 0.5, "EUR": 0.5}


def hedefler_kur(idx: pd.DatetimeIndex, reel: pd.Series, bas: pd.Timestamp) -> dict:
    """Başlangıç haftası + her Ocak/Temmuz: canlı reel faiz rejimine göre hedef."""
    from src import adil_test as at
    from src.birlesik_test import DAGILIM, rejim

    ilk = idx[idx >= bas]
    if not len(ilk):
        return {}
    tarihler = sorted({ilk[0], *at.dengeleme_tarihleri(idx, bas, idx[-1])})
    return {t: DAGILIM[rejim(reel.get(t))] for t in tarihler if t >= ilk[0]}


def degerler(vg: pd.DataFrame, reel: pd.Series, bas: pd.Timestamp) -> tuple[float | None, float | None]:
    """(D getirisi, T getirisi) başlangıçtan son haftaya; yeterli veri yoksa None."""
    from src import dagilim_5varlik_testi as d5

    h = hedefler_kur(vg.index, reel, bas)
    if not h or len(vg.index[vg.index >= min(h)]) < 2:
        return None, None
    son = vg.index[-1]
    t = d5.simule(vg, h, bas, son)
    d = d5.simule(vg, h, bas, son, d_s=d5.d_durumu(reel, vg.index))
    return (float(d.iloc[-1] - 1) if len(d) > 1 else None, float(t.iloc[-1] - 1) if len(t) > 1 else None)


def ozet(endeks: pd.Series, bugun: date) -> dict:
    """izleme.json 'kurallar' satırı. Veri alınamazsa getiri boş kalır."""
    gecen = (bugun.year - BASLANGIC.year) * 12 + bugun.month - BASLANGIC.month - (bugun.day < BASLANGIC.day)
    satir = {"kural": KURAL, "baslangic": BASLANGIC.isoformat(), "kalan_ay": max(12 - gecen, 0), "getiri": None,
             "canli_karsilik": "canlı dağılım"}
    try:
        import borsapy as bp

        from src import adil_test as at
        from src import katilim_fonu, vergi
        from src.birlesik_test import reel_faiz
        from src.temel_skor import kurallari_oku

        idx = endeks.index
        bas = pd.Timestamp(BASLANGIC)
        f = bp.TCMB().history("policy", period="max")
        sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
        faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna()
        faiz.index = pd.to_datetime(faiz.index).tz_localize(None)
        faiz = faiz.sort_index()
        t_ay = bp.Inflation().tufe(start="2024-01-01")
        t_ay.index = pd.to_datetime(t_ay.index).tz_localize(None)
        reel = reel_faiz(faiz, pd.to_numeric(t_ay.sort_index()["YearlyInflation"], errors="coerce") / 100, idx)
        kural = kurallari_oku()["geri_test"]
        _, fon = katilim_fonu.seri(kural.get("nakit_fon_kodu") or "otomatik", "2025-01-01")
        fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())

        def fx(kod):
            return at._gunluk_haftalik(bp.FX(kod).history(start="2025-01-01")["Close"]).reindex(idx, method="ffill")
        altin, usd, eur = fx("gram-altin"), fx("USD"), fx("EUR")
        doviz = 0.5 * usd / usd.dropna().iloc[0] + 0.5 * eur / eur.dropna().iloc[0]
        vg = pd.DataFrame({"hisse": endeks.pct_change(fill_method=None), "altin": altin.pct_change(fill_method=None),
                           "gumus": 0.0, "fon": fon_r, "doviz": doviz.pct_change(fill_method=None)}, index=idx)
        d, t = degerler(vg, reel, bas)
        a = idx[idx >= bas]
        bist = float(endeks.iloc[-1] / endeks.loc[a[0]] - 1) if len(a) > 1 else None
        satir.update({"getiri": d, "canli_skor": t, "bist": bist})
    except Exception as e:  # izleme satırı ileri kaydı bozmasın
        print(f"[uyari] dağılım izleme: {e}", file=sys.stderr)
    return satir
