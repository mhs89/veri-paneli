"""TMS 29 kayıt birimi keşfi: mali tablo arşivindeki rakamlar hangi tarihin TL'sinde?

Kaynak (İş Yatırım) geçmiş dönemleri sonradan, onları karşılaştırmalı sunan yeni raporun rakamıyla günceller.
Hangi kuralla güncellendiğini doğrudan bilmiyoruz; bu yüzden aday modelleri veriyle sınarız: her model altında
rakamları kendi dönem sonu TL'sine çevirip şirketlerin ortanca YILLIK REEL satış büyümesini hesaplarız.
Doğru model, reel büyümeyi dönemden döneme makul ve düzgün bırakır; yanlış model 2022 sonu, 2023 ve son yılda
sahte sıçramalar üretir. Ayrıca aynı yılın 4. çeyrek / 3. çeyrek birikimli oranı (normalde ~1,3-1,4) kontrol edilir.

    python -m src.birim_kesfi   -> raporlar/birim_kesfi_<tarih>.md  (gerçek TÜFE gerekir)
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import tms29

KOK = Path(__file__).resolve().parent.parent
ARSIV = KOK / "data" / "mali_arsiv"
MODELLER = ("kendi", "son_rapor")


def _q(y: int, c: int) -> str:
    return tms29.anahtar(y, c)


def reel_buyume_tablosu(seriler: list[dict], endeks: dict[str, float], model: str, cekim: date,
                        bas: int = 2021, bit: tuple[int, int] | None = None, en_az: int = 30) -> pd.Series:
    """Dönem -> ortanca yıllık reel satış büyümesi (oran), model altında kendi birimine çevrilmiş rakamlarla."""
    bit = bit or tms29.son_rapor(cekim)
    sonuc = {}
    for y in range(bas, bit[0] + 1):
        for c in (1, 2, 3, 4):
            if (y, c) > bit or _q(y, c) not in endeks or _q(y - 1, c) not in endeks:
                continue
            k1 = endeks[_q(y, c)] / endeks[_q(*tms29.kayit_birimi(y, c, cekim, model))]
            k0 = endeks[_q(y - 1, c)] / endeks[_q(*tms29.kayit_birimi(y - 1, c, cekim, model))]
            r = [s[_q(y, c)] * k1 / (s[_q(y - 1, c)] * k0) for s in seriler
                 if s.get(_q(y, c)) and s.get(_q(y - 1, c)) and s[_q(y - 1, c)] > 0 and s[_q(y, c)] > 0]
            if len(r) >= en_az:
                sonuc[_q(y, c)] = float(np.median(r)) / (endeks[_q(y, c)] / endeks[_q(y - 1, c)])
    return pd.Series(sonuc, dtype=float)


def puan(reel: pd.Series) -> dict:
    l = np.log(reel.dropna())
    return {"sapma": float(l.std()) if len(l) > 2 else np.nan,
            "sicrama": float(np.median(np.abs(np.diff(l)))) if len(l) > 2 else np.nan,
            "en_buyuk_sicrama": float(np.max(np.abs(np.diff(l)))) if len(l) > 2 else np.nan}


def karsilastir(seriler: list[dict], endeks: dict[str, float], cekim: date) -> tuple[pd.DataFrame, dict, str]:
    tablolar = {m: reel_buyume_tablosu(seriler, endeks, m, cekim) for m in MODELLER}
    puanlar = {m: puan(t) for m, t in tablolar.items()}
    en_iyi = min(puanlar, key=lambda m: (puanlar[m]["sapma"], puanlar[m]["en_buyuk_sicrama"]))
    return pd.DataFrame(tablolar), puanlar, en_iyi


def arsiv_serileri(klasor: Path = ARSIV, kalem: str = "satis") -> tuple[list[dict], date]:
    seriler, cekimler = [], []
    for yol in sorted(klasor.glob("*.json")):
        v = json.loads(yol.read_text(encoding="utf-8"))
        if v.get(kalem):
            seriler.append(v[kalem])
            cekimler += list((v.get("_cekim") or {}).values())
    from src.temel_test import ESKI_ARSIV_CEKIM
    cekim = max((date.fromisoformat(c) for c in cekimler), default=ESKI_ARSIV_CEKIM)
    return seriler, cekim


def rapor(tablo: pd.DataFrame, puanlar: dict, en_iyi: str, kaynak: str, n: int, cekim: date) -> str:
    t = tablo.map(lambda v: "–" if pd.isna(v) else f"%{(v - 1) * 100:+.0f}")
    p = [f"# TMS 29 kayıt birimi keşfi ({date.today():%d.%m.%Y})", "",
         f"{n} şirketin satış serisi, en son çekim {cekim:%d.%m.%Y}. TÜFE: {kaynak}.", "",
         "Her model altında rakamlar kendi dönem sonu TL'sine çevrildi; tablo şirketlerin ortanca yıllık REEL satış "
         "büyümesi. Doğru model düzgün, makul bir seri bırakır.", "",
         t.to_markdown(), "", "| Model | Sapma (log) | Ortanca sıçrama | En büyük sıçrama |", "|---|---|---|---|"]
    for m, s in puanlar.items():
        p.append(f"| {m} | {s['sapma']:.3f} | {s['sicrama']:.3f} | {s['en_buyuk_sicrama']:.3f} |")
    p += ["", f"**En tutarlı model: `{en_iyi}`** (kodda kullanılan: `{tms29.BIRIM_MODELI}`)."]
    if en_iyi != tms29.BIRIM_MODELI:
        p.append("**Uyarı:** kodda kullanılan model veriyle en tutarlı model değil; src/tms29.py BIRIM_MODELI gözden geçirilmeli.")
    return "\n".join(p) + "\n"


def main() -> int:
    if not tms29.yukle():
        print("[hata] TÜFE alınamadı; keşif gerçek TÜFE olmadan yapılmaz", file=sys.stderr)
        return 1
    seriler, cekim = arsiv_serileri()
    tablo, puanlar, en_iyi = karsilastir(seriler, tms29._ENDEKS, cekim)
    metin = rapor(tablo, puanlar, en_iyi, tms29._KAYNAK, len(seriler), cekim)
    yol = KOK / "raporlar" / f"birim_kesfi_{date.today().isoformat()}.md"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
