"""Büyük anlaşma sonrası fiyat ölçümü (ön kayıt: config/on_kayit.yaml, anlasma_fiyat). YALNIZ BİLGİ, tek koşu.

    python -m src.anlasma_fiyat_testi isy 0 6    # İş Yatırım günlük fiyat + sermaye (parça)
    python -m src.anlasma_fiyat_testi sec | rapor 0 6 | kapi    # olaylar, bilançolar, veri kontrolü. Getiri YAZMAZ.
    python -m src.anlasma_fiyat_testi sonuc      # ölçüm (kapı geçtiyse)
Girdi: cikti/kap_*.json (src/anlasma_fiyat_veri.py)
"""
from __future__ import annotations

import json
import sys
import time
from bisect import bisect_left, bisect_right
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from src import kap_anlasma as ka

C = Path("cikti")
SON = pd.Timestamp("2026-12-24")
YIL1 = pd.Timestamp("2025-12-25")
ESIK, AZAMI_ORAN, PENCERE = 0.05, 3.0, (21, 63)
SINIR = pd.Timestamp("2020-03-13")
ELLE_DISI = {"1352116": "YEOTK: yatırım bütçesi, satış değil", "1632197": "YEOTK: kendi projesinin yatırım büyüklüğü",
             "1515312": "ONRYT: eski sözleşmenin büyüklüğü, yeni iş 391.620 USD"}      # bildirim no -> neden (metni okundu, tutar anlaşmanın tutarı değil); getiri görülmeden kapanır
AD = {"DGKLB": "DGNMO", "EFORC": "EFOR", "GUSGR": "TURSG", "IPEKE": "TRENJ", "KOZAA": "TRMET", "KOZAL": "TRALT", "ITTFH": "LRSHO",
      "KARYE": "A1YEN", "KERVT": "BESLR", "MIPAZ": "LYDHO", "PEHOL": "TEHOL", "RHEAG": "ICUGS", "TIRE": "MNDTR", "YKGYO": "KGYO",
      "MRDIN": "OYAKC"}
ISY = "https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/HisseTekil"


def kap() -> tuple[list[dict], dict]:
    oda, fr = {}, {}
    for f in sorted(C.rglob("kap_*.json")):
        d = json.loads(f.read_text())
        oda.update({b["no"]: b for b in d["oda"] if b["metin"] or b["no"] not in oda})
        for k, v in d["fr"].items():
            fr.setdefault(k, {}).update(v)
    return sorted(oda.values(), key=lambda b: (b["zaman"], b["no"])), fr


def tutarli(oda: list[dict]) -> list[dict]:
    """Tutarı okunan bildirimler (piyasa değeri olmadan)."""
    kur = ka._tam_kurlar(pd.Timestamp("2016-12-20"))
    out = []
    for b in oda:
        z = pd.Timestamp(b["zaman"]).to_pydatetime()
        k = ka.hesapla({"no": b["no"], "kod": b["kodlar"][0], "baslik": b["baslik"], "zaman": z}, b["metin"], kur, None, None)
        out.append({**k, "kodlar": b["kodlar"], "zaman": b["zaman"]})
    return out


# ------------------------------------------------------------------ fiyat
def _isy(kod: str) -> pd.DataFrame:
    import httpx
    parca = []
    for a, b in ((2016, 2019), (2020, 2023), (2024, 2026)):
        def al():
            r = httpx.get(ISY, params={"hisse": kod, "startdate": f"01-01-{a}" if a > 2016 else "01-10-2016", "enddate": f"31-12-{b}"},
                          headers={"User-Agent": "Mozilla/5.0"}, timeout=90)
            r.raise_for_status()
            return r.json()["value"]
        parca += ka._yeniden(al, deneme=4, bekle=3)
        time.sleep(0.3)
    d = pd.DataFrame(parca)
    if d.empty:
        return d
    d = d.rename(columns={"HGDG_KAPANIS": "duz", "HG_KAPANIS": "ham", "HG_MAX": "tepe", "SERMAYE": "sermaye", "PD": "pd"})
    d["gun"] = pd.to_datetime(d["HGDG_TARIH"], format="%d-%m-%Y")
    return d[["gun", "duz", "ham", "tepe", "sermaye", "pd"]].drop_duplicates("gun").sort_values("gun").assign(kod=kod)


def is_isy(parca: int, sayi: int) -> None:
    oda, _ = kap()
    kodlar = sorted({AD.get(k, k) for b in oda for k in b["kodlar"]})[parca::sayi]
    hata = []

    def al(k):
        try:
            return _isy(k)
        except Exception as e:
            hata.append(f"{k} {type(e).__name__}")
            return pd.DataFrame()
    with ThreadPoolExecutor(3) as h:
        t = [x for x in h.map(al, kodlar) if len(x)]
    pd.concat(t).to_parquet(C / f"isy_{parca}.parquet")
    print(f"OZET isy {parca}: istenen {len(kodlar)}, gelen {len(t)}, hata {hata[:8]}")


def _yahoo(kodlar: list[str]) -> pd.DataFrame:
    import yfinance as yf
    out = []
    for i in range(0, len(kodlar), 60):
        p = kodlar[i:i + 60]
        for _ in range(3):
            d = yf.download([k + ".IS" for k in p], start="2016-10-01", auto_adjust=False, progress=False, threads=4)
            if len(d) and "Adj Close" in d:
                break
            time.sleep(20)
        a = d["Adj Close"]
        a.columns = [c[:-3] for c in a.columns]
        out.append(a)
        time.sleep(1)
    y = pd.concat(out, axis=1)
    y.index = pd.to_datetime(y.index).tz_localize(None).normalize()
    return y.loc[:SON].dropna(how="all", axis=1)


def endeks() -> tuple[pd.Series, pd.Series]:
    import borsapy as bp

    from src import fonlar
    def g(s):      # borsapy başlangıç tarihini gözetmeyebiliyor
        s = s.set_axis(pd.to_datetime(s.index).tz_localize(None).normalize()).loc["2016-10-01":SON].dropna()
        return s[~s.index.duplicated(keep="last")]
    fiyat = g(ka._yeniden(lambda: bp.Index("XU100").history(start="2016-10-01"))["Close"])
    return fiyat, g(fonlar.endeks_serisi("XU100", "2016-10-01"))


def birlesik(xu: pd.Series, xt: pd.Series) -> pd.Series:
    """Temettülü BIST 100; getiri endeksinin başlamadığı eski yıllarda fiyat endeksiyle geriye zincirlenir."""
    b = xt.index[0]
    t = xt.reindex(xu.index).ffill()
    return t.where(t.index >= b, xu / xu.asof(b) * xt.iloc[0])


# ------------------------------------------------------------------ olaylar
def gun_sirasi(takvim: pd.DatetimeIndex, zaman: pd.Timestamp) -> tuple[int, int]:
    """(bildirimden önceki son kapanış, en erken alım günü) takvim sırası."""
    g = zaman.normalize()
    onceki = (bisect_right(takvim, g) if zaman.hour >= 18 else bisect_left(takvim, g)) - 1
    erken = zaman.hour * 60 + zaman.minute < 12 * 60 + 30
    return onceki, bisect_left(takvim, g) if erken else bisect_right(takvim, g)


def olay_sec(aday: list[dict], isy: dict[str, pd.DataFrame], takvim: pd.DatetimeIndex) -> tuple[list[dict], dict]:
    """Ön kayıttaki sıra: piyasa değeri -> %5 -> aynı tutar tekrarı -> alım günü -> 63 gün kuralı."""
    say: dict[str, int] = {}
    s = lambda a: say.__setitem__(a, say.get(a, 0) + 1)
    out, son_ayni, son_olay = [], {}, {}
    for b in sorted(aday, key=lambda x: (x["zaman"], x["no"])):
        if b["no"] in ELLE_DISI:
            s("elle_disi"); continue
        kod = next((AD.get(k, k) for k in b["kodlar"] if AD.get(k, k) in isy), None)
        if kod is None:
            s("fiyat_yok"); continue
        f, z = isy[kod], pd.Timestamp(b["zaman"])
        o, e = gun_sirasi(takvim, z)
        if o < 0 or e >= len(takvim):
            s("takvim_disi"); continue
        once = f.loc[:takvim[o]]
        if once.empty:
            s("halka_arz_oncesi"); continue
        if (takvim[o] - once.index[-1]).days > 30:
            s("islem_durmus"); continue
        p = once.iloc[-1]
        if not p.sermaye or not p.ham or p.sermaye != p.sermaye:
            s("sermaye_yok"); continue
        oran = b["tutar_tl"] / (p.ham * p.sermaye)
        if oran <= ESIK:
            s("kucuk"); continue
        if oran > AZAMI_ORAN:
            s("tutar_yanlis"); continue
        s("buyuk")
        ayni = (kod, b["para"], b["tutar"])
        if ayni in son_ayni and (z - son_ayni[ayni]).days <= 365:
            s("ayni_tutar_tekrari"); continue
        son_ayni[ayni] = z
        g = None
        for i in range(e, min(e + 11, len(takvim))):
            if takvim[i] not in f.index:
                continue
            onceki = f.loc[:takvim[i]].iloc[-2] if len(f.loc[:takvim[i]]) > 1 else None
            x = f.loc[takvim[i]]
            tavan = onceki is not None and x.ham >= x.tepe - 1e-9 and x.duz / onceki.duz - 1 >= (0.09 if takvim[i] >= SINIR else 0.14)
            if not tavan:
                g = i
                break
        if g is None:
            s("alinamadi"); continue
        if kod in son_olay and g - son_olay[kod] <= 63:
            s("63_gun_icinde"); continue
        son_olay[kod] = g
        out.append({**{k: b.get(k) for k in ("no", "zaman", "tur", "asama", "tutar", "para", "tutar_tl", "baglam")}, "kod": kod, "oran": oran,
                    "once": o, "giris": g, "kayma": g - e, "pd_mn": p.ham * p.sermaye / 1e6})
    return out, say


def rapor(o: dict, fr: dict, bellek: dict) -> dict:
    """Bildirim gününden önce yayımlanmış son dönemin ilk raporu (konsolide öncelikli)."""
    from src import kap_bilanco as kb
    from src.anlasma_kari import _esas
    ters = {v: k for k, v in AD.items()}
    l = {**fr.get(ters.get(o["kod"], ""), {}), **fr.get(o["kod"], {})}
    r = [(int(y), int(q), g, no) for no, (y, q, g) in l.items() if y and q and g < o["zaman"][:10]]
    if not r:
        return {"kar": "bilinmiyor", "neden": "rapor_yok"}
    y, q = max(r)[:2]
    ad = sorted((g, no) for a, c, g, no in r if (a, c) == (y, q))
    if (pd.Timestamp(o["zaman"]) - pd.Timestamp(ad[-1][0])).days > 200:
        return {"kar": "bilinmiyor", "neden": "rapor_eski"}
    sec = None
    for g, no in ad[:4]:
        if (pd.Timestamp(g) - pd.Timestamp(ad[0][0])).days > 10:
            break
        if no not in bellek:
            try:
                bellek[no] = kb.indir(no)
            except Exception as e:
                bellek[no] = {"hata": type(e).__name__}
            time.sleep(0.7)
        x = bellek[no]
        if x and not x.get("hata"):
            sec = x if sec is None or x["nitelik"] == "Konsolide" else sec
            if x["nitelik"] == "Konsolide":
                break
    if sec is None:
        return {"kar": "bilinmiyor", "neden": "rapor_okunamadi"}
    e = _esas(sec["kum"] or {}) if sec["bicim"] == "genel" else None
    return {"kar": "bilinmiyor" if e is None else "zarar" if e < 0 else "karli", "neden": None if e is not None else f"bicim_{sec['bicim']}",
            "esas": e, "donem": f"{y}/{q}", "bitis": sec["bitis"], "sermaye_kap": (sec.get("bil") or {}).get("sermaye")}


def isy_oku() -> dict[str, pd.DataFrame]:
    d = pd.concat([pd.read_parquet(f) for f in sorted(C.rglob("isy_*.parquet"))])
    d = d[(d["gun"] <= SON) & (d["duz"] > 0)].drop_duplicates(["kod", "gun"])
    return {k: x.set_index("gun").drop(columns="kod") for k, x in d.groupby("kod")}


def is_sec() -> None:
    """Olayları seçer, Yahoo ve endeksi indirir. Getiri yazmaz."""
    oda, fr = kap()
    t = tutarli(oda)
    isy = isy_oku()
    xu, xt = endeks()
    drm = pd.Series([b["durum"] if b["durum"] != "pd_yok" else "tutar_var/" + b["kontrol"] for b in t]).value_counts().to_dict()
    aday = [b for b in t if b.get("tutar_tl") and b.get("kontrol") == ka.TEMIZ and b["durum"] == "pd_yok"]
    eksik = sorted({AD.get(k, k) for b in aday for k in b["kodlar"]} - set(isy))
    for k in eksik:      # fiyat adımından sonra gelen şirketler
        try:
            x = _isy(k)
        except Exception:
            continue
        if len(x):
            x = x[(x["gun"] <= SON) & (x["duz"] > 0)]
            isy[k] = x.set_index("gun").drop(columns="kod")
            x.to_parquet(C / f"isy_ek_{k}.parquet")
    olay, say = olay_sec(aday, isy, xu.index)
    y = _yahoo(sorted(set(fr) | set(isy)))
    y.to_parquet(C / "yahoo.parquet")
    pd.DataFrame({"fiyat": xu, "getiri": birlesik(xu, xt)}).to_parquet(C / "endeks.parquet")
    (C / "olay_ham.json").write_text(json.dumps(olay, ensure_ascii=False, default=float))
    d = pd.DataFrame(olay)
    yz = pd.to_datetime(d["zaman"])
    yy = pd.Series([b["zaman"][:4] for b in oda])
    print(f"OZET bildirim {len(t)}, durum {drm}")
    print(f"OZET okunamayan sayfa {sum(not b['metin'] for b in oda)}; yıllara göre bildirim {yy.value_counts().sort_index().to_dict()}")
    print(f"OZET süzgeç {say}; fiyatı ek istenen {eksik[:20]}, hâlâ yok {sorted(set(eksik) - set(isy))}")
    print(f"OZET olay {len(d)} ({d['kod'].nunique()} şirket), son 1 yıl {int((yz >= YIL1).sum())}; yıllara göre {yz.dt.year.value_counts().sort_index().to_dict()}; "
          f"tavan yüzünden kayan {int((d['kayma'] > 0).sum())}")
    o = pd.DataFrame({"a": xu, "b": xt}).dropna()
    k = o.pct_change().dropna()
    print(f"OZET endeks: gün {xu.groupby(xu.index.year).size().to_dict()}, getiri endeksi {xt.index[0].date()}..{xt.index[-1].date()}, ortak dönemde eksik "
          f"{len(xu.loc[xt.index[0]:]) - len(o)}, günlük korelasyon {k['a'].corr(k['b']):.4f}, en büyük günlük ayrılık {(k['a'] - k['b']).abs().max():.4f}, "
          f"yıllık fark {((o['b'].iloc[-1] / o['b'].iloc[0]) / (o['a'].iloc[-1] / o['a'].iloc[0])) ** (250 / len(o)) - 1:.4f}, kapanış {xu.iloc[-1]:.0f} {xu.index[-1].date()}")
    print(f"OZET takvim: BIST 100 günü olup hiçbir hissede olmayan {len(set(xu.index) - set().union(*(set(f.index) for f in isy.values())))}, tersi {len(set().union(*(set(f.index) for f in isy.values())) - set(xu.index) - set(pd.date_range('2016-01-01', '2016-10-01')))}")
    print(f"OZET yahoo {y.shape[1]} hisse; olay şirketinden eksik {sorted(set(d['kod']) - set(y.columns))[:20]}")
    for _, x in d[d["baglam"].str.contains(r"ciro|pazar[ıi]|büyüklü|hacm|kredi|yatırım|sermaye|bütçe|milyar", case=False)].iterrows():
        print(f"BAK {x['no']} {x['kod']} {x['zaman'][:10]} oran {x['oran']:.2f} {x['tutar']:.0f} {x['para']} | {x['baglam'][:135]}")


def is_rapor(parca: int, sayi: int) -> None:
    _, fr = kap()
    olay, bellek = json.loads((C / "olay_ham.json").read_text()), {}
    kod = sorted({o["kod"] for o in olay})[parca::sayi]
    eski = {}      # önceki koşuda okunan raporlar yeniden indirilmez
    for f in C.rglob("rapor_*.json"):
        eski.update({k: v for k, v in json.loads(f.read_text()).items() if v.get("neden") != "rapor_okunamadi"})
    out = {o["no"]: eski.get(o["no"]) or rapor(o, fr, bellek) for o in olay if o["kod"] in kod}
    (C / f"rapor_{parca}.json").write_text(json.dumps(out, default=float))
    print(f"OZET rapor {parca}: olay {len(out)}, sayfa {len(bellek)}, hata {sum(1 for x in bellek.values() if x and x.get('hata'))}, tanınmayan {sum(x is None for x in bellek.values())}")


def is_kapi() -> None:
    olay, isy, rp = json.loads((C / "olay_ham.json").read_text()), isy_oku(), {}
    for f in C.rglob("rapor_*.json"):
        rp.update(json.loads(f.read_text()))
    for o in olay:
        r = rp[o["no"]]
        o.update(r)
        s = isy[o["kod"]].loc[:r["bitis"], "sermaye"] if r.get("bitis") else []
        o["sermaye_uyum"] = None if not r.get("sermaye_kap") or not len(s) else bool(abs(s.iloc[-1] / r["sermaye_kap"] - 1) <= 0.05)
        o["sermaye_isy_donem"] = float(s.iloc[-1]) if len(s) else None
    (C / "olaylar.json").write_text(json.dumps(olay, ensure_ascii=False, default=float))
    d = pd.DataFrame(olay)
    print(f"OZET kâr durumu {d['kar'].value_counts().to_dict()}, neden {d['neden'].value_counts().to_dict()}; son 1 yıl {d[d['zaman'] >= str(YIL1)[:10]]['kar'].value_counts().to_dict()}")
    print(f"OZET sermaye uyumu {d['sermaye_uyum'].value_counts(dropna=False).to_dict()}")
    for _, x in d[d["sermaye_uyum"] == False].head(15).iterrows():  # noqa: E712
        print(f"SERMAYE {x['kod']} {x['zaman'][:10]} {x['bitis']} KAP {x['sermaye_kap']:.0f} İY {x['sermaye_isy_donem']:.0f}")
    x = d[d["zaman"] >= "2026-11-15"]
    print("OZET sağlama (canlı tabloyla karşılaştırılacak): " + "; ".join(f"{a} %{100 * b:.1f} {c} {e / 1e6 if e == e and e is not None else 0:.0f}mn {f}" for a, b, c, e, f in
                                                                       x[["kod", "oran", "kar", "esas", "donem"]].values))
    print(f"OZET rapor okunamayan {d[d['neden'].isin(['rapor_okunamadi', 'rapor_yok', 'rapor_eski'])][['kod', 'neden', 'zaman']].head(15).values.tolist()}")


# ------------------------------------------------------------------ sonuç
def _sinir_asan(s: np.ndarray, gunler: pd.DatetimeIndex) -> int:
    """Günlük fiyat sınırını açıkça aşan sıçrama sayısı (düzeltilmemiş artırım belirtisi)."""
    r = s[1:] / s[:-1] - 1
    sinir = np.where(gunler[1:] >= SINIR, 0.13, 0.24)
    return int(np.nansum(np.abs(r) > sinir))


def pencere_getirisi(isy: np.ndarray, yah: np.ndarray | None, gunler: pd.DatetimeIndex) -> tuple[float | None, str]:
    """Pencerenin getirisi ve kaynağı; iki kaynak 3 puandan fazla ayrılırsa sıçraması olmayan alınır."""
    if not (np.isfinite(isy[0]) and np.isfinite(isy[-1])):
        return None, "fiyat_yok"
    a = isy[-1] / isy[0] - 1
    if yah is None or not (np.isfinite(yah[0]) and np.isfinite(yah[-1])):
        return (a, "tek_kaynak") if _sinir_asan(isy, gunler) == 0 else (None, "tek_kaynak_sicrama")
    b = yah[-1] / yah[0] - 1
    if abs(a - b) <= 0.03:
        return a, "uyumlu"
    ka_, kb_ = _sinir_asan(isy, gunler), _sinir_asan(yah, gunler)
    if ka_ == 0 and kb_ > 0:
        return a, "isy_secildi"
    if kb_ == 0 and ka_ > 0:
        return b, "yahoo_secildi"
    return None, "kaynaklar_ayri"


def ozet(d: pd.DataFrame, s: str, tekrar: int = 5000, tohum: int = 7) -> dict:
    x = d[[s, "ay"]].dropna()
    v = x[s].to_numpy()
    if len(v) == 0:
        return {"n": 0}
    grup = [g[s].to_numpy() for _, g in x.groupby("ay")]
    rng = np.random.default_rng(tohum)
    b = [np.concatenate([grup[i] for i in rng.integers(0, len(grup), len(grup))]) for _ in range(tekrar)]
    ar = lambda f: tuple(np.percentile([f(k) for k in b], [2.5, 97.5]))
    return {"n": len(v), "ay": len(grup), "ortanca": np.median(v), "ortanca_a": ar(np.median), "ortalama": v.mean(), "ortalama_a": ar(np.mean),
            "pay": (v > 0).mean(), "pay_a": ar(lambda k: (k > 0).mean())}


def fark(d: pd.DataFrame, s: str, tekrar: int = 5000, tohum: int = 7) -> tuple | None:
    """Ortanca(kârlı) - ortanca(zararda) ve %95 aralığı; aylar birlikte yeniden örneklenir."""
    x = d[d["kar"].isin(["karli", "zarar"])][[s, "ay", "kar"]].dropna()
    if x["kar"].nunique() < 2:
        return None
    m = lambda k: np.median(k[k[:, 1] == 1, 0]) - np.median(k[k[:, 1] == 0, 0]) if 0 < k[:, 1].sum() < len(k) else np.nan
    x = x.assign(k=(x["kar"] == "karli").astype(float))
    grup = [g[[s, "k"]].to_numpy() for _, g in x.groupby("ay")]
    rng = np.random.default_rng(tohum)
    b = [m(np.concatenate([grup[i] for i in rng.integers(0, len(grup), len(grup))])) for _ in range(tekrar)]
    return m(x[[s, "k"]].to_numpy()), *np.nanpercentile(b, [2.5, 97.5])


def yaz(ad: str, o: dict) -> str:
    if o["n"] == 0:
        return f"{ad}: olay yok"
    p = lambda v: f"{100 * v:+.1f}"
    return (f"{ad}: n={o['n']} ({o['ay']} ay){' ÖRNEK AZ' if o['n'] < 30 else ''}; ortanca {p(o['ortanca'])} [{p(o['ortanca_a'][0])}, {p(o['ortanca_a'][1])}]; "
            f"ortalama {p(o['ortalama'])} [{p(o['ortalama_a'][0])}, {p(o['ortalama_a'][1])}]; geçen %{100 * o['pay']:.0f} "
            f"[{100 * o['pay_a'][0]:.0f}, {100 * o['pay_a'][1]:.0f}]")


def hesap(olay: list[dict], isy: dict, yah: pd.DataFrame, en: pd.DataFrame, sektor: dict[str, str]) -> tuple[pd.DataFrame, dict]:
    t = en.index
    xu = en["getiri"].ffill().to_numpy()
    Y = yah.reindex(yah.index.union(t)).ffill(limit=5).reindex(t)
    ym, kol = Y.to_numpy(), {k: i for i, k in enumerate(Y.columns)}
    sk = np.array([sektor.get(k, "") for k in Y.columns])
    gr = np.abs(ym[1:] / ym[:-1] - 1) > np.where(t[1:] >= SINIR, 0.13, 0.24)[:, None]    # sıçramalı pencereler kıyasa girmez
    atla = np.vstack([np.zeros(ym.shape[1]), np.cumsum(gr, axis=0)])
    kaynak: dict[str, int] = {}
    satir = []
    seri = {k: isy[k]["duz"].reindex(isy[k].index.union(t)).ffill().reindex(t).to_numpy() for k in {o["kod"] for o in olay}}
    for o in olay:
        if o.get("sermaye_uyum") is False:
            kaynak["sermaye_uyumsuz"] = kaynak.get("sermaye_uyumsuz", 0) + 1
            continue
        s, y = seri[o["kod"]], ym[:, kol[o["kod"]]] if o["kod"] in kol else None
        g, r = o["giris"], dict(o, tarih=o["zaman"][:10], ay=t[o["giris"]].strftime("%Y-%m"))

        def f(i, j, ad, zorunlu=True):
            v, k = pencere_getirisi(s[i:j + 1], None if y is None else y[i:j + 1], t[i:j + 1])
            if zorunlu:
                kaynak[f"{ad}_{k}"] = kaynak.get(f"{ad}_{k}", 0) + 1
            return None if v is None else v - (xu[j] / xu[i] - 1)
        r["tepki"] = f(o["once"], g, "tepki", False)
        r["oncesi"] = f(o["once"] - 21, o["once"], "oncesi", False) if o["once"] >= 21 else None
        for w in PENCERE:
            if g + w >= len(t):
                continue
            r[f"f{w}"] = f(g, g + w, str(w))
            hep = ym[g + w] / ym[g] - 1 - (xu[g + w] / xu[g] - 1)
            hep = np.where(atla[g + w] - atla[g] > 0, np.nan, hep)
            if r[f"f{w}"] is not None and np.isfinite(hep).sum() > 100:
                r[f"hep{w}"], r[f"heppay{w}"] = np.nanmedian(hep), np.nanmean(hep[np.isfinite(hep)] > 0)
                r[f"net{w}"] = r[f"f{w}"] - r[f"hep{w}"]
                es = hep[(sk == sektor.get(o["kod"], "?")) & np.isfinite(hep)]
                if len(es) >= 5:
                    r[f"sek{w}"] = r[f"f{w}"] - np.median(es)
        satir.append(r)
    return pd.DataFrame(satir), kaynak


def cumle(o: dict) -> str:
    if o["n"] < 30:
        return "örnek az, sonuç cümlesi kurulmaz"
    if o["ortanca_a"][0] > 0 and o["pay_a"][0] > 0.5:
        return "büyük anlaşma tek başına olumlu işaret"
    if o["ortanca_a"][1] < 0 and o["pay_a"][1] < 0.5:
        return "büyük anlaşma tek başına olumsuz işaret"
    return "tek başına alım nedeni olduğu gösterilemedi"


def is_sonuc() -> None:
    from src import evren
    olay = json.loads((C / "olaylar.json").read_text())
    d, kaynak = hesap(olay, isy_oku(), pd.read_parquet(C / "yahoo.parquet"), pd.read_parquet(C / "endeks.parquet"), evren.sektor_haritasi())
    toplam = sum(v for k, v in kaynak.items() if k.startswith("63_"))
    kotu = sum(v for k, v in kaynak.items() if k in ("63_fiyat_yok", "63_tek_kaynak_sicrama", "63_kaynaklar_ayri"))
    okunmayan = float(d["neden"].isin(["rapor_okunamadi", "rapor_yok", "rapor_eski"]).mean())
    print(f"OZET kaynak {kaynak}")
    print(f"OZET kapı: fiyatı doğrulanamayan %{100 * kotu / max(toplam, 1):.1f}, raporu okunamayan %{100 * okunmayan:.1f} (sınır %15)")
    if kotu / max(toplam, 1) > 0.15 or okunmayan > 0.15:
        print("OZET KAPI KALDI: sonuç üretilmedi"); sys.exit(1)
    y1 = d[pd.to_datetime(d["zaman"]) >= YIL1]
    for ad, x in (("SON 1 YIL", y1), ("SON 10 YIL", d)):
        print(f"OZET == {ad} (BIST 100'e göre fark, puan; [%95 aralık])")
        print("OZET " + yaz("ilk tepki", ozet(x, "tepki")))
        for w in PENCERE:
            for g, k in (("hepsi", x), ("kârlı", x[x["kar"] == "karli"]), ("zararda", x[x["kar"] == "zarar"])):
                if f"f{w}" in k:
                    print("OZET " + yaz(f"{w} gün {g}", ozet(k, f"f{w}")))
            fk = fark(x, f"f{w}")
            if fk:
                print(f"OZET {w} gün kârlı - zararda ortanca farkı {100 * fk[0]:+.1f} [{100 * fk[1]:+.1f}, {100 * fk[2]:+.1f}]")
            print(f"OZET bilgi {w}: sıradan hisse ortanca {100 * x[f'hep{w}'].mean():+.1f}, BIST 100'ü geçen %{100 * x[f'heppay{w}'].mean():.0f}")
            print("OZET bilgi " + yaz(f"{w} gün sıradan hisseye göre", ozet(x, f"net{w}")))
            print("OZET bilgi " + yaz(f"{w} gün sektörüne göre", ozet(x, f"sek{w}")))
            print("OZET bilgi " + yaz(f"{w} gün tutar >%20", ozet(x[x['oran'] > 0.20], f"f{w}")))
        print("OZET bilgi " + yaz("önceki 21 gün", ozet(x, "oncesi")))
    print("OZET CÜMLE (10 yıl, 63 gün): " + cumle(ozet(d, "f63")))
    d.drop(columns=["baglam"]).to_csv(C / "olay_sonuc.csv", index=False)


if __name__ == "__main__":
    C.mkdir(exist_ok=True)
    {"isy": lambda: is_isy(int(sys.argv[2]), int(sys.argv[3])), "sec": is_sec, "rapor": lambda: is_rapor(int(sys.argv[2]), int(sys.argv[3])), "kapi": is_kapi, "sonuc": is_sonuc}[sys.argv[1]]()
