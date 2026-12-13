"""Temel skor kartı ve ön filtre.

Girdi: bir hisse için metrik sözlüğü (veri katmanı doldurur; eksik metrikler None olabilir).
Çıktı: grup puanları (1–5), ağırlıklı toplam skor ve ön filtre sonucu.

Eşikler BIST için başlangıç değerleridir; Aşama 4'teki geri testten sonra ayarlanacak.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import math

import numpy as np
import pandas as pd
import yaml

KURALLAR = Path(__file__).resolve().parent.parent / "config" / "kurallar.yaml"


def kurallari_oku(yol: Path = KURALLAR) -> dict:
    with open(yol, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _kademe(deger: float | None, esikler: list[float], dusuk_iyi: bool = True) -> int | None:
    """Değeri 1–5 puana çevirir. `esikler` artan 4 sınır değeridir.

    dusuk_iyi=True: değer küçüldükçe puan artar (F/K gibi).
    """
    if deger is None:
        return None
    kac = sum(deger > e for e in esikler)  # 0..4
    return 5 - kac if dusuk_iyi else 1 + kac


def _ortalama(puanlar: list[int | None]) -> float | None:
    gecerli = [p for p in puanlar if p is not None]
    return sum(gecerli) / len(gecerli) if gecerli else None


# Sektör içi sıralamaya giren metrikler: (metrik, düşük değer iyi mi)
GORECELI_METRIKLER = {
    "fd_favok": True, "pddd": True, "fk": True, "temettu_verimi": False,
    "net_borc_favok": True, "roe": False, "favok_marji": False, "nakit_donusumu": False,
}

# Negatifse anlamsız olan (sıralamada "en ucuz" sayılmaması gereken) çarpanlar
POZITIF_OLMALI = ("fk", "pddd", "fd_favok")

# Sabit eşikler: göreceli puan hesaplanamazsa (evren küçük) kullanılır.
SABIT_ESIKLER = {
    "fd_favok": ([3, 5, 7, 10], True), "pddd": ([0.6, 1.0, 1.5, 2.5], True), "fk": ([4, 7, 10, 15], True),
    "temettu_verimi": ([0.01, 0.03, 0.05, 0.08], False), "net_borc_favok": ([0, 1, 2, 3], True),
    "roe": ([0.10, 0.20, 0.30, 0.40], False), "favok_marji": ([0.05, 0.10, 0.15, 0.25], False),
    "nakit_donusumu": ([0.5, 0.8, 1.0, 1.2], False),
}


# Banka, sigorta, aracı kurum, faktoring/leasing ve yatırım ortaklıklarında net borç/FAVÖK, cari oran ve nakit
# dönüşümü anlamsızdır: borç ve nakit müşteri/fonlama kalemidir, FAVÖK tanımlı değildir. Bu şirketlerde bu
# ölçütler puanlanmaz (eksik veri nötr sayılır). Holdingler sanayi gibi değerlendirilmeye devam eder.
FINANS_GRUPLARI = ("banka", "sigorta", "aracı kurum", "finansal kiralama", "faktoring", "yatırım ortaklığı",
                   "mali kuruluş", "menkul değer", "emeklilik")
FINANSTA_UYGULANMAZ = ("net_borc_favok", "nakit_donusumu")


def _kucuk(metin) -> str:
    return str(metin or "").replace("İ", "i").replace("I", "ı").lower()


GYO_FK_BILGI = True   # GYO'da F/K puana girmez; src/puan_farki.py eski/yeni kıyası için kapatabilir


def finans_grubu_mu(sektor) -> bool:
    s = _kucuk(sektor)
    return any(g in s for g in FINANS_GRUPLARI)


FINANS_GRUP_ESAS = True   # src/puan_farki.py eski/yeni kıyası için kapatabilir


def finans_mi(m: dict) -> bool:
    """Banka/sigorta/finans mi? BIST sektör grubu esas; grup yoksa ya da 'diğer' ise ham sektör metnine bakılır.
    (Ham borsapy metni 'Gayrimenkul yatırım ortaklığı' gibi geldiği için GYO ve TAVHL finans sayılıyordu; 13.12.2026.)"""
    if m.get("banka"):
        return True
    if not FINANS_GRUP_ESAS:
        return finans_grubu_mu(m.get("sektor_grubu")) or finans_grubu_mu(m.get("sektor"))
    g = _kucuk(m.get("sektor_grubu")).strip()
    if g and g not in ("diğer", "nan", "none"):
        return finans_grubu_mu(g)
    return finans_grubu_mu(m.get("sektor"))


def goreceli_puanlar(df: pd.DataFrame, grup_sutunu: str = "sektor_grubu", min_grup: int = 5) -> pd.DataFrame:
    """Her metriği hissenin sektör grubundaki yüzdelik sırasına göre 1–5 puana çevirir.

    Grupta `min_grup`tan az hisse varsa tüm evren içindeki sıra kullanılır.
    F/K negatifse (zarar) 1 puan alır. Döndürür: aynı indeksli, metrik başına puan sütunları.
    """
    sonuc = pd.DataFrame(index=df.index)
    gruplar = df[grup_sutunu].fillna("diğer") if grup_sutunu in df else pd.Series("diğer", index=df.index)
    for metrik, dusuk_iyi in GORECELI_METRIKLER.items():
        if metrik not in df:
            continue
        deger = pd.to_numeric(df[metrik], errors="coerce")
        if metrik in POZITIF_OLMALI:
            deger = deger.where(deger > 0)
        if metrik in FINANSTA_UYGULANMAZ:
            deger = deger.where(~gruplar.map(finans_grubu_mu).astype(bool))
        # Grup büyüklüğü METRİĞİ OLAN hisse sayısıdır (satır sayısı değil). Aksi halde, ör. net borç/FAVÖK
        # yalnızca taranan hisselerde bulunduğu için, sektöründe tek başına kalan hisse her zaman 5 alıyordu
        # (denetim 09.12.2026: ISMEN bilanço 5/5). Evrende de yeterli değer yoksa göreceli puan verilmez,
        # sabit eşik kullanılır.
        boyut = deger.notna().groupby(gruplar).transform("sum")
        genel = deger.rank(pct=True, ascending=not dusuk_iyi)
        if deger.notna().sum() < min_grup:
            genel = pd.Series(np.nan, index=df.index)
        grup_ici = deger.groupby(gruplar).rank(pct=True, ascending=not dusuk_iyi)
        pct = grup_ici.where(boyut >= min_grup, genel)
        puan = np.ceil(pct * 5).clip(1, 5)
        if metrik == "fk":
            puan = puan.where(~(pd.to_numeric(df[metrik], errors="coerce") <= 0), 1.0)
        elif metrik in POZITIF_OLMALI:   # negatif özkaynak / FAVÖK "en ucuz" sayılmasın (veri güvenilirliği V2-V3)
            puan = puan.where(~(pd.to_numeric(df[metrik], errors="coerce") <= 0))
        sonuc[metrik] = puan
    return sonuc


def _p(m: dict, gp: dict | None, metrik: str):
    """Metrik puanı: önce göreceli (sektör içi) puan, yoksa sabit eşik."""
    if gp and gp.get(metrik) is not None and not (isinstance(gp[metrik], float) and math.isnan(gp[metrik])):
        return float(gp[metrik])
    deger = m.get(metrik)
    if deger is None:
        return None
    if metrik == "fk" and deger <= 0:
        return 1
    if metrik in POZITIF_OLMALI and deger <= 0:
        return None
    esik, dusuk_iyi = SABIT_ESIKLER[metrik]
    return _kademe(deger, esik, dusuk_iyi)


def grup_puanlari(m: dict, gp: dict | None = None) -> dict[str, float | None]:
    """Grup puanları (1–5). gp: goreceli_puanlar() çıktısından bu hissenin satırı (sözlük)."""
    # GYO'da F/K değerleme kazancıyla şişer: puana katılmaz, yalnız bilgi (13.12.2026)
    gyo = GYO_FK_BILGI and any(a in _kucuk(m.get(k)) for k in ("sektor_grubu", "sektor") for a in ("gyo", "gayrimenkul yatırım"))
    degerleme = _ortalama([_p(m, gp, k) for k in ("fd_favok", "pddd", "fk", "temettu_verimi")
                           if not (gyo and k == "fk")])

    finans = finans_mi(m)
    kalite = _ortalama([_p(m, gp, k) for k in ("roe", "favok_marji", "nakit_donusumu")
                        if not (finans and k in FINANSTA_UYGULANMAZ)])
    bayraklar = m.get("kirmizi_bayraklar") or []
    if kalite is not None and bayraklar:
        kalite = max(1.0, kalite - len(bayraklar))

    if finans and not m.get("banka"):
        bilanco = None  # sanayi ölçütleri (net borç/FAVÖK, cari oran) uygulanmaz; veri yok sayılır (nötr)
    elif m.get("banka"):
        bilanco = _ortalama([
            _kademe(m.get("sermaye_yeterlilik"), [0.12, 0.14, 0.16, 0.18], dusuk_iyi=False),
            _kademe(m.get("takipteki_kredi_orani"), [0.02, 0.03, 0.04, 0.05]),
        ])
    else:
        bilanco = _ortalama([
            _p(m, gp, "net_borc_favok"),
            _kademe(m.get("cari_oran"), [0.8, 1.0, 1.3, 1.8], dusuk_iyi=False),
        ])

    trend = _ortalama([
        _kademe(m.get("goreceli_guc_26h"), [-0.15, -0.05, 0.05, 0.15], dusuk_iyi=False),
        (4 if m["ema40h_ustunde"] else 2) if m.get("ema40h_ustunde") is not None else None,
    ])
    # Son 8 haftada 52 hafta zirve kırılımı veya Golden Cross: filtre testinde küçük olumlu fark; +0,5 (en fazla 5)
    if trend is not None and (m.get("zirve_kirilimi") or m.get("golden_cross")):
        trend = min(5.0, trend + 0.5)

    risk = _ortalama([
        _kademe(m.get("yillik_oynaklik"), [0.30, 0.40, 0.50, 0.65]),
        _kademe(m.get("hedef_dagilimi"), [0.2, 0.35, 0.5, 0.7]),  # (en yüksek - en düşük) / ortalama hedef
    ])

    akis = _kademe(m.get("fon_yabanci_puani"), [1.5, 2.5, 3.5, 4.5], dusuk_iyi=False) if m.get("fon_yabanci_puani") is not None else None
    if akis is None and m.get("yabanci_payi_degisim_3ay") is not None:
        akis = _kademe(m["yabanci_payi_degisim_3ay"], [-0.02, -0.005, 0.005, 0.02], dusuk_iyi=False)
    if akis is None and m.get("yabanci_payi_degisim_1ay") is not None:
        akis = _kademe(m["yabanci_payi_degisim_1ay"], [-0.01, -0.0025, 0.0025, 0.01], dusuk_iyi=False)

    revizyon = m.get("hedef_revizyon")  # +1 yukarı, 0 sabit, -1 aşağı
    kurum = {1: 5, 0: 3, -1: 1}.get(revizyon) if revizyon is not None else None

    return {
        "degerleme": degerleme,
        "kalite": kalite,
        "bilanco": bilanco,
        "trend_goreceli_guc": trend,
        "asagi_yon_riski": risk,
        "fon_yabanci_akisi": akis,
        "kurum_hedef_revizyon": kurum,
        "makro_sektor": m.get("makro_sektor_puani"),
    }


# Tavan kuralı yalnızca ana gruplarda: küçük ağırlıklı gruplar (fon/yabancı %5, kurum revizyonu %5)
# tek başına skoru kesmesin (denetim Y5: TUPRS kalite 5 iken yabancı akışı 1 yüzünden 3,00'e iniyordu)
TAVAN_GRUPLARI = ("degerleme", "kalite", "bilanco")


def toplam_skor(puanlar: dict[str, float | None], agirliklar: dict[str, float],
                min_kapsam: float = 0.6, tavan: float = 3.0, eksik: str = "notr") -> tuple[float | None, float]:
    """Ağırlıklı ortalama.

    - eksik="notr" (canlı): eksik grup nötr (3) sayılır; eksik veri hisseyi öne geçiremez.
      eksik="paydadan_cikar": eksik grup hem paydan hem paydadan çıkar (TTKOM analizi, 12.12.2026; etkisi
      src/payda_etkisi.py ile ölçülür, onaysız canlıya alınmaz).
    - Veri kapsamı `min_kapsam`ın altındaysa skor verilmez (None).
    - Ana gruplardan (değerleme, kalite, bilanço) birinde 1,5 veya altı puan varsa toplam skor en fazla `tavan` olur.
    Döndürür: (skor, veri_kapsami).
    """
    toplam_agirlik = sum(agirliklar.values())
    kapsam = sum(a for g, a in agirliklar.items() if puanlar.get(g) is not None) / toplam_agirlik
    if kapsam < min_kapsam:
        return None, round(kapsam, 2)
    if eksik == "paydadan_cikar":
        var = {g: a for g, a in agirliklar.items() if puanlar.get(g) is not None}
        skor = sum(puanlar[g] * a for g, a in var.items()) / sum(var.values())
    else:
        skor = sum((puanlar.get(g) if puanlar.get(g) is not None else 3.0) * a
                   for g, a in agirliklar.items()) / toplam_agirlik
    if any(puanlar.get(g) is not None and puanlar[g] <= 1.5 for g in TAVAN_GRUPLARI):
        skor = min(skor, tavan)
    return round(skor, 2), round(kapsam, 2)


def deger_tuzagi_mi(puanlar: dict[str, float | None]) -> bool:
    """Ucuz ama kalitesiz: değerleme >= 4 ve kalite <= 2."""
    d, k = puanlar.get("degerleme"), puanlar.get("kalite")
    return d is not None and k is not None and d >= 4 and k <= 2


@dataclass
class FiltreSonucu:
    gecti: bool
    nedenler: list[str] = field(default_factory=list)


def on_filtre(m: dict, kural: dict) -> FiltreSonucu:
    nedenler = []
    hacim = m.get("ortalama_hacim_tl")
    if hacim is not None and hacim < kural["min_ortalama_islem_hacmi_tl"]:
        nedenler.append(f"Düşük likidite: 20 günlük ort. hacim {hacim/1e6:.0f} mn TL")
    zararlar = m.get("faaliyet_kari_son4") or []
    if not kural.get("faaliyet_zarari_son_4_ceyrek", False) and any(k < 0 for k in zararlar):
        nedenler.append("Son 4 çeyrekte faaliyet zararı var")
    z = m.get("altman_z")
    if not m.get("banka") and not kural.get("altman_z_tehlike_bolgesi", False) and z is not None and z < 1.81:
        nedenler.append(f"Altman Z tehlike bölgesinde ({z:.2f})")
    return FiltreSonucu(gecti=not nedenler, nedenler=nedenler)


def degerlendir(kod: str, m: dict, kurallar: dict | None = None, gp: dict | None = None) -> dict:
    from src import veri_guvenilirligi

    kurallar = kurallar or kurallari_oku()
    filtre = on_filtre(m, kurallar["on_filtre"])
    finans = finans_mi(m)
    m, veri_notlari, veto = veri_guvenilirligi.uygula(m, finans=finans, v1=veri_guvenilirligi.v1_modu(kurallar))
    if gp:
        gp = {k: (None if k in ("fk", "roe") and m.get(k) is None else v) for k, v in gp.items()}
        if veto:
            gp = {k: (None if k in ("pddd", "fd_favok", "net_borc_favok") and m.get(k) is None else v)
                  for k, v in gp.items()}
    puanlar = grup_puanlari(m, gp)
    skor_ayar = kurallar.get("skor", {})
    tavan = skor_ayar.get("tavan", 3.0)
    skor, kapsam = toplam_skor(puanlar, kurallar["agirliklar"], skor_ayar.get("min_veri_kapsami", 0.6), tavan,
                               skor_ayar.get("eksik_grup", "notr"))
    if veto and skor is not None:
        skor = min(skor, tavan)
    nedenler = list(filtre.nedenler)
    if filtre.gecti and skor is None:
        nedenler.append(f"Veri yetersiz (kapsam %{kapsam*100:.0f})")
    return {
        "kod": kod,
        "on_filtre": filtre.gecti,
        "elenme_nedeni": "; ".join(nedenler),
        "skor": skor if filtre.gecti else None,
        "veri_kapsami": kapsam,
        "deger_tuzagi": deger_tuzagi_mi(puanlar),
        "kirmizi_bayraklar": "; ".join(m.get("kirmizi_bayraklar") or []),
        "veri_notlari": "; ".join(veri_notlari),
        **{f"p_{g}": (round(p, 2) if p is not None else None) for g, p in puanlar.items()},
    }
