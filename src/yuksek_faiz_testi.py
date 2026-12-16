"""Dağılım: reel faiz çok yüksekken düşük hisse basamağı. Ön kayıt config/on_kayit.yaml, yuksek_faiz_basamagi (16.12.2026).

T canlı kural (birlesik_test.DAGILIM, Ocak/Temmuz). Y: dengeleme günü reel >= %10 ise %25 hisse/%25 altın/%50 fon.
Y8 (bilgi): eşik %8. Rastgele kıyas: haftalık 'reel >= %10' serisi 500 kez dairesel kaydırılır.

    python -m src.yuksek_faiz_testi -> raporlar/yuksek_faiz_<tarih>.md, raporlar/yuksek_faiz_ozet_<tarih>.txt
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "yuksek_faiz_basamagi"
SECIM = (pd.Timestamp("2010-07-01"), pd.Timestamp("2020-12-31"))
SINAV = (pd.Timestamp("2021-01-01"), pd.Timestamp("2025-12-31"))
TUM = (SECIM[0], SINAV[1])
ON_YIL = (pd.Timestamp("2016-01-01"), pd.Timestamp("2025-12-31"))
MALIYET = 0.004
RASTGELE = 500
MIN_KAYMA = 26
COK_YUKSEK = {"hisse": 0.25, "altin": 0.25, "fon": 0.50}
ESIK_Y, ESIK_Y8 = 0.10, 0.08
VARLIK = ("hisse", "altin", "fon")


def hedefler_kur(tarihler, reel: pd.Series, dagilim: dict, rejim, cok: pd.Series | None) -> dict:
    """Dengeleme günü hedefi: cok (bool seri) o gün True ise COK_YUKSEK, değilse canlı rejim."""
    out = {}
    for t in tarihler:
        if cok is not None and bool(cok.get(t, False)):
            out[t] = dict(COK_YUKSEK)
        else:
            out[t] = dict(dagilim[rejim(reel.get(t))])
    return out


def simule(vg: pd.DataFrame, hedefler: dict, bas, bit) -> pd.Series:
    """Haftalık değer (ilk dengelemede 1); yalnız dengeleme günlerinde hedefe dönülür."""
    idx = vg.index[(vg.index >= bas - pd.Timedelta(days=7)) & (vg.index <= bit)]
    tar = [t for t in sorted(hedefler) if t in idx]
    if not tar:
        return pd.Series(dtype=float)
    R = vg.reindex(idx).fillna(0.0)
    w, V, deger = None, 1.0, {}
    for t in idx[idx >= tar[0]]:
        if w is not None:
            r = R.loc[t]
            buyu = {a: x * (1 + r[a]) for a, x in w.items()}
            top = sum(buyu.values())
            V *= top
            w = {a: x / top for a, x in buyu.items()} if top else w
        if t in hedefler:
            yeni = hedefler[t]
            if w is not None:
                V *= 1 - MALIYET * 0.5 * sum(abs(yeni[a] - w.get(a, 0.0)) for a in yeni)
            w = dict(yeni)
        deger[t] = V
    return pd.Series(deger)


def oynaklik(s: pd.Series, bas, bit) -> float | None:
    r = s[(s.index >= bas) & (s.index <= bit)].pct_change().dropna()
    return float(r.std() * np.sqrt(52)) if len(r) > 10 else None


def oran(o: dict) -> float | None:
    y, d = o.get("yillik"), o.get("dusus")
    return y / abs(d) if y is not None and d else None


def kaydir(s: pd.Series, k: int) -> pd.Series:
    return pd.Series(np.roll(s.to_numpy(), k), index=s.index)


def sinif(gecti: bool, yzd: float | None) -> str:
    if not gecti or yzd is None or yzd < 0.90:
        return "ELENİR"
    return "CANLIYA ADAY" if yzd >= 0.95 else "İZLEMEDE (12 ay)"


def donemler(acik: list[pd.Timestamp]) -> str:
    return ", ".join(f"{t:%Y-%m}" for t in acik) if acik else "hiç"


def main() -> int:
    import borsapy as bp

    from src import adil_test as at
    from src import dogruluk as dg
    from src import katilim_fonu, vergi
    from src import toplam_getiri as tg
    from src.birlesik_test import DAGILIM, reel_faiz, rejim
    from src.temel_skor import kurallari_oku

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] yuksek_faiz_basamagi için ön kayıt yok", file=sys.stderr)
        return 1
    kural = kurallari_oku()["geri_test"]
    evren = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
    fiyatlar, endeks_tam, enflasyon, katki, _ = tg.uzun_veri_toplam(evren, "2008-01-01")
    endeks = endeks_tam[endeks_tam.index <= SINAV[1]]
    idx = endeks.index
    fiyatlar = {k: v[v.index <= SINAV[1]] for k, v in fiyatlar.items() if len(v)}
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx)
    tutar = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx, columns=kapanis.columns)
    tutar_ort = tutar.rolling(26, min_periods=13).mean()
    katki = katki.reindex(index=idx, columns=kapanis.columns).fillna(0.0)
    tufe = enflasyon.reindex(idx, method="ffill")

    faiz, faiz_kaynak = None, "borsapy TCMB"
    try:
        f = bp.TCMB().history("policy", period="max")
        sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
        faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna()
        faiz.index = pd.to_datetime(faiz.index).tz_localize(None)
        faiz = faiz.sort_index()
    except Exception as e:
        print(f"[uyari] politika faizi: {e}", file=sys.stderr)
    if faiz is None or faiz.empty:
        yol = KOK / "data" / "faiz_evds.csv"
        if yol.exists():
            fe = pd.read_csv(yol, parse_dates=["Tarih"]).set_index("Tarih").sort_index()
            faiz, faiz_kaynak = pd.to_numeric(fe["politika"], errors="coerce").dropna(), "EVDS politika"
    fon_kod, fon = katilim_fonu.seri(kural.get("nakit_fon_kodu") or "otomatik", "2010-01-01")
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    altin = at._gunluk_haftalik(bp.FX("gram-altin").history(start="2008-01-01")["Close"]).reindex(idx, method="ffill")

    hatalar = []
    if altin.dropna().empty or altin.dropna().index[0] > SECIM[0] + pd.Timedelta(days=14):
        hatalar.append("gram altın")
    if fon_r.loc[SECIM[0]:].isna().any():
        hatalar.append("fon")
    if faiz is None or faiz.empty:
        hatalar.append("politika faizi")
    gun = date.today().isoformat()
    (KOK / "raporlar").mkdir(exist_ok=True)
    ozet_yol = KOK / "raporlar" / f"yuksek_faiz_ozet_{gun}.txt"
    if hatalar:
        ozet = [f"Yüksek faiz basamağı testi: VERİ HATASI, sonuç yok (eksik: {', '.join(hatalar)}).",
                "Yatırım tavsiyesi değildir."]
        ozet_yol.write_text("\n".join(ozet) + "\n", encoding="utf-8")
        print("\n".join(ozet))
        return 1

    t_ay = bp.Inflation().tufe(start="2008-01-01")
    t_ay.index = pd.to_datetime(t_ay.index).tz_localize(None)
    tufe_y = pd.to_numeric(t_ay.sort_index()["YearlyInflation"], errors="coerce") / 100
    reel = reel_faiz(faiz, tufe_y, idx)
    reel_son = reel_faiz(faiz, tufe_y, endeks_tam.index).dropna()
    w_end = pd.DataFrame(0.0, index=idx, columns=kapanis.columns)
    for t in idx:
        ev = at.likit_evren(tutar_ort, kapanis, t, at.LIKIT)
        if ev:
            v = tutar_ort.loc[t, ev]
            w_end.loc[t, ev] = (v / v.sum()).values
    bist_tr = tg.endeks_toplam(endeks, katki, w_end.shift(1))
    vg = pd.DataFrame({"hisse": bist_tr.pct_change(fill_method=None), "altin": altin.pct_change(fill_method=None),
                       "fon": fon_r}, index=idx)

    tarihler = at.dengeleme_tarihleri(idx, SECIM[0], SINAV[1])
    cok10 = (reel >= ESIK_Y).fillna(False)
    cok8 = (reel >= ESIK_Y8).fillna(False)
    hed = {"T": hedefler_kur(tarihler, reel, DAGILIM, rejim, None),
           "Y": hedefler_kur(tarihler, reel, DAGILIM, rejim, cok10),
           "Y8": hedefler_kur(tarihler, reel, DAGILIM, rejim, cok8)}
    olcu, seri = {}, {}
    for ad, h in hed.items():
        s_tum = simule(vg, h, *TUM)
        seri[ad] = s_tum
        for donem, (a, b) in (("secim", SECIM), ("sinav", SINAV), ("tum", TUM), ("on_yil", ON_YIL)):
            s = simule(vg, h, a, b)
            o = at.olc(s, tufe, a, b) if len(s) else {}
            o["oyn"] = oynaklik(s, a, b) if len(s) else None
            olcu[(donem, ad)] = o

    # rastgele: haftalık durum serisini kaydır, hedefleri yeniden kur, tüm dönemde getiri/|düşüş|
    rng = np.random.default_rng(2026)
    durum = cok10.loc[(cok10.index >= TUM[0] - pd.Timedelta(days=7)) & (cok10.index <= TUM[1])]
    n = len(durum)
    deger_o, deger_y = oran(olcu[("tum", "Y")]), olcu[("tum", "Y")].get("yillik")
    oranlar, getiriler = [], []
    for k in rng.integers(MIN_KAYMA, n - MIN_KAYMA, RASTGELE):
        kd = kaydir(durum, int(k))
        s = simule(vg, hedefler_kur(tarihler, reel, DAGILIM, rejim, kd), *TUM)
        o = {"yillik": at.yillik(s, *TUM), "dusus": at.en_buyuk_dusus(s, *TUM)}
        if oran(o) is not None:
            oranlar.append(oran(o))
            getiriler.append(o["yillik"])
    yzd = float((np.array(oranlar) < deger_o).mean()) if oranlar and deger_o is not None else None
    yzd_g = float((np.array(getiriler) < deger_y).mean()) if getiriler and deger_y is not None else None

    acik10 = [t for t in tarihler if bool(cok10.get(t, False))]
    acik8 = [t for t in tarihler if bool(cok8.get(t, False))]

    def gecis(acik):
        b = [t in acik for t in tarihler]
        return sum(1 for i in range(1, len(b)) if b[i] != b[i - 1]) + (1 if b and b[0] else 0)

    def kotu_degil(donem):
        a, b = olcu[(donem, "Y")].get("dusus"), olcu[(donem, "T")].get("dusus")
        return a is not None and b is not None and a >= b - 1e-12

    def getiri_ok(donem):
        a, b = olcu[(donem, "Y")].get("yillik"), olcu[(donem, "T")].get("yillik")
        return a is not None and b is not None and a >= b - 0.01 - 1e-12

    m1 = kotu_degil("tum") and kotu_degil("sinav")
    m2 = getiri_ok("secim") and getiri_ok("sinav")
    if len(acik10) < 2:
        karar = "YETERSİZ ÖRNEK (karar yok, kural değişmez)"
    else:
        karar = sinif(m1 and m2, yzd)

    y = at._y

    def sat(ad):
        o = olcu
        return (f"seçim {y(o[('secim', ad)].get('yillik'))}, sınav {y(o[('sinav', ad)].get('yillik'))}, "
                f"tüm {y(o[('tum', ad)].get('yillik'))} (reel {y(o[('tum', ad)].get('reel'))}), "
                f"10 yıl {y(o[('on_yil', ad)].get('yillik'))}; en büyük düşüş tüm {y(o[('tum', ad)].get('dusus'))} "
                f"/ sınav {y(o[('sinav', ad)].get('dusus'))}; oynaklık tüm {y(o[('tum', ad)].get('oyn'), False)}")
    hafta10 = float(cok10.loc[TUM[0]:TUM[1]].mean())
    ozet = [f"Yüksek faiz basamağı (ön kayıt yuksek_faiz_basamagi): Y {karar}",
            f"T canlı kural: {sat('T')}",
            f"Y (reel >= %10 -> 25/25/50): {sat('Y')}",
            f"Y8 bilgi (reel >= %8): {sat('Y8')}",
            f"Y devreye girdiği dengelemeler: {donemler(acik10)} ({len(acik10)} kez, {gecis(acik10)} geçiş); "
            f"haftaların %{hafta10*100:.0f}'inde reel >= %10. Y8: {donemler(acik8)} ({len(acik8)} kez)",
            f"Ölçüt: düşüş T'den kötü değil {'✓' if m1 else '✗'}, getiri en çok 1 puan geride {'✓' if m2 else '✗'}; "
            f"rastgele yüzdelik (getiri/düşüş) {y(yzd, False)}, yalnız getiri {y(yzd_g, False)}",
            f"Son bilinen reel faiz ({reel_son.index[-1]:%Y-%m-%d}): {y(float(reel_son.iloc[-1]))} (bilgi, 2026 testte yok)"
            if len(reel_son) else "Son bilinen reel faiz: yok",
            f"Veri: hisse BIST 100 toplam getiri tahmini, altın gram altın, fon {fon_kod or 'politika faizi %85'}, "
            f"faiz {faiz_kaynak}, TÜFE borsapy; 2008-2025 haftalık.",
            "Hiçbiri canlıya onaysız geçmez. Yatırım tavsiyesi değildir."]
    tablo = ["| Dönem | Varyant | Yıllık | Reel | Düşüş | Oynaklık |", "|---|---|---|---|---|---|"]
    for (d, ad), o in olcu.items():
        tablo.append(f"| {d} | {ad} | {y(o.get('yillik'))} | {y(o.get('reel'))} | {y(o.get('dusus'))} | {y(o.get('oyn'), False)} |")
    reel_tablo = ["| Dengeleme | Reel faiz | T bandı |", "|---|---|---|"]
    for t in tarihler:
        reel_tablo.append(f"| {t:%Y-%m} | {y(reel.get(t))} | {rejim(reel.get(t))} |")
    metin = ("# Dağılım: yüksek reel faiz basamağı\n\n" + "\n".join(f"- {o}" for o in ozet) + "\n\n"
             + "\n".join(tablo) + "\n\n" + "\n".join(reel_tablo) + "\n")
    (KOK / "raporlar" / f"yuksek_faiz_{gun}.md").write_text(metin, encoding="utf-8")
    ozet_yol.write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
