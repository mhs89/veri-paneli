"""Test sepeti: onarılmış veriyle ölçülen kurgunun ileri kayıttaki kâğıt satırı (kilitli tanım config/ileri_kayit_2027_test_sepeti.yaml).

Kurgu `canli_sepet_onarilmis` testindekidir (en likit 100, zarar filtresi kapalı, yabancı akışı ve analist hedefi nötr); uygulamanın
puanına, listesine, sepetine ve kilitli M2/L2/Q kayıtlarına dokunmaz, kayıtta ayrı alanda durur (`test_sepeti`).
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import dengeleme_kosulu as dk

KOK = Path(__file__).resolve().parent.parent
TANIM = KOK / "config" / "ileri_kayit_2027_test_sepeti.yaml"
ALAN = "test_sepeti"
ORANLAR = ("fk", "pddd", "fd_favok", "roe", "favok_marji", "net_borc_favok", "nakit_donusumu", "cari_oran", "temettu_verimi")
SEPET = "Sepet"
FIYAT_ISTE, FIYAT_SART = 250, 130      # kilitli tanımdaki fiyat_eksikse: yeniden istenen, eksiği seçimi durduran


def tanim(yol: Path = TANIM) -> dict:
    import yaml

    return yaml.safe_load(yol.read_text(encoding="utf-8"))


def _bos(v):
    return None if v is None or (not isinstance(v, (str, list)) and pd.isna(v)) else v


# ----------------------------------------------------------------- puan (testteki kesit, bugünkü veriyle)
def kesit(ev: pd.DataFrame, sira: list[str], olcu: dict[str, pd.DataFrame], gunluk_tl: pd.Series, t: pd.Timestamp,
          sektor_puani, tn: dict) -> pd.DataFrame:
    """sira: işlem tutarına göre en likit hisseler (bağlam). Puan yalnız ilk `havuz` hissenin denetlenmiş rakamı olanlarına."""
    from src import kap_denetimi, metrikler
    from src import model_testi as mt
    from src import temel_skor as ts

    r, kurallar = tn["kural"], tn["puan"]
    eksik = [o for o in (*ORANLAR, "sektor_grubu", "veri_durumu", "kap_bayrak", "kap_kar_degisim") if o not in ev]
    if eksik:       # kaynak bir ölçütü hiç vermediyse nötr sayılıp seçilmesin; sonraki gün yeniden denenir
        raise RuntimeError(f"evren verisinde eksik sütun: {', '.join(eksik)}")
    ev = ev.reindex(sira)
    tam = {k for k in sira[:r["havuz"]] if kap_denetimi.kullanilir_mi(ev.at[k, "veri_durumu"])}
    if len(tam) < tn["en_az_veri"] * r["havuz"]:
        raise RuntimeError(f"denetlenmiş rakamı olan hisse az ({len(tam)}/{r['havuz']})")
    m = {}
    for k in sira:
        f = lambda ad: mt._f(olcu[ad], t, k)
        ema, bayrak = f("ema_ustu"), _bos(ev.at[k, "kap_bayrak"])
        m[k] = {**{o: _bos(ev.at[k, o]) for o in ORANLAR},
                "sektor": _bos(ev.at[k, "sektor"]), "sektor_grubu": _bos(ev.at[k, "sektor_grubu"]), "banka": k in metrikler.BANKALAR,
                "goreceli_guc_26h": f("gg26"), "ema40h_ustunde": None if ema is None else bool(ema),
                "zirve_kirilimi": bool(f("zirve") or 0), "golden_cross": bool(f("golden") or 0), "yillik_oynaklik": f("oynaklik"),
                "ortalama_hacim_tl": _bos(gunluk_tl.get(k)), "kirmizi_bayraklar": bayrak.split("; ") if bayrak else []}
    gp = ts.goreceli_puanlar(pd.DataFrame.from_dict(m, orient="index"), min_grup=kurallar["skor"]["sektor_ici_min_hisse"])
    sat = {}
    for i, k in enumerate(sira[:r["havuz"]]):
        if k not in tam:
            continue
        g = gp.loc[k].to_dict()
        p = ts.grup_puanlari({**m[k], "kirmizi_bayraklar": []}, g)      # ön puan bayraksız (uygulamadaki ve testteki gibi)
        s = ts.degerlendir(k, {**m[k], "makro_sektor_puani": sektor_puani(k)}, kurallar, g)
        gg, ort = m[k]["goreceli_guc_26h"], mt._f(olcu["ort_ustu"], t, k)
        kar = _bos(ev.at[k, "kap_kar_degisim"])
        sat[k] = {"skor": s["skor"], "on_skor": sum(x if x is not None else 3.0 for x in (p["degerleme"], p["kalite"])),
                  "deger_tuzagi": s["deger_tuzagi"], "goreceli_guc_26h": gg, "likit30": i < r["likit30"],
                  "bicak": bool(gg is not None and kar is not None and gg < 0 and ort == 0 and float(kar) < 0)}
    out = pd.DataFrame.from_dict(sat, orient="index")
    out["skor"] = pd.to_numeric(out["skor"], errors="coerce")
    return out


def sec(k: pd.DataFrame, is_sektoru: dict[str, str], r: dict) -> list[str]:
    """Testin seçim zinciri: ön puanla ilk 40, spekülatif hariç puana göre ilk 15, eşik, düşen bıçak, sektör sınırı, 6 + 4."""
    from src.birlesik_strateji import sektorle_sinirla
    from src.birlesik_test import hisse_sec
    from src.tarama import spekulatif_mi

    d = k.loc[k["on_skor"].sort_values(ascending=False).head(r["aday"]).index]
    d = d[d["skor"].notna()]
    d = d[~spekulatif_mi(d)].sort_values("skor", ascending=False, kind="mergesort").head(r["liste"])
    s = d.loc[(d["skor"] >= r["esik"]) & ~d["bicak"], "skor"]
    if s.empty:
        return []
    return hisse_sec(sektorle_sinirla(s, {a: is_sektoru.get(a) for a in s.index}, r["sektorde_en_cok"]),
                     set(k.index[k["likit30"]]), r["likit30_hisse"], r["diger_hisse"])


def _fiyat_iste(kod: str) -> pd.DataFrame | None:
    """Tek hissenin haftalık serisi (toplam_getiri.uzun_veri_toplam ile aynı işlem); yeni hissede None, kaynak vermezse hata."""
    import borsapy as bp

    from src import geri_test, veri
    from src import sinyal_testi as st

    ham = veri._standartlastir(st.uzun_tarihce(bp.Ticker(kod), "2024-01-01", kod))
    if not len(ham):
        raise RuntimeError("boş yanıt")
    return geri_test._haftalik(veri.kurumsal_islem_duzelt(ham, kod)) if len(ham) > 200 else None


def fiyat_tamamla(ev: pd.DataFrame, kapanis: pd.DataFrame, tutar_ort: pd.DataFrame, t: pd.Timestamp, iste=_fiyat_iste,
                  bekle: float = 5.0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """En çok işlem gören hisselerden fiyatı inmemiş olanları yeniden ister (23.12.2026: kaynak istek sınırı koyunca ENKAI
    sessizce düşmüş, yerine başka hisse seçilmişti). Kopya üstünde çalışır; öbür listelerin verisi değişmez."""
    if "hacim_3a_mn_usd" not in ev:
        raise RuntimeError("evren verisinde işlem hacmi yok")
    ust = ev["hacim_3a_mn_usd"].dropna().nlargest(FIYAT_ISTE).index
    eksik = [k for k in ust if k not in kapanis or pd.isna(kapanis.at[t, k])]
    if not eksik:
        return kapanis, tutar_ort
    kapanis, tutar_ort, alinamayan = kapanis.copy(), tutar_ort.copy(), 0
    for k in eksik:
        for deneme in range(3):
            try:
                h = iste(k)
                break
            except Exception:
                h = False
                time.sleep(bekle * (deneme + 1))
        if h is False:
            alinamayan += k in ust[:FIYAT_SART]
        elif h is not None:
            h = h.reindex(kapanis.index)
            kapanis[k], tutar_ort[k] = h["Close"], (h["Close"] * h["Volume"]).rolling(26, min_periods=13).mean()
    if alinamayan:
        raise RuntimeError(f"çok işlem gören {alinamayan} hissenin fiyatı alınamadı")
    return kapanis, tutar_ort


def secim(gun: date, kapanis: pd.DataFrame, endeks: pd.Series, tutar_ort: pd.DataFrame, tn: dict | None = None) -> dict:
    from src import adil_test as at
    from src import birlesik_strateji as bs
    from src import evren
    from src import ileri_kayit as ik
    from src import model_testi as mt
    from src import sektor_durumu as sd

    tn = tn or tanim()
    r, t = tn["kural"], ik.hafta(kapanis.index, gun)
    is_sektoru = bs.sektor_haritasi_guvenli()
    if not is_sektoru:
        raise RuntimeError("sektör haritası alınamadı")
    ev = evren.evren_verisi(tanilama=False)
    kapanis, tutar_ort = fiyat_tamamla(ev, kapanis, tutar_ort, t)
    sira = at.likit_evren(tutar_ort, kapanis, t, r["baglam"])
    k = kesit(ev, sira, mt.fiyat_olculeri(kapanis[sira], endeks), tutar_ort.loc[t] / 5, t,
              lambda kod: sd.sektor_puani(kod)[1], tn)
    x = sec(k, is_sektoru, r)
    her, bos = bs.hisse_orani(len(x), r["hisse_ustu"])
    puanli = k.index[k["skor"].notna()]
    return {"secim": gun.isoformat(), "hafta": t.date().isoformat(), "hisseler": {a: round(her, 4) for a in x}, "fonda": round(bos, 4),
            "skor": {a: round(float(k.at[a, "skor"]), 2) for a in x},
            "havuz": {"likit30": [a for a in puanli if k.at[a, "likit30"]], "diger": [a for a in puanli if not k.at[a, "likit30"]]},
            "sektor": {a: is_sektoru[a] for a in puanli if is_sektoru.get(a)}}


# ----------------------------------------------------------------- kayıt
def ekle(kayit: dict, onceki: list[dict], bugun: date, kapanis, endeks, tutar_ort, tn: dict | None = None, prova: bool = False) -> bool:
    """Aylık kayda satırı yazar. Yarıyılda bir seçilir, arada son seçim taşınır; yazılmış satır ve geçmiş kayıt değişmez."""
    tn = tn or tanim()
    if ALAN in kayit or not dk.tamamlanabilir(kayit, bugun) or (str(kayit["tarih"]) < tn["baslangic"] and not prova):
        return False
    son = max((k[ALAN] for k in onceki if k.get(ALAN) and str(k["tarih"]) < str(kayit["tarih"])), key=lambda s: s["secim"], default=None)
    gun = date.fromisoformat(str(kayit["tarih"]))
    if son and dk.yarim_yil(date.fromisoformat(son["secim"])) == dk.yarim_yil(gun):
        kayit[ALAN] = {a: son[a] for a in ("secim", "hafta", "hisseler", "fonda", "skor")}
    else:
        kayit[ALAN] = secim(gun, kapanis, endeks, tutar_ort, tn)
    return True


# ----------------------------------------------------------------- ölçüm
def _kura(rng, g: dict, havuz: list[str], kod: list[str]) -> list[str]:
    """Aynı sayıda en likit 30 ve diğer hisse."""
    l30 = set(g["havuz"]["likit30"])
    out: list[str] = []
    for taraf in (True, False):
        n = sum((k in l30) == taraf for k in kod)
        if n:
            out += list(rng.choice([k for k in havuz if (k in l30) == taraf], n, replace=False))
    return out


def degerlendir(ks: list[dict], kapanis: pd.DataFrame, endeks: pd.Series, bugun: date, tn: dict | None = None) -> dict:
    """Satırın bugünkü hali; seçim yoksa getiri None. Seçimler `havuz` taşıyan kayıtlardır."""
    from src import ileri_kayit as ik

    tn = tn or tanim()
    secimler = sorted((k for k in ks if "havuz" in (k.get(ALAN) or {}) and pd.Timestamp(k[ALAN]["hafta"]) in kapanis.index),
                      key=lambda k: k[ALAN]["hafta"])
    if not secimler:
        return {"kural": tn["ad"], "baslangic": "2027-01-04", "kalan_ay": ik.IZLEME_AY, "getiri": None, "not": "4 Ocak kaydı bekleniyor"}
    n, rng = int(tn["olcum"]["kura"]), np.random.default_rng(int(tn["olcum"]["tohum"]))
    getiri, sepet, rs, ss, olculen = 1.0, 1.0, np.ones(n), np.ones(n), True
    for i, k in enumerate(secimler):
        g = k[ALAN]
        a = pd.Timestamp(g["hafta"])
        b = pd.Timestamp(secimler[i + 1][ALAN]["hafta"]) if i + 1 < len(secimler) else kapanis.index[-1]
        kod = ik._gecerli(kapanis, g["hisseler"], a, b)
        havuz = ik._gecerli(kapanis, [*g["havuz"]["likit30"], *g["havuz"]["diger"]], a, b)
        r = kapanis.loc[b, havuz] / kapanis.loc[a, havuz] - 1
        getiri *= 1 + (float((kapanis.loc[b, kod] / kapanis.loc[a, kod] - 1).mean()) if kod else 0.0)
        sepet *= 1 + (ik.getiri(kapanis, (k.get("listeler") or {}).get(SEPET) or [], a, b) or 0.0)
        olculen = olculen and bool(kod) and b > a
        for j in range(n if kod else 0):
            rs[j] *= 1 + r[_kura(rng, g, havuz, kod)].mean()
            ss[j] *= 1 + r[ik._rastgele(rng, havuz, kod, g["sektor"])].mean()
    bas, a = date.fromisoformat(secimler[0][ALAN]["secim"]), pd.Timestamp(secimler[0][ALAN]["hafta"])
    gecen = (bugun.year - bas.year) * 12 + bugun.month - bas.month - (bugun.day < bas.day)
    x = getiri - 1
    return {"kural": tn["ad"], "baslangic": bas.isoformat(), "kalan_ay": max(ik.IZLEME_AY - gecen, 0), "getiri": x, "canli_skor": sepet - 1,
            "bist": float(endeks.loc[kapanis.index[-1]] / endeks.loc[a] - 1),
            "rastgele_yuzdelik": float((rs - 1 < x).mean()) if olculen else None,
            "sektor_yuzdelik": float((ss - 1 < x).mean()) if olculen else None}


def hisseleri(ks: list[dict]) -> list[dict]:
    """Raporlar sayfası: son kayıttaki hisseler."""
    s = next((k[ALAN] for k in reversed(ks) if k.get(ALAN)), None)
    if s is None:
        return []
    return [{"kural": tanim()["ad"], "durum": "Yalnız kâğıtta", "tarih": s["hafta"],
             "hisseler": [{"kod": k, "skor": s["skor"].get(k)} for k in sorted(s["hisseler"], key=lambda k: -(s["skor"].get(k) or 0))]}]


def ozet_satiri(d: dict) -> str:
    if d.get("getiri") is None:
        return f"{d['kural']}: {d.get('not', 'ölçülemedi')}."
    y = lambda v: "–" if v is None else f"%{v * 100:+.1f}".replace(".", ",")
    p = lambda v: "–" if v is None else f"%{v * 100:.0f}"
    return (f"{d['kural']}: {y(d['getiri'])}, uygulamanın sepeti {y(d['canli_skor'])}, BIST 100 {y(d['bist'])}; rastgele yüzdelik "
            f"{p(d['rastgele_yuzdelik'])}, sektör eşli {p(d['sektor_yuzdelik'])}.")
