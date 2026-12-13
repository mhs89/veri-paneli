"""Düşüşte dayananlar (Y kuralı): ekran verisi ve ileri kaydı. Yalnız bilgi; puana, takip listesine ve sepete girmez.

Kural (ön kayıt dayaniklilik_birlesik, 13.12.2026, kod `claude/dayaniklilik`): BIST 100 haftalık kapanışı
zirveden %15 düşünce düşüş dönemi başlar; dipten %10 toparlanan ilk hafta toparlanma sinyalidir. Sinyal
haftasında likit 100 (spekülatifler hariç) içinde zirveden dibe en az düşen 10 hisse eşit pay, 52 hafta.
Test: 2019-25 rastgele seçimlerin %100'ünü geçti, 2008-18 yalnız %52'sini -> elendi; Mustafa'nın isteğiyle
(13.12.2026) ekranda gösterilir ve ileride izlenir: seçilen hisseler data/ileri_kayit/dusus_<tetik>.json
(13.11.2026 tetiğinin sepeti izleme gününden, 13.12.2026, sayılır).

Haftalık iş (dusus_dayanim.yml) raporlar/dusus_dayanim.json yazar; uygulama yalnız onu okur.
Yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
DUSUS, TOPARLANMA, N_HISSE, TUT_HAFTA, LIKIT = 0.15, 0.10, 10, 52, 100
BAS = "2008-01-01"                 # ön kayıt: zirve takibi 2008-01de başlar
IZLEME_BAS = date(2026, 12, 13)    # ileri izleme başlangıcı
ONEK = "dusus_"                    # data/ileri_kayit/dusus_<sinyal>.json


def tara(endeks: pd.Series, dusus: float = DUSUS, toparlanma: float = TOPARLANMA) -> tuple[list[dict], dict]:
    """Test kodundaki (dayaniklilik_testi.dusus_donemleri) durum makinesi; ayrıca son açık durumu döndürür.
    Dönüş: (tamamlanan dönemler [{zirve, dip, sinyal, derinlik}], acik {icinde, zirve, zirve_deger, dip, dip_deger})."""
    s = endeks.dropna()
    out, zirve_t, zirve, dip_t, dip, icinde = [], None, -np.inf, None, np.inf, False
    for t, v in s.items():
        if not icinde:
            if v > zirve:
                zirve_t, zirve = t, v
            if v <= (1 - dusus) * zirve:
                icinde, dip_t, dip = True, t, v
            continue
        if v < dip:
            dip_t, dip = t, v
        elif v >= (1 + toparlanma) * dip:
            out.append({"zirve": zirve_t, "dip": dip_t, "sinyal": t, "derinlik": float(dip / zirve - 1)})
            icinde, zirve_t, zirve, dip_t, dip = False, t, v, None, np.inf
    return out, {"icinde": icinde, "zirve": zirve_t, "zirve_deger": float(zirve), "dip": dip_t,
                 "dip_deger": float(dip) if icinde else None}


def _g(t) -> str | None:
    return None if t is None else pd.Timestamp(t).date().isoformat()


def durum(endeks: pd.Series) -> dict:
    """Ekranda gösterilen dönem: süren düşüş varsa o, yoksa son tamamlanan. Tarihler ISO metin."""
    s = endeks.dropna()
    don, a = tara(s)
    son_t, son = s.index[-1], float(s.iloc[-1])
    out = {"son_hafta": _g(son_t), "endeks_son": son, "donem": None}
    if a["icinde"]:
        esik = (1 + TOPARLANMA) * a["dip_deger"]
        out["donem"] = {"zirve": _g(a["zirve"]), "dip": _g(a["dip"]), "sinyal": None, "suren": True,
                        "derinlik": a["dip_deger"] / a["zirve_deger"] - 1, "toparlanma_esigi": esik,
                        "esige_kalan": esik / son - 1}
    elif don:
        d = don[-1]
        bitis = pd.Timestamp(d["sinyal"]) + pd.Timedelta(weeks=TUT_HAFTA)
        out["donem"] = {"zirve": _g(d["zirve"]), "dip": _g(d["dip"]), "sinyal": _g(d["sinyal"]), "suren": False,
                        "derinlik": d["derinlik"], "tutma_bitis": _g(bitis), "tutuluyor": bool(son_t < bitis)}
    if not a["icinde"]:
        # Yeni düşüş dönemi için: son zirve ve %15 düşüş eşiği
        out["zirve"] = {"tarih": _g(a["zirve"]), "deger": a["zirve_deger"], "zirveden": son / a["zirve_deger"] - 1,
                        "dusus_esigi": (1 - DUSUS) * a["zirve_deger"]}
    return out


def tablo(kapanis: pd.DataFrame, evren: list[str], endeks: pd.Series, donem: dict, son: pd.Timestamp) -> list[dict]:
    """Evrende zirve -> dip fiyat değişimi, BIST 100'e göre fark; en yüksek 10'u kuralın seçimi.
    Tamamlanan dönemde ek olarak toparlanma sinyalinden bugüne değişim."""
    z, d = pd.Timestamp(donem["zirve"]), pd.Timestamp(donem["dip"])
    e = [k for k in evren if k in kapanis]
    if not e or z not in kapanis.index or d not in kapanis.index:
        return []
    dr = (kapanis.loc[d, e] / kapanis.loc[z, e] - 1).replace([np.inf, -np.inf], np.nan).dropna()
    dr = dr.sort_values(ascending=False, kind="mergesort")
    en = float(endeks.loc[d] / endeks.loc[z] - 1)
    sonra = None
    if donem.get("sinyal") and pd.Timestamp(donem["sinyal"]) in kapanis.index:
        sonra = kapanis.loc[son, dr.index] / kapanis.loc[pd.Timestamp(donem["sinyal"]), dr.index] - 1
    out = []
    for i, (k, v) in enumerate(dr.items()):
        r = {"kod": k, "degisim": float(v), "goreceli": float(v - en), "sira": i + 1, "secili": i < N_HISSE}
        if sonra is not None and pd.notna(sonra.get(k)):
            r["sinyalden_beri"] = float(sonra[k])
        out.append(r)
    return out


def evren_sec(kapanis: pd.DataFrame, tutar_ort: pd.DataFrame, spek: pd.DataFrame, t: pd.Timestamp) -> list[str]:
    """Testteki evren: t haftasında likit 100 (26 haftalık ortalama işlem tutarı), spekülatifler hariç."""
    from src import adil_test as at

    return [k for k in at.likit_evren(tutar_ort, kapanis, t, LIKIT) if not bool(spek.at[t, k])]


def kayit_ekle(veri: dict, klasor: Path) -> Path | None:
    """İleri kayıt: izleme başladıktan sonra gelen toparlanma sinyalinin seçimini bir kez dondurur."""
    d = veri.get("donem") or {}
    if d.get("suren") or not d.get("sinyal"):
        return None
    ek = {}
    if date.fromisoformat(d["sinyal"]) < IZLEME_BAS:
        # İzleme başladığında kural hâlâ tutuyorsa (tetik 52 haftadan yeni) o sepet izleme gününden sayılır
        if not d.get("tutuluyor") or date.fromisoformat(d["tutma_bitis"]) <= IZLEME_BAS:
            return None
        ek = {"izleme_bas": IZLEME_BAS.isoformat()}
    yol = klasor / f"{ONEK}{d['sinyal']}.json"
    if yol.exists():
        return None
    klasor.mkdir(parents=True, exist_ok=True)
    k = {"sinyal": d["sinyal"], "zirve": d["zirve"], "dip": d["dip"], "derinlik": d["derinlik"],
         "hisseler": [r["kod"] for r in veri.get("hisseler", []) if r["secili"]], "evren": veri.get("evren", []), **ek}
    yol.write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
    return yol


def kayitlar(klasor: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(klasor.glob(f"{ONEK}*.json"))] if klasor.exists() else []


def uret(endeks: pd.Series, kapanis: pd.DataFrame, tutar_ort: pd.DataFrame, spek: pd.DataFrame) -> dict:
    veri = durum(endeks)
    d = veri["donem"]
    if d is None:
        return veri
    son = kapanis.index[-1]
    t = pd.Timestamp(d["sinyal"]) if d.get("sinyal") else son   # süren dönemde bugünkü evren
    if t not in kapanis.index:
        return veri
    veri["evren"] = evren_sec(kapanis, tutar_ort, spek, t)
    veri["hisseler"] = tablo(kapanis, veri["evren"], endeks, d, son)
    veri["endeks_degisim"] = float(endeks.loc[pd.Timestamp(d["dip"])] / endeks.loc[pd.Timestamp(d["zirve"])] - 1)
    return veri


def main() -> int:
    import borsapy as bp

    from src import geri_test, temel_skor, veri as vr
    from src import sinyal_testi as st
    from src.teknik_filtreler import spekulatif

    endeks = st.tam_seri(lambda: geri_test._haftalik(vr._standartlastir(
        st.uzun_tarihce(bp.Index("XU100"), BAS, "XU100")))["Close"], BAS, "XU100")
    endeks = endeks[endeks.index >= pd.Timestamp(BAS)]
    d = durum(endeks)["donem"]
    # Hisse verisi yalnız gösterilen dönem için: zirveden 30 hafta önce (26 haftalık tutar ve oynaklık için)
    bas = (pd.Timestamp(d["zirve"]) if d else endeks.index[-1]) - pd.Timedelta(weeks=30)
    evren_tum = [c["symbol"] for c in bp.Index(temel_skor.kurallari_oku()["geri_test"].get("evren_endeks", "XUTUM")).components]
    fiyatlar, _, _ = st.uzun_veri(evren_tum, bas.date().isoformat())
    fiyatlar = {k: v for k, v in fiyatlar.items() if len(v)}
    idx = endeks.index[endeks.index >= bas]
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx)
    tutar = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx, columns=kapanis.columns)
    veri = uret(endeks, kapanis, tutar.rolling(26, min_periods=13).mean(), spekulatif(kapanis).fillna(False))
    veri["tarih"] = date.today().isoformat()
    (KOK / "raporlar").mkdir(exist_ok=True)
    (KOK / "raporlar" / "dusus_dayanim.json").write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
    yeni = kayit_ekle(veri, KOK / "data" / "ileri_kayit")
    dn = veri.get("donem") or {}
    print(f"Düşüşte dayananlar ({veri['tarih']}): son hafta {veri['son_hafta']}, "
          f"dönem {'yok' if not dn else ('süren' if dn['suren'] else 'tamamlandı')} "
          f"{dn.get('zirve')} -> {dn.get('dip')} ({dn.get('derinlik', 0) * 100:+.1f}%), "
          f"{len(veri.get('hisseler', []))} hisse, ileri kayıt: {yeni.name if yeni else 'yeni yok'}")
    print("Veri: borsapy haftalık kapanış, BIST 100 2008'den. Yatırım tavsiyesi değildir.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
