"""Puansız eşit ağırlıklı 10 hisse: 2027 ileri kaydının kıyas çizgisi (kilitli tanım config/ileri_kayit_2027_esit.yaml).

Sepetle aynı kalıp (6 BIST 30 + 4 diğer, sektörde en çok 2, eşit ağırlık) ama puan yerine kura. 500 kuranın
ortalaması çizgidir; sepetin bu kuralar içindeki yüzdeliği puanın bir şey katıp katmadığını gösterir.
Karar kurallarına, kayıtlara ve kademelere dokunmaz. Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TANIM = KOK / "config" / "ileri_kayit_2027_esit.yaml"
SEPET = "Sepet"
EK_GUN = 3          # havuz kayıt gününden en çok bu kadar sonra eklenebilir (4'ünde alınamazsa 6'sındaki yedek koşu)
EN_AZ_BIST30 = 20   # bundan az BIST 30 üyesi gelirse liste eksiktir, havuz yazılmaz


def tanim(yol: Path = TANIM) -> dict:
    import yaml

    return yaml.safe_load(yol.read_text(encoding="utf-8"))


def havuz_sec(ev: pd.DataFrame, bist30: set[str], harita: dict[str, str], ayar: dict, sinir: int | None) -> dict:
    """tarama.evren_taramasi'ndaki likit evren; puan yok."""
    hacim = ev["hacim_3a_mn_usd"] if "hacim_3a_mn_usd" in ev else pd.Series(0.0, index=ev.index)
    pdeg = ev["piyasa_degeri_mn_tl"] if "piyasa_degeri_mn_tl" in ev else pd.Series(0.0, index=ev.index)
    likit = ev.index[(hacim.fillna(0) >= ayar.get("min_hacim_mn_usd", 1.0))
                     & (pdeg.fillna(0) >= ayar.get("min_piyasa_degeri_mn_tl", 5000)) | ev["bist100"]]
    b30 = sorted(k for k in likit if k in bist30)
    if len(b30) < EN_AZ_BIST30:
        raise RuntimeError(f"BIST 30 üyeleri eksik ({len(b30)})")
    return {"bist30": b30, "diger": sorted(k for k in likit if k not in bist30),
            "sektor": {k: harita[k] for k in sorted(likit) if harita.get(k)}, "sektor_siniri": sinir}


def havuz() -> dict:
    from src import birlesik_strateji as bs
    from src import evren, temel_skor

    h = havuz_sec(evren.evren_verisi(tanilama=False), evren.endeks_uyeleri("XU030"), bs.sektor_haritasi_guvenli(),
                  temel_skor.kurallari_oku().get("tarama", {}), bs.sektor_siniri())
    return {"tarih": date.today().isoformat(), **h}


def havuz_ekle(kayit: dict, bugun: date) -> bool:
    """Kayıtta havuz yoksa ekler (yalnız ilk EK_GUN gün içinde; geçmiş kayda sonradan havuz yazılmaz)."""
    if "esit_havuz" in kayit or not 0 <= (bugun - date.fromisoformat(str(kayit["tarih"]))).days <= EK_GUN:
        return False
    kayit["esit_havuz"] = havuz()
    return True


def kura(rng: np.random.Generator, bist30: list[str], diger: list[str], sektor: dict, sinir: int | None) -> list[str]:
    from src.birlesik_strateji import sektorle_sinirla
    from src.birlesik_test import hisse_sec

    kodlar = [*bist30, *diger]
    puan = pd.Series(rng.random(len(kodlar)), index=kodlar)
    return hisse_sec(sektorle_sinirla(puan, sektor, sinir), set(bist30))


def degerlendir(ks: list[dict], kapanis: pd.DataFrame, t: dict | None = None, on_kayit: dict | None = None,
                rng: np.random.Generator | None = None) -> dict:
    """Çizginin bugünkü değeri. Dönemler kilitli ön kayıttan (ileri_kayit.karar_donemleri)."""
    from src import ileri_kayit as ik

    t = t or tanim()
    donemler, tamam = ik.karar_donemleri(ks, kapanis, on_kayit or ik._on_kayit())
    sonuc = {"kural": t["ad"], "donem": len(donemler), "getiri": None}
    if not donemler:
        return {**sonuc, "durum": "Ocak 2027 kaydı bekleniyor"}
    if any("esit_havuz" not in g for g, _, _ in donemler):
        return {**sonuc, "durum": "Bir dönemin havuzu kayıtta yok, ölçülemedi"}
    rng = rng or np.random.default_rng(int(t["tohum"]))
    n = int(t["kura"])
    zincir, sepet = np.ones(n), 1.0
    for g, a, b in donemler:
        h = g["esit_havuz"]
        b30, diger = ik._gecerli(kapanis, h["bist30"], a, b), ik._gecerli(kapanis, h["diger"], a, b)
        r = kapanis.loc[b, [*b30, *diger]] / kapanis.loc[a, [*b30, *diger]] - 1
        for i in range(n):
            zincir[i] *= 1 + r[kura(rng, b30, diger, h.get("sektor") or {}, h.get("sektor_siniri"))].mean()
        kod = ik._gecerli(kapanis, (g.get("listeler") or {}).get(SEPET) or [], a, b)
        sepet *= 1 + (float((kapanis.loc[b, kod] / kapanis.loc[a, kod] - 1).mean()) if kod else 0.0)
    zincir, sepet = zincir - 1, sepet - 1
    return {**sonuc, "getiri": float(zincir.mean()), "alt": float(np.quantile(zincir, 0.05)),
            "ust": float(np.quantile(zincir, 0.95)), "sepet": sepet, "sepet_yuzdelik": float((zincir < sepet).mean()),
            "durum": "Dört dönem tamam" if tamam else "Ara sonuç"}


def satir(d: dict) -> str:
    """Tek satır özet (rapor ve uygulama)."""
    if d.get("getiri") is None:
        return f"{d['kural']}: {d['durum']}."
    y = lambda v: f"%{v * 100:+.1f}".replace(".", ",")
    return (f"{d['kural']} ({d['durum'].lower()}, {d['donem']} dönem): ortalama {y(d['getiri'])}, "
            f"kuraların çoğu {y(d['alt'])} ile {y(d['ust'])} arası; sepet {y(d['sepet'])}, "
            f"kuraların %{d['sepet_yuzdelik'] * 100:.0f}'inden iyi.")
