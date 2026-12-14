"""Finans şirketleri için adil değer (yalnız bilgi; puanı, takip listesini ve sepeti ETKİLEMEZ).

Mustafa 14.12.2026: KTLEV'de (tasarruf finansman) adil değer boş kalıyordu. Neden (tanı `src/finans_adil_tani.py`):
  - FD/FAVÖK finans şirketlerinde anlamsız (zaten kapalı); F/K ve PD/DD–ROE modelleri iş modeli grubunun likit
    üyelerine bakar. "Finansal kiralama/faktoring" grubunda günlük 1 mn $ üstü işlem gören emsal yok denecek kadar az,
    bu yüzden PD/DD–ROE çalışmıyor, F/K şirketin kendi geçmişine düşüyor.
  - Tek seferlik kâr (KTLEV 2026 2. çeyrek, menkul kıymet satış kârı) son 12 ay kârını ve özkaynak kârlılığını
    şişiriyor; F/K çok düşük görünüyor, model fiyata göre +%100 üstü sonuç verip "aşırı uç" sayılıyor.

Yöntem (bankacılık analistlerinin "hak edilen PD/DD" yaklaşımı, emsal çarpanlarıyla):
  1. Emsal havuzu: tüm likit finans şirketleri (banka, sigorta, finansal kiralama/faktoring, aracı kurum), kendisi
     hariç, en az 5 şirket. Alt grup küçük olduğu için havuz birleşik.
  2. Tekrarlayan kâr: son 4 çeyrekte, önceki çeyreklerin ortancasının 2,5 katını aşan ve fazlası yıllık kârın
     %25'inden büyük olan çeyrek "tek seferlik" sayılır; fazlası çıkarılır. Oran = tekrarlayan / son 12 ay.
  3. PD/DD–ROE: havuzun bugünkü "PD/DD ÷ ROE" oranlarının %25–%50–%75'i × şirketin TEKRARLAYAN ROE'si.
  4. F/K (tekrarlayan kârla): havuzun bugünkü F/K'larının %25–%50–%75'i; şirketin F/K'sı tekrarlayan kârla
     yeniden hesaplanır (F/K ÷ oran).
  5. Toplama ve "aşırı uç / ayrışma" kuralları adil_aralik.hesapla ile aynı; yalnız aralık genişliği fiyata değil
     orta noktaya oranlanır (tanı 14.12.2026: ALBRK, TSKB gibi ucuz bankalarda iki model aynı fiyatı verdiği halde
     fiyatın yarısı kadar düşük fiyat yüzünden aralık "fazla geniş" sayılıp siliniyordu).
  Banka grubu gibi kendi içinde en az 5 likit şirket olan grup kendi emsallerini kullanır.
Eşikler 14.12.2026'da sonuçlara bakmadan sabitlendi (config/on_kayit.yaml, finans_adil).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

FINANS_GRUPLARI = ("Banka", "Sigorta", "Finansal kiralama/faktoring", "Aracı kurum")
HAVUZ_MIN = 5
LIKIT_MIN_MN_USD = 1.0
ROE_MIN = 0.03
FK_UST = 40.0
PDDD_UST = 10.0
TEK_KAT = 2.5            # çeyrek kârı, önceki çeyreklerin ortancasının bu katını aşarsa ...
TEK_PAY = 0.25           # ... ve fazlası yıllık kârın bu payından büyükse tek seferlik sayılır
TEK_MIN_GECMIS = 3       # kıyas için en az bu kadar önceki çeyrek


def _sayi(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(v) or np.isinf(v) else v


def finans_mi(grup: str | None) -> bool:
    return grup in FINANS_GRUPLARI


def tek_seferlik(net_kar: pd.Series | list | None, son: int = 4) -> dict | None:
    """Çeyreklik net kâr (eskiden yeniye). Dönüş: {'oran', 'yillik', 'tekrarlayan', 'ceyrekler': [(dönem, kâr, kıyas)]}
    ya da yeterli veri yoksa None. Tek seferlik çeyrek yoksa oran 1."""
    if net_kar is None:
        return None
    s = pd.Series(net_kar).dropna() if not isinstance(net_kar, pd.Series) else net_kar.dropna()
    if len(s) < son:
        return None
    son4 = s.iloc[-son:]
    yillik = float(son4.sum())
    if yillik <= 0:
        return None
    fazla, isaretli = 0.0, []
    for i, (donem, deger) in enumerate(son4.items()):
        diger = pd.concat([s.iloc[:len(s) - son], son4.drop(son4.index[i])]).tail(8)
        diger = diger[diger > 0]
        if len(diger) < TEK_MIN_GECMIS:
            continue
        kiyas = float(diger.median())
        if deger > TEK_KAT * kiyas and (deger - kiyas) > TEK_PAY * yillik:
            fazla += float(deger) - kiyas
            isaretli.append((str(donem), float(deger), kiyas))
    tekrar = yillik - fazla
    return {"oran": max(min(tekrar / yillik, 1.0), 0.0), "yillik": yillik, "tekrarlayan": tekrar,
            "ceyrekler": isaretli}


def havuz(evren: pd.DataFrame, kod: str) -> list[str]:
    """Kendisi hariç likit emsaller: kendi grubunda en az 5 likit şirket varsa o grup (ör. bankalar), yoksa tüm
    likit finans şirketleri (tanı 14.12.2026: birleşik havuz bankalarda bandı gereksiz genişletiyordu)."""
    if "sektor" not in evren:
        return []
    hacim = pd.to_numeric(evren.get("hacim_3a_mn_usd"), errors="coerce") if "hacim_3a_mn_usd" in evren else None
    uyeler = [k for k in evren.index[evren["sektor"].isin(FINANS_GRUPLARI)] if k != kod]
    if hacim is not None:
        uyeler = [k for k in uyeler if pd.notna(hacim.get(k)) and hacim.get(k) >= LIKIT_MIN_MN_USD]
    grup = evren["sektor"].get(kod) if kod in evren.index else None
    kendi = [k for k in uyeler if evren["sektor"].get(k) == grup]
    return kendi if len(kendi) >= HAVUZ_MIN else uyeler


def havuz_adi(evren: pd.DataFrame, kod: str, uyeler: list[str]) -> str:
    grup = evren["sektor"].get(kod) if kod in evren.index else None
    return f"{grup} şirketleri" if uyeler and all(evren["sektor"].get(k) == grup for k in uyeler) else "finans şirketleri"


def modeller(kod: str, evren: pd.DataFrame, fiyat: float, oran: float = 1.0) -> tuple[list[dict], list[str]]:
    """adil_aralik biçiminde modeller ve havuz üyeleri. oran: tekrarlayan / son 12 ay kâr (tek seferlik yoksa 1)."""
    r = evren.loc[kod]
    uyeler = havuz(evren, kod)
    ad = havuz_adi(evren, kod, uyeler)
    sonuc = []
    oran = oran if oran and oran > 0 else None
    pddd, roe, fk = _sayi(r.get("pddd")), _sayi(r.get("roe")), _sayi(r.get("fk"))
    roe_t = roe * oran if roe is not None and oran else None
    if pddd and pddd > 0 and roe_t and roe_t >= ROE_MIN:
        oranlar = []
        for u in uyeler:
            pu, ru = _sayi(evren.loc[u].get("pddd")), _sayi(evren.loc[u].get("roe"))
            if pu and 0 < pu <= PDDD_UST and ru and ru >= ROE_MIN:
                oranlar.append(pu / ru)
        if len(oranlar) >= HAVUZ_MIN:
            a, o, u_ = (float(np.percentile(oranlar, q)) * roe_t for q in (25, 50, 75))
            sonuc.append({"model": "PD/DD–ROE", "simdi": pddd, "bant": (a, o, u_), "hedef": o,
                          "fiyatlar": [fiyat * h / pddd for h in (a, o, u_)], "roe": roe_t, "roe_ham": roe,
                          "kaynak": f"{ad}: {len(oranlar)} şirketin bugünkü PD/DD'si ve özkaynak kârlılığı",
                          "sektor_simdi": None})
    fk_t = fk / oran if fk and fk > 0 and oran else None
    if fk_t and fk_t <= FK_UST * 3:
        es = [_sayi(evren.loc[u].get("fk")) for u in uyeler]
        es = [v for v in es if v and 0 < v <= FK_UST]
        if len(es) >= HAVUZ_MIN:
            a, o, u_ = (float(np.percentile(es, q)) for q in (25, 50, 75))
            sonuc.append({"model": "F/K (tekrarlayan kâr)", "simdi": fk_t, "bant": (a, o, u_), "hedef": o,
                          "fiyatlar": [fiyat * h / fk_t for h in (a, o, u_)],
                          "kaynak": f"{ad}: {len(es)} şirketin bugünkü F/K'sı", "sektor_simdi": None})
    return sonuc, uyeler


def tek_seferlik_metni(t: dict | None) -> str | None:
    if not t or not t.get("ceyrekler"):
        return None
    parcalar = [f"{d} ({_mlr(k)}, olağan çeyrek {_mlr(o)})" for d, k, o in t["ceyrekler"]]
    return (f"Olağan dışı yüksek çeyrek kârı: {', '.join(parcalar)}. Bu fazlalık tek seferlik sayıldı; adil değer "
            f"tekrarlayan kârla hesaplandı (son 12 ay {_mlr(t['yillik'])}, tekrarlayan {_mlr(t['tekrarlayan'])}).")


def _mlr(v: float) -> str:
    return f"{v / 1e9:,.1f} mlr TL".replace(",", "X").replace(".", ",").replace("X", ".")
