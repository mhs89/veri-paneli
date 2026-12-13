"""Düşük oynaklık çekirdeğinin (L ailesi) BIST dışı sınaması (ön kayıt: config/on_kayit.yaml, oynaklik_dis_piyasa).

Veri ve piyasalar src/dis_piyasa_testi.py ile aynı. Çalıştırma: `python -m src.dis_piyasa_oynaklik`.
Çıktı: raporlar/dis_oynaklik_ozet_<tarih>.txt (kısa). Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import math
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at
from src import dis_piyasa_testi as dp

TEST_ADI = "oynaklik_dis_piyasa"
KOK = Path(__file__).resolve().parent.parent
PAY, MIN_SEC = 0.30, 5
DONEMLER = ((pd.Timestamp("2008-01-01"), pd.Timestamp("2018-12-31")),
            (pd.Timestamp("2019-01-01"), pd.Timestamp("2025-12-31")))


def karar_gunleri(idx: pd.DatetimeIndex) -> list[pd.Timestamp]:
    """2008'den her çeyreğin ilk haftalık kapanışı."""
    s = pd.Series(idx, index=idx)
    s = s[(s.index >= DONEMLER[0][0]) & (s.index <= DONEMLER[1][1])]
    return list(s.groupby(s.index.to_period("Q")).first())


def sec_dusuk(oyn: pd.Series) -> list[str]:
    o = oyn.dropna().sort_values(kind="mergesort")
    n = max(MIN_SEC, math.ceil(PAY * len(o)))
    return list(o.index[:n])


def sinif(yz: float | None, ustun: bool) -> str:
    if yz is None or yz < dp.IZLEME:
        return "ELENDİ"
    return "CANLIYA ADAY" if yz >= dp.ADAY and ustun else "İZLEMEDE"


def en_buyuk_dusus(s: pd.Series, bas, bit) -> float | None:
    s = s[(s.index >= bas) & (s.index <= bit)].dropna()
    return float((s / s.cummax() - 1).min()) if len(s) > 1 else None


def piyasa(ad: str, p: dict) -> dict:
    liste = list(dict.fromkeys(p["kodlar"].split()))
    veri = dp.indir([k + p["ek"] for k in liste])
    if "Close" not in veri:
        return {"ad": ad, "sinif": "VERİ YOK", "satir": f"{ad}: hisse verisi indirilemedi"}
    kapanis = dp._haftalik(veri["Close"], "son")
    kapanis = kapanis[kapanis.index <= dp.BIT]
    duz = dp._haftalik(veri.get("Adj Close", veri["Close"]), "son").reindex(index=kapanis.index, columns=kapanis.columns)
    hacim = veri.get("Volume", pd.DataFrame()).reindex(index=veri["Close"].index, columns=veri["Close"].columns)
    tutar = dp._haftalik(veri["Close"] * hacim, "toplam").reindex(index=kapanis.index, columns=kapanis.columns)
    tutar_ort = tutar.rolling(26, min_periods=13).mean()
    toplam, n_hata = dp.temizle(duz.pct_change(fill_method=None))
    R = toplam.fillna(0.0)
    oyn = kapanis.pct_change(fill_method=None).rolling(52, min_periods=26).std() * math.sqrt(52)
    endeks, kaynak = dp.endeks_al(p["endeks"], kapanis)
    endeks = endeks.reindex(kapanis.index, method="ffill")
    ev, sec, esit, atla, boy = {}, {}, {}, 0, []
    for t in karar_gunleri(kapanis.index):
        e = [k for k in at.likit_evren(tutar_ort, kapanis, t, dp.LIKIT) if pd.notna(oyn.at[t, k])]
        if len(e) < dp.MIN_EVREN:
            ev[t], sec[t], esit[t] = [], [], []
            atla += 1
            continue
        ev[t], sec[t], esit[t] = e, sec_dusuk(oyn.loc[t, e]), e
        boy.append(len(sec[t]))
    nakit = pd.Series(0.0, index=kapanis.index)
    kapsam = f"{kapanis.shape[1]}/{len(liste)} hisse verisi, endeks: {kaynak}, veri hatası {n_hata} hafta-hisse"
    if not boy:
        return {"ad": ad, "sinif": "DEĞERLENDİRİLEMEDİ", "satir": f"{ad}: karar günü yok ({kapsam})"}
    rng = np.random.default_rng(at.TOHUM)
    s_l, s_e = at.portfoy(R, sec, nakit), at.portfoy(R, esit, nakit)
    rs = [at.portfoy(R, at.rastgele_secimler(ev, sec, rng), nakit) for _ in range(at.RASTGELE_ADET)]
    sat, yzs, ust = [], [], []
    for bas, bit in DONEMLER:
        yl, ye, yx = at.yillik(s_l, bas, bit), at.yillik(s_e, bas, bit), at.yillik(endeks, bas, bit)
        b = at.beceri(s_l, rs, bas, bit, esik=dp.ADAY)
        yz = b["yuzdelik"] if b else None
        yzs.append(yz)
        ust.append(yl is not None and ye is not None and yl > ye)
        dd_l, dd_e = en_buyuk_dusus(s_l, bas, bit), en_buyuk_dusus(s_e, bas, bit)
        sat.append(f"{bas.year}-{bit.year}: rastgele {at._y(yz, False)}, yıllık {at._y(yl)} vs evren {at._y(ye)} "
                   f"(endeks {at._y(yx)}), en büyük düşüş {at._y(dd_l)} vs {at._y(dd_e)}")
    yz = None if None in yzs else min(yzs)
    snf = sinif(yz, all(ust))
    satir = (f"{ad}: {snf}. " + "; ".join(sat) + f". Ortalama {np.mean(boy):.0f} hisse"
             + (f", {atla} çeyrek evren küçük (nakit)" if atla else "") + f"; {kapsam}.")
    return {"ad": ad, "sinif": snf, "satir": satir}


def genel_okuma(sonuclar: list[dict]) -> str:
    deg = [r for r in sonuclar if r["sinif"] in ("CANLIYA ADAY", "İZLEMEDE", "ELENDİ")]
    calisan = [r["ad"] for r in deg if r["sinif"] != "ELENDİ"]
    if not deg:
        return "Genel: hiçbir piyasa değerlendirilemedi; karar yok."
    if len(calisan) * 2 > len(deg):
        k = "düşük oynaklık etkisi genel; L2 izlemede güçlenir (canlıya geçiş yine ileri kayıt ve onayla)"
    elif calisan == [dp.YUKSEK_ENF]:
        k = "yalnız yüksek enflasyonlu Arjantin'de çalıştı; etki yüksek enflasyona bağlı"
    else:
        k = "etki genel değil; L2'nin BIST %94'ü dikkatle okunur"
    return f"Genel: {len(calisan)}/{len(deg)} piyasada çalıştı ({', '.join(calisan) or '-'}); {k}."


def main() -> int:
    from src import dogruluk as dg

    if not dg.kayitli_mi(TEST_ADI):
        print(f"[hata] {TEST_ADI} için ön kayıt yok", flush=True)
        return 1
    sonuclar = []
    for ad, p in dp.PIYASALAR.items():
        try:
            sonuclar.append(piyasa(ad, p))
        except Exception as e:  # noqa: BLE001 - bir piyasanın hatası diğerlerini durdurmasın
            sonuclar.append({"ad": ad, "sinif": "HATA", "satir": f"{ad}: HATA {type(e).__name__}: {e}"})
    ozet = [f"Düşük oynaklık (L1 çekirdeği: çeyreklik, likit 100'ün en düşük %30'u), BIST dışı (ön kayıt {TEST_ADI})."]
    ozet += [r["satir"] for r in sonuclar]
    ozet.append(genel_okuma(sonuclar))
    ozet.append("Veri: yfinance haftalık, 2006-2025; hisse listesi bugünün büyük şirketleri (hayatta kalma yanlılığı); "
                "nakit getirisi 0; spekülatif ve bıçak filtresi yok.")
    ozet.append("Yatırım tavsiyesi değildir.")
    kok = KOK / "raporlar"
    kok.mkdir(exist_ok=True)
    (kok / f"dis_oynaklik_ozet_{date.today().isoformat()}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
