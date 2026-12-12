"""Dağılım kuralı: piyasa kapılı ve kapısız (ön kayıt config/on_kayit.yaml, dagilim_kapi, 12.12.2026).

Dağılım canlıdaki gibi reel faize göre (src/birlesik_test.DAGILIM, Ocak ve Temmuz dengeleme). Hisse ayağı BIST 100
toplam getiri tahmini. (b) kapısız: her dengelemede hedef. (a) kapılı: dengeleme günü kapı kapalıysa hisse payı
artırılmaz (eksik fonda bekler, kapının açıldığı ilk hafta tamamlanır), hedefin üstündeyse hedefe indirilir.
Seçim 2010-07 – 2020, sınav 2021-2025, sınavda rastgele kaydırılmış kapıların %99'undan iyi olmalı.

    python -m src.dagilim_kapi_testi -> raporlar/dagilim_kapi_<tarih>.md, raporlar/dagilim_kapi_ozet_<tarih>.txt
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "dagilim_kapi"
SECIM = (pd.Timestamp("2010-07-01"), pd.Timestamp("2020-12-31"))
SINAV = (pd.Timestamp("2021-01-01"), pd.Timestamp("2025-12-31"))
MALIYET = 0.004
RASTGELE = 500
MIN_KAYMA = 26
ESIK = 0.99


def simule(vg: pd.DataFrame, hedefler: dict[pd.Timestamp, dict], kapi_acik: pd.Series | None,
           bas: pd.Timestamp, bit: pd.Timestamp) -> tuple[pd.Series, int]:
    """Haftalık değer serisi (bas'tan sonraki ilk dengelemede 1) ve kapı kapalıyken yapılan dengeleme sayısı.
    vg: haftalık getiriler (hisse, altin, fon). kapi_acik None ise kapısız."""
    idx = vg.index[(vg.index >= bas - pd.Timedelta(days=7)) & (vg.index <= bit)]
    tar = [t for t in sorted(hedefler) if t in idx]
    if not tar:
        return pd.Series(dtype=float), 0
    w, V, h, bekleyen, kapali = None, 1.0, None, False, 0
    deger = {}
    for t in idx[idx >= tar[0]]:
        if w is not None:
            r = vg.loc[t].fillna(0.0)
            buyu = {k: w[k] * (1 + r.get(k, 0.0)) for k in w}
            top = sum(buyu.values())
            V *= top
            w = {k: v / top for k, v in buyu.items()} if top else w
        acik = True if kapi_acik is None else bool(kapi_acik.get(t, True))
        yeni = None
        if t in hedefler:
            h = hedefler[t]
            if acik:
                yeni, bekleyen = dict(h), False
            else:
                kapali += 1
                eldeki = w["hisse"] if w else 0.0
                s = min(eldeki, h["hisse"])
                yeni = {"hisse": s, "altin": h["altin"], "fon": 1.0 - s - h["altin"]}
                bekleyen = h["hisse"] > eldeki + 1e-12
        elif bekleyen and acik and h is not None:
            ek = min(h["hisse"] - w["hisse"], w["fon"])
            yeni = {**w, "hisse": w["hisse"] + ek, "fon": w["fon"] - ek}
            bekleyen = False
        if yeni is not None:
            eski = w or {k: 0.0 for k in yeni}
            if w is not None:
                V *= 1 - MALIYET * 0.5 * sum(abs(yeni[k] - eski.get(k, 0.0)) for k in yeni)
            w = yeni
        deger[t] = V
    return pd.Series(deger), kapali


def en_buyuk_dusus(s: pd.Series) -> float | None:
    s = s.dropna()
    return float((s / s.cummax() - 1).min()) if len(s) > 1 else None


def kaydir(kapi: pd.Series, k: int) -> pd.Series:
    return pd.Series(np.roll(kapi.to_numpy(), k), index=kapi.index)


def rastgele_yuzdelik(vg, hedefler, kapi, bas, bit, deger: float | None, rng) -> float | None:
    from src import adil_test as at

    n = len(kapi)
    if deger is None or n < 3 * MIN_KAYMA:
        return None
    ys = []
    for k in rng.integers(MIN_KAYMA, n - MIN_KAYMA, RASTGELE):
        y = at.yillik(simule(vg, hedefler, kaydir(kapi, int(k)), bas, bit)[0], bas, bit)
        if y is not None:
            ys.append(y)
    return float((np.array(ys) < deger).mean()) if ys else None


def karar(secim: dict, sinav: dict, yuzdelik: float | None) -> tuple[bool, list[tuple[str, bool]]]:
    def ustun(d):
        return d.get("kapili") is not None and d.get("kapisiz") is not None and d["kapili"] > d["kapisiz"]
    kos = [("Seçim döneminde kapılı daha yüksek yıllık getiri", ustun(secim)),
           ("Sınavda kapılı daha yüksek yıllık getiri", ustun(sinav)),
           (f"Sınavda rastgele kapıların %{ESIK*100:.0f}'undan iyi", yuzdelik is not None and yuzdelik >= ESIK)]
    return all(g for _, g in kos), kos


def main() -> int:
    import borsapy as bp

    from src import adil_test as at
    from src import dogruluk as dg
    from src import katilim_fonu, teknik, vergi
    from src import toplam_getiri as tg
    from src.birlesik_test import DAGILIM, reel_faiz, rejim
    from src.temel_skor import kurallari_oku

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] dagilim_kapi için ön kayıt yok (config/on_kayit.yaml)", file=sys.stderr)
        return 1
    kural = kurallari_oku()["geri_test"]
    evren = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
    fiyatlar, endeks, enflasyon, katki, _ = tg.uzun_veri_toplam(evren, "2008-01-01")
    endeks = endeks[endeks.index <= SINAV[1]]
    idx = endeks.index
    fiyatlar = {k: v[v.index <= SINAV[1]] for k, v in fiyatlar.items() if len(v)}
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx)
    tutar = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx, columns=kapanis.columns)
    tutar_ort = tutar.rolling(26, min_periods=13).mean()
    katki = katki.reindex(index=idx, columns=kapanis.columns).fillna(0.0)
    tufe = enflasyon.reindex(idx, method="ffill")
    faiz = None
    try:
        f = bp.TCMB().history("policy", period="max")
        sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
        faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna()
        faiz.index = pd.to_datetime(faiz.index).tz_localize(None)
        faiz = faiz.sort_index()
    except Exception as e:
        print(f"[uyari] politika faizi: {e}", file=sys.stderr)
    fon_kod, fon = katilim_fonu.seri(kural.get("nakit_fon_kodu") or "otomatik", "2010-01-01")
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    altin = at._gunluk_haftalik(bp.FX("gram-altin").history(start="2008-01-01")["Close"]).reindex(idx, method="ffill")
    t_ay = bp.Inflation().tufe(start="2008-01-01")
    t_ay.index = pd.to_datetime(t_ay.index).tz_localize(None)
    reel = reel_faiz(faiz, pd.to_numeric(t_ay.sort_index()["YearlyInflation"], errors="coerce") / 100, idx)
    w_end = pd.DataFrame(0.0, index=idx, columns=kapanis.columns)
    for t in idx:
        ev = at.likit_evren(tutar_ort, kapanis, t, at.LIKIT)
        if ev:
            v = tutar_ort.loc[t, ev]
            w_end.loc[t, ev] = (v / v.sum()).values
    bist_tr = tg.endeks_toplam(endeks, katki, w_end.shift(1))
    vg = pd.DataFrame({"hisse": bist_tr.pct_change(fill_method=None), "altin": altin.pct_change(fill_method=None),
                       "fon": fon_r}, index=idx)
    ort = teknik.ortalama_40h(endeks, 40)
    kapi = (endeks > ort).where(ort.notna(), True).astype(bool)

    tarihler = at.dengeleme_tarihleri(idx, SECIM[0], SINAV[1])
    hedefler = {t: DAGILIM[rejim(reel.get(t))] for t in tarihler}
    sonuc, olcu, kapali = {}, {}, {}
    for donem, (a, b) in (("secim", SECIM), ("sinav", SINAV)):
        for ad, kp in (("kapisiz", None), ("kapili", kapi)):
            s, n = simule(vg, hedefler, kp, a, b)
            sonuc[(donem, ad)] = s
            o = at.olc(s, tufe, a, b) if len(s) else {}
            o["dusus"] = en_buyuk_dusus(s)
            olcu[(donem, ad)] = o
            kapali[(donem, ad)] = n
    yil = {d: {ad: olcu[(d, ad)].get("yillik") for ad in ("kapisiz", "kapili")} for d in ("secim", "sinav")}
    yzd = rastgele_yuzdelik(vg, hedefler, kapi, *SINAV, yil["sinav"]["kapili"], np.random.default_rng(2026))
    gecti, kos = karar(yil["secim"], yil["sinav"], yzd)
    kapi_kapali_oran = float((~kapi.loc[SECIM[0]:SINAV[1]]).mean())
    rejimler = pd.Series([rejim(reel.get(t)) for t in tarihler]).value_counts().to_dict()

    y = at._y
    gun = date.today().isoformat()
    ozet = [f"Dağılım kuralı kapılı mı kapısız mı (2010-2025, ön kayıt dagilim_kapi): "
            + ("KAPI BAĞLANABİLİR" if gecti else "KAPISIZ KALIR"),
            f"Seçim 2010-07 – 2020: kapısız {y(yil['secim']['kapisiz'])}/yıl, kapılı {y(yil['secim']['kapili'])}/yıl "
            f"(en büyük düşüş {y(olcu[('secim','kapisiz')].get('dusus'))} / {y(olcu[('secim','kapili')].get('dusus'))})",
            f"Sınav 2021-2025: kapısız {y(yil['sinav']['kapisiz'])}/yıl, kapılı {y(yil['sinav']['kapili'])}/yıl "
            f"(en büyük düşüş {y(olcu[('sinav','kapisiz')].get('dusus'))} / {y(olcu[('sinav','kapili')].get('dusus'))})",
            f"Kapılı sınavda rastgele kaydırılmış kapıların {y(yzd, False)}'inden iyi (eşik %99)",
            "Şartlar: " + "; ".join(f"{'✓' if g else '✗'} {m}" for m, g in kos),
            f"Kapı kapalı dengeleme: seçimde {kapali[('secim','kapili')]}, sınavda {kapali[('sinav','kapili')]}; "
            f"haftaların %{kapi_kapali_oran*100:.0f}'inde kapı kapalı. Reel faiz rejimleri: {rejimler}",
            "Ekran önerisi: " + ("kapı kapalıyken dağılımın hisse payı fonda bekler, tek talimat olarak gösterilir."
                                 if gecti else "dağılım hedefi tek talimattır; kapı dağılım için yalnızca bilgi işaretidir."),
            f"Veri: hisse BIST 100 toplam getiri tahmini, altın gram altın, fon {fon_kod or 'politika faizi %85'}; "
            "2010 öncesi reel faiz yoksa 'normal'. Canlıya onaysız geçmez.",
            "Yatırım tavsiyesi değildir."]
    satir = ["| Dönem | Varyant | Yıllık | Reel | En büyük düşüş | Kapalı dengeleme |", "|---|---|---|---|---|---|"]
    for (d, ad), o in olcu.items():
        satir.append(f"| {'Seçim 2010-07 – 2020' if d == 'secim' else 'Sınav 2021-2025'} | {ad} | {y(o.get('yillik'))} | "
                     f"{y(o.get('reel'))} | {y(o.get('dusus'))} | {kapali[(d, ad)]} |")
    metin = "# Dağılım kuralı: piyasa kapılı ve kapısız\n\n" + "\n".join(f"- {o}" for o in ozet) + "\n\n" + "\n".join(satir) + "\n"
    (KOK / "raporlar").mkdir(exist_ok=True)
    (KOK / "raporlar" / f"dagilim_kapi_{gun}.md").write_text(metin, encoding="utf-8")
    (KOK / "raporlar" / f"dagilim_kapi_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
