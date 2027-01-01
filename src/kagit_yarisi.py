"""Kâğıt üzerinde yarış: aynı parayla KTV, BIST 30 fonu ve sepet (kilitli tanım config/kagit_yarisi.yaml).

    python -m src.kagit_yarisi            -> raporlar/kagit_yarisi.json (yarış başlamadıysa dosya yazmaz)
    python -m src.kagit_yarisi --prova    -> geçmiş bir günden, örnek hisselerle; dosya yazmaz

İleri kaydın kilitli 2027 kurallarına ve kayıtlarına dokunmaz. Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TANIM = KOK / "config" / "kagit_yarisi.yaml"
CIKTI = KOK / "raporlar" / "kagit_yarisi.json"


def tanim(yol: Path = TANIM) -> dict:
    import yaml

    return yaml.safe_load(yol.read_text(encoding="utf-8"))


def donemler(kayitlar: list[dict], baslangic: date) -> list[tuple[date, list[str]]]:
    """Yarışın sepetleri: başlangıçtan sonraki dengelemeler [(gün, hisse kodları)]."""
    out = [(date.fromisoformat(str(k["tarih"])), [h["kod"] for h in k.get("hisseler", [])])
           for k in kayitlar if k.get("mod", "birlesik") == "birlesik"]
    return sorted((g, k) for g, k in out if g >= baslangic)


def fon_kapanis(s: pd.Series, gunler: pd.DatetimeIndex) -> pd.Series:
    """TEFAS fiyatını borsa günlerinin kapanışına hizalar: D kapanışının değeri, D'den sonra yayımlanan ilk fiyattır."""
    s = s.dropna().sort_index()
    yer = s.index.searchsorted(gunler, side="right")
    return pd.Series([float(s.iloc[i]) if i < len(s) else float("nan") for i in yer], index=gunler)


def temettu_getirisi(temettu: pd.Series | None, artirim, kapanis: pd.Series) -> pd.Series:
    """Hak günü başına brüt temettü / önceki kapanış (bedelsize göre düzeltilmiş)."""
    from src import toplam_getiri as tg

    k, out = kapanis.dropna(), {}
    for t, tutar in (temettu.items() if temettu is not None else ()):
        once = k[k.index < pd.Timestamp(t)]
        sonra = k.index[k.index >= pd.Timestamp(t)]
        if len(once) and len(sonra) and tutar > 0:
            out[sonra[0]] = out.get(sonra[0], 0.0) + float(tutar) / (float(once.iloc[-1]) * tg.bedelsiz_carpani(artirim, pd.Timestamp(t)))
    return pd.Series(out, dtype=float)


def net_fon(deger: pd.Series, stopaj: float) -> pd.Series:
    """Giriş değerine göre kazancın stopajı düşülmüş değer (giriş = 1); zararda stopaj yok."""
    r = deger / deger.iloc[0] - 1
    return 1 + r.where(r <= 0, r * (1 - stopaj))


def sepet_serisi(sepetler: list[tuple[date, list[str]]], hisse: pd.DataFrame, ktv: pd.Series, t: dict) -> pd.Series:
    """Sepetin günlük değeri (ilk gün masraf sonrası). hisse: temettüsü eklenmiş (toplam getiri) günlük değerler."""
    gunler, ust, m = hisse.index, t["sepet"]["hisse_ustu"], t["maliyet_tek_yon"]
    stopaj = t["fonlar"]["ktv"]["stopaj"]
    girisler = [(gunler[gunler.searchsorted(pd.Timestamp(g))], k) for g, k in sepetler if pd.Timestamp(g) <= gunler[-1]]
    para, tutulan, parca = 1.0, {}, []
    for i, (g, kodlar) in enumerate(girisler):
        son = girisler[i + 1][0] if i + 1 < len(girisler) else gunler[-1]
        her = min(ust, 1 / len(kodlar)) if kodlar else 0.0
        hedef = {k: para * her for k in kodlar}
        para -= m * sum(abs(hedef.get(k, 0.0) - tutulan.get(k, 0.0)) for k in {*hedef, *tutulan})   # alınan ve satılan tutar
        d = hisse.loc[g:son]
        v = pd.Series(para * (1 - her * len(kodlar)), index=d.index) * net_fon(ktv.loc[d.index], stopaj)
        hisseler = {k: para * her * d[k] / d[k].iloc[0] for k in kodlar}
        for x in hisseler.values():
            v = v + x
        parca.append(v if i == 0 else v.iloc[1:])
        para, tutulan = float(v.iloc[-1]), {k: float(x.iloc[-1]) for k, x in hisseler.items()}
    return pd.concat(parca)


def en_buyuk_dusus(v: pd.Series) -> float:
    return float((v / v.cummax() - 1).min())


def yaris(sepetler: list[tuple[date, list[str]]], hisse: pd.DataFrame, ktv: pd.Series, bist30: pd.Series, t: dict) -> dict:
    """hisse: temettüsü eklenmiş kapanışlar; ktv, bist30: TEFAS fiyatları (ham). Üçü aynı ilk ve son günle ölçülür."""
    ilk = pd.Timestamp(sepetler[0][0])
    gunler = hisse.index[hisse.index >= ilk]
    f = {ad: fon_kapanis(s, gunler) for ad, s in (("ktv", ktv), ("bist30", bist30))}
    gunler = gunler[(f["ktv"].notna() & f["bist30"].notna()).to_numpy()]
    if not len(gunler):
        raise RuntimeError("fon fiyatı yarışın ilk gününe henüz gelmedi")
    h, m = hisse.loc[gunler].ffill(), t["maliyet_tek_yon"]
    seriler = {
        "ktv": net_fon(f["ktv"].loc[gunler], t["fonlar"]["ktv"]["stopaj"]),
        "bist30": (1 - m) * net_fon(f["bist30"].loc[gunler], t["fonlar"]["bist30"]["stopaj"]),
        "sepet": sepet_serisi(sepetler, h, f["ktv"].loc[gunler], t)}
    n = len([k for g, k in sepetler if pd.Timestamp(g) <= gunler[-1]][-1])
    her = min(t["sepet"]["hisse_ustu"], 1 / n) if n else 0.0
    satir = []
    for ad, v in seriler.items():
        w = pd.concat([pd.Series([1.0], index=[gunler[0] - pd.Timedelta(seconds=1)]), v])   # giriş parası da zirve sayılır
        satir.append({"ad": ad, "getiri": float(v.iloc[-1] - 1), "dusus": en_buyuk_dusus(w)})
    return {"baslangic": gunler[0].date().isoformat(), "son": gunler[-1].date().isoformat(), "gun": len(gunler) - 1,
            "para": t["para_tl"], "bos": round(1 - n * her, 4), "satirlar": satir}


# ----------------------------------------------------------------- veri ve çalıştırma
def veri(kodlar: list[str], bas: date) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    from src import fonlar, toplam_getiri as tg
    from src import veri as vr

    t = tanim()
    tem, art = tg.isy_verisi(kodlar)
    sutun = {}
    for k in kodlar:
        # Temettü aşağıda eklenir; büyük temettü düşüşü silinmiş seride aynı temettü iki kez sayılırdı (02.01.2027)
        s = vr.gercek_fiyat(vr.fiyat_gecmisi(k, "2y", onbellek=False), k)["Close"].dropna()
        s.index = pd.DatetimeIndex(s.index).tz_localize(None).normalize()
        s = s[~s.index.duplicated(keep="last")].sort_index()
        d = temettu_getirisi(tem.get(k), art.get(k), s).reindex(s.index).fillna(0.0)
        r = s.pct_change(fill_method=None).fillna(0.0)
        sutun[k] = ((1 + r + d * t["temettu_net"]).cumprod())
    x = fonlar.endeks_serisi("XU030", (pd.Timestamp(bas) - pd.Timedelta(days=500)).strftime("%Y-%m-%d"))   # işlem günleri
    gunler = pd.DatetimeIndex(x.index).normalize() if x is not None else None
    df = pd.DataFrame(sutun)
    if gunler is not None:
        df = df.reindex(gunler[gunler >= df.index[0]] if len(df) else gunler).ffill()
    ktv, b30 = (fonlar.fon_gecmis(t["fonlar"][k]["tefas"]) for k in ("ktv", "bist30"))
    if ktv is None or b30 is None or df.empty:
        raise RuntimeError("fon ya da hisse fiyatı alınamadı")
    return df[df.index <= pd.Timestamp(date.today())], ktv, b30


def main(argv: list[str] | None = None) -> int:
    from src import birlesik_strateji as bs

    t, argv = tanim(), sys.argv[1:] if argv is None else argv
    if "--prova" in argv:      # örnek hisseler: gerçek sepet herkese açık kayda yazılmasın
        s = [(date(2026, 6, 1), ["AKBNK", "BIMAS", "EREGL", "SISE", "KCHOL"]), (date(2026, 9, 1), ["AKBNK", "BIMAS", "FROTO", "TCELL"])]
    else:
        s = donemler(bs.kayitlar(), date.fromisoformat(t["baslangic"]))
        if not s:
            print("Yarış başlamadı: Ocak 2027 dengelemesi bekleniyor.")
            return 0
    v = yaris(s, *veri(sorted({k for _, x in s for k in x}), s[0][0]), t)
    v["guncelleme"] = date.today().isoformat()
    print(json.dumps(v, ensure_ascii=False))
    if "--prova" not in argv:
        CIKTI.parent.mkdir(parents=True, exist_ok=True)
        CIKTI.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
