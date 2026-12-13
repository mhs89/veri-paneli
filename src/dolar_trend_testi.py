"""Ön kayıt dolar_trend (Mustafa 13.12.2026: 'Önce veri, sonra test').

Kural U: BIST 100'ün dolar bazlı ay sonu kapanışı 10 aylık ortalamasının altındaysa hisse payının yarısı USD'ye
geçer; ay sonu kapanışı ortalamanın üstüne çıkınca USD'deki pay hisseye döner. İşlem bir hafta sonraki kapanışta.
Taban T: canlı dağılım kuralı aynen (reel faize göre hisse/altın/katılım fonu, Ocak ve Temmuz dengeleme).
Fark: eski 'piyasa kapısı' (dagilim_kapi, rastgele %36) TL bazlı, haftalık, 40 hafta ortalamaydı ve yalnız yeni alımı
durduruyordu (satış yok); U dolar bazlı, aylık ve gerçekten hisse satıp dolara geçiyor.
Veri sabit kopyadan (src/veri_kopyasi.py), model_testi ile aynı fiyat paketi.

    python -m src.dolar_trend_testi   -> raporlar/dolar_trend_ozet_<tarih>.txt
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "dolar_trend"
VERI_BAS = "2008-01-01"
SECIM = (pd.Timestamp("2010-07-01"), pd.Timestamp("2020-12-31"))
SINAV = (pd.Timestamp("2021-01-01"), pd.Timestamp("2025-12-31"))
TUM = (SECIM[0], SINAV[1])
ON_YIL = (pd.Timestamp("2016-01-01"), pd.Timestamp("2025-12-31"))
MALIYET = 0.004
RASTGELE = 500
MIN_KAYMA = 26
ORT_AY = 10
GETIRI_PAYI = 0.01   # ön kayıt: yıllık getiri T'nin en çok 1 puan altında olabilir


def ay_sonu_durumu(usd_endeks: pd.Series, idx: pd.DatetimeIndex, ay: int = ORT_AY) -> pd.Series:
    """Haftalık seri: True = hisse yarıya inmiş (USD'de). Karar ayın son haftalık kapanışında, işlem bir hafta sonra."""
    s = usd_endeks.reindex(idx).dropna()
    aylik = s.groupby([s.index.year, s.index.month]).tail(1)
    ort = aylik.rolling(ay, min_periods=ay).mean()
    karar = (aylik < ort).where(ort.notna(), False).astype(bool)
    return karar.reindex(idx).ffill().fillna(False).astype(bool).shift(1, fill_value=False).astype(bool)


def hedef(h: dict, acik: bool) -> dict:
    yari = h["hisse"] * 0.5 if acik else 0.0
    return {"hisse": h["hisse"] - yari, "altin": h["altin"], "fon": h["fon"], "usd": yari}


def simule(vg: pd.DataFrame, hedefler: dict, bas, bit, durum: pd.Series | None = None) -> pd.Series:
    """Haftalık değer serisi. vg kolonları: hisse, altin, fon, usd (haftalık getiri)."""
    idx = vg.index[(vg.index >= bas - pd.Timedelta(days=7)) & (vg.index <= bit)]
    tar = [t for t in sorted(hedefler) if t in idx]
    if not tar:
        return pd.Series(dtype=float)
    R = vg.reindex(idx).fillna(0.0)
    w, V, eski, deger = None, 1.0, False, {}
    for t in idx[idx >= tar[0]]:
        if w is not None:
            r = R.loc[t]
            buyu = {a: x * (1 + r[a]) for a, x in w.items()}
            top = sum(buyu.values())
            V *= top
            w = {a: x / top for a, x in buyu.items()} if top else w
        acik = bool(durum.get(t, False)) if durum is not None else False
        yeni = None
        if t in hedefler:
            yeni = hedef(hedefler[t], acik)
        elif w is not None and acik != eski:
            yeni = dict(w)
            if acik:
                yeni["usd"] += yeni["hisse"] * 0.5
                yeni["hisse"] *= 0.5
            else:
                yeni["hisse"] += yeni["usd"]
                yeni["usd"] = 0.0
        if yeni is not None:
            if w is not None:
                V *= 1 - MALIYET * 0.5 * sum(abs(yeni[a] - w.get(a, 0.0)) for a in yeni)
            w = yeni
        eski = acik
        deger[t] = V
    return pd.Series(deger)


def kaydir(s: pd.Series, k: int) -> pd.Series:
    return pd.Series(np.roll(s.to_numpy(), k), index=s.index)


def calmar(o: dict) -> float | None:
    y, d = o.get("yillik"), o.get("dusus")
    return y / abs(d) if y is not None and d else None


def rastgele(vg, hedefler, durum: pd.Series, deger_c, deger_y, rng, olc) -> tuple[float | None, float | None]:
    """Durum serisi dairesel kaydırılır (geçiş sayısı ve süreler korunur); TUM dönemde Calmar ve getiri yüzdeliği."""
    n = len(durum)
    if deger_c is None or n < 3 * MIN_KAYMA:
        return None, None
    cs, ys = [], []
    for k in rng.integers(MIN_KAYMA, n - MIN_KAYMA, RASTGELE):
        o = olc(simule(vg, hedefler, *TUM, durum=kaydir(durum, int(k))), *TUM)
        if calmar(o) is not None:
            cs.append(calmar(o))
            ys.append(o["yillik"])
    if not cs:
        return None, None
    return float((np.array(cs) < deger_c).mean()), float((np.array(ys) < deger_y).mean())


def sinif(gecti: bool, yzd: float | None) -> str:
    if not gecti or yzd is None or yzd < 0.90:
        return "ELENİR"
    return "CANLIYA ADAY" if yzd >= 0.95 else "İZLEMEDE (12 ay)"


def main() -> int:
    import borsapy as bp

    from src import adil_test as at
    from src import dogruluk as dg
    from src import model_testi as mt
    from src import sinyal_testi as st
    from src import toplam_getiri as tg
    from src import veri_kopyasi as vk
    from src import vergi
    from src.birlesik_test import DAGILIM, reel_faiz, rejim
    from src.temel_skor import kurallari_oku

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] dolar_trend için ön kayıt yok", file=sys.stderr)
        return 1
    kural = kurallari_oku()["geri_test"]

    def _fiyat_indir():   # model_testi ile birebir aynı üretici: aynı kopya dosyasını paylaşır
        ev = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
        f, e, enf, kat, bil = tg.uzun_veri_toplam(ev, VERI_BAS)
        return {"evren": ev, "fiyatlar": f, "endeks": e, "enflasyon": enf, "katki": kat, "bilgi": bil,
                "cikislar": dict(st.CIKISLAR)}

    paket, _ = vk.al("model_fiyat", _fiyat_indir)
    faiz, fon_kod, fon, altin_g = vk.al("model_diger", lambda: mt._faiz_fon_altin(bp, kural))[0]
    usd_g = vk.al("kur_usd", lambda: at._gunluk_haftalik(bp.FX("USD").history(start=VERI_BAS)["Close"]))[0]

    def _tufe():
        t = bp.Inflation().tufe(start=VERI_BAS)
        t.index = pd.to_datetime(t.index).tz_localize(None)
        return t.sort_index()
    t_ay = vk.al("tufe_ay", _tufe)[0]

    endeks = paket["endeks"]
    endeks = endeks[endeks.index <= SINAV[1]]
    idx = endeks.index
    fiyatlar = {k: v[v.index <= SINAV[1]] for k, v in paket["fiyatlar"].items() if len(v)}
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx)
    tutar = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx, columns=kapanis.columns)
    tutar_ort = tutar.rolling(26, min_periods=13).mean()
    katki = paket["katki"].reindex(index=idx, columns=kapanis.columns).fillna(0.0)
    tufe = paket["enflasyon"].reindex(idx, method="ffill")
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    altin = altin_g.reindex(idx, method="ffill") if altin_g is not None else None
    usd = usd_g.reindex(idx, method="ffill") if usd_g is not None else None

    gun = date.today().isoformat()
    (KOK / "raporlar").mkdir(exist_ok=True)
    hatalar = [ad for ad, s in (("gram altın", altin), ("USD", usd))
               if s is None or s.dropna().empty or s.dropna().index[0] > pd.Timestamp(VERI_BAS) + pd.Timedelta(days=60)]
    if fon_r.loc[SECIM[0]:].isna().any():
        hatalar.append("fon")
    if hatalar:
        ozet = [f"Dolar trend testi: VERİ HATASI, sonuç yok (eksik: {', '.join(hatalar)}).", vk.satir(),
                "Yatırım tavsiyesi değildir."]
        (KOK / "raporlar" / f"dolar_trend_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
        print("\n".join(ozet))
        return 1

    reel = reel_faiz(faiz, pd.to_numeric(t_ay["YearlyInflation"], errors="coerce") / 100, idx)
    w_end = pd.DataFrame(0.0, index=idx, columns=kapanis.columns)
    for t in idx:
        ev = at.likit_evren(tutar_ort, kapanis, t, at.LIKIT)
        if ev:
            v = tutar_ort.loc[t, ev]
            w_end.loc[t, ev] = (v / v.sum()).values
    bist_tr = tg.endeks_toplam(endeks, katki, w_end.shift(1))
    vg = pd.DataFrame({"hisse": bist_tr.pct_change(fill_method=None), "altin": altin.pct_change(fill_method=None),
                       "fon": fon_r, "usd": usd.pct_change(fill_method=None)}, index=idx)
    durum = ay_sonu_durumu(endeks / usd, idx)
    tarihler = at.dengeleme_tarihleri(idx, SECIM[0], SINAV[1])
    hedefler = {t: DAGILIM[rejim(reel.get(t))] for t in tarihler}

    olcu = {}
    for donem, (a, b) in (("secim", SECIM), ("sinav", SINAV), ("tum", TUM), ("on_yil", ON_YIL)):
        for ad, d in (("T", None), ("U", durum)):
            s = simule(vg, hedefler, a, b, durum=d)
            olcu[(donem, ad)] = at.olc(s, tufe, a, b) if len(s) else {}
    yzd_c, yzd_y = rastgele(vg, hedefler, durum, calmar(olcu[("tum", "U")]), olcu[("tum", "U")].get("yillik"),
                            np.random.default_rng(2026), lambda s, a, b: at.olc(s, tufe, a, b) if len(s) else {})

    def kos(donem):
        u, t_ = olcu[(donem, "U")], olcu[(donem, "T")]
        if not u or not t_ or None in (u.get("dusus"), t_.get("dusus"), u.get("yillik"), t_.get("yillik")):
            return False
        return u["dusus"] > t_["dusus"] and u["yillik"] >= t_["yillik"] - GETIRI_PAYI

    k1, k2 = kos("secim"), kos("sinav")
    karar = sinif(k1 and k2, yzd_c)
    y = at._y
    d_tum = durum.loc[TUM[0]:TUM[1]]
    gecis = int((d_tum.astype(int).diff().abs() == 1).sum())

    def sat(ad):
        o = olcu
        return (f"seçim {y(o[('secim', ad)].get('yillik'))} (düşüş {y(o[('secim', ad)].get('dusus'))}), "
                f"sınav {y(o[('sinav', ad)].get('yillik'))} (düşüş {y(o[('sinav', ad)].get('dusus'))}), "
                f"2010-25 {y(o[('tum', ad)].get('yillik'))} (düşüş {y(o[('tum', ad)].get('dusus'))}), "
                f"son 10 yıl {y(o[('on_yil', ad)].get('yillik'))}")
    ozet = [f"Dolar trend U (ön kayıt dolar_trend): {karar}; şartlar seçim {'✓' if k1 else '✗'}, sınav {'✓' if k2 else '✗'}, "
            f"rastgele yüzdelik (getiri/düşüş, 2010-25) {y(yzd_c, False)}, yalnız getiri {y(yzd_y, False)}",
            f"T kuralsız (canlı dağılım): {sat('T')}",
            f"U dolar trend: {sat('U')}",
            f"U {gecis} geçiş yaptı (2010-07–2025), haftaların %{d_tum.mean()*100:.0f}'inde hisse yarıda.",
            "Eski piyasa kapısından farkı: dolar bazlı, aylık, 10 ay ortalama ve gerçekten satış (kapı TL, haftalık, yalnız alımı durduruyordu, rastgele %36).",
            f"Veri: hisse ayağı BIST 100 toplam getiri tahmini, USD faizsiz (borsapy), altın gram, fon {fon_kod or 'politika faizi %85'}; "
            f"maliyet el değiştiren payın %{MALIYET*100:.1f}'ü; 2008-2025 haftalık.",
            vk.satir(),
            "Canlıya onaysız geçmez. Yatırım tavsiyesi değildir."]
    tablo = ["| Dönem | Kural | Yıllık | Reel | 12 ay reel %10+ | En büyük düşüş |", "|---|---|---|---|---|---|"]
    for (d, ad), o in olcu.items():
        tablo.append(f"| {d} | {ad} | {y(o.get('yillik'))} | {y(o.get('reel'))} | {y(o.get('acik_fark'), False)} | {y(o.get('dusus'))} |")
    (KOK / "raporlar" / f"dolar_trend_{gun}.md").write_text("# Dolar trend\n\n" + "\n".join(f"- {o}" for o in ozet)
                                                           + "\n\n" + "\n".join(tablo) + "\n", encoding="utf-8")
    (KOK / "raporlar" / f"dolar_trend_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
