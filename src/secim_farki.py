"""Tek seferlik (14.12.2026): veri düzeltmeleri seçimleri değiştirdi mi? Kural değişmez, yalnız veri.

Aşama 1 (`SECIM_ASAMA=eski`): canlının kullandığı kayıtlı data/oranlar.csv ile tüm evren taraması -> .cache/secim_eski.pkl.
Arada `python -m src.oranlar` güncel (düzeltilmiş) oranları yazar. Aşama 2 (`SECIM_ASAMA=yeni`): aynı tarama,
eskiyle yan yana: takip listesi (skor >= eşik, düşen bıçak hariç), sonraki dengelemede sepet (6 BIST 30 + 4 diğer,
sektör sınırı) ve bankaların skor bileşenleri. Özet raporlar/secim_farki_ozet.txt (~12 satır).
Düşüşte dayananlar yalnız fiyatla seçilir; mali tablo düzeltmesi onu etkilemez.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
# 14.12.2026 konsolide geçişi: sigortalar da UFRS_K okur
SIGORTA = {"ANHYT", "AKGRT", "ANSGR", "TURSG", "AGESA", "RAYSG"}
ARA = KOK / ".cache" / "secim_eski.pkl"
OZET = KOK / "raporlar" / "secim_farki_ozet.txt"
BILESEN = ("p_degerleme", "p_kalite", "p_bilanco", "p_trend_goreceli_guc", "p_makro_sektor")
KISA = {"p_degerleme": "değ", "p_kalite": "kal", "p_bilanco": "bil", "p_trend_goreceli_guc": "trend",
        "p_makro_sektor": "sek"}


def tara() -> pd.DataFrame:
    from src import tarama, temel_skor

    df, _ = tarama.evren_taramasi(temel_skor.kurallari_oku())
    return df.drop_duplicates("kod").set_index("kod") if "kod" in df else df[~df.index.duplicated()]


def takip(df: pd.DataFrame) -> pd.DataFrame:
    from src import canli_takip

    bul, _ = canli_takip.etiket_bulucu()
    kalan, _ = canli_takip.canli_secim(df.reset_index().rename(columns={"index": "kod"}), bul)
    return kalan


def sepet(kalan: pd.DataFrame) -> list[str]:
    from src import birlesik_strateji as bs, evren

    b30 = evren.endeks_uyeleri("XU030")
    secim, _ = bs.sepet_sec(kalan, b30, bs.sektor_haritasi_guvenli(), bs.sektor_siniri())
    return list(secim)


def _f(v, n=2) -> str:
    v = pd.to_numeric(v, errors="coerce")
    return "–" if pd.isna(v) else f"{float(v):.{n}f}"


def banka_satiri(kod: str, e: pd.DataFrame, y: pd.DataFrame) -> str:
    def parca(df):
        if kod not in df.index:
            return "yok"
        r = df.loc[kod]
        bos = [KISA[b] for b in BILESEN if b in df and pd.isna(pd.to_numeric(r.get(b), errors="coerce"))]
        bil = " ".join(f"{KISA[b]} {_f(r.get(b), 1)}" for b in BILESEN if b in df)
        return (f"{_f(r.get('skor'))} [{bil}; F/K {_f(r.get('fk'))}, kâr büyümesi "
                f"{_f(pd.to_numeric(r.get('net_kar_buyume_reel'), errors='coerce') * 100, 0)}%"
                + (f"; boş={','.join(bos)} nötr 3" if bos else "") + "]")
    return f"{kod}: {parca(e)} -> {parca(y)}"


def ozet(e: pd.DataFrame, y: pd.DataFrame, te: list[str], ty: list[str], se: list[str], sy: list[str],
         bankalar: list[str]) -> list[str]:
    ortak = e.index.intersection(y.index)
    fark = (pd.to_numeric(y.loc[ortak, "skor"], errors="coerce")
            - pd.to_numeric(e.loc[ortak, "skor"], errors="coerce")).dropna()
    deg = fark[fark.abs() >= 0.05].sort_values()
    uc = list(deg.items())[:4] + list(deg.items())[-4:] if len(deg) > 8 else list(deg.items())
    sat = [
        f"Seçim farkı ({os.environ.get('SECIM_BASLIK', 'veri düzeltmesi')}): aynı gün, aynı kural; eski = canlının kayıtlı oranları, yeni = dal kodunun güncel oranları.",
        f"Puanlanan {len(ortak)}; skoru 0,05+ değişen {len(deg)}: " + (", ".join(f"{k} {v:+.2f}" for k, v in uc) or "–"),
        f"Takip listesi eski ({len(te)}): {', '.join(te) or '–'}",
        f"Takip listesi yeni ({len(ty)}): {', '.join(ty) or '–'}",
        f"Giren: {', '.join(k for k in ty if k not in te) or '–'}; çıkan: {', '.join(k for k in te if k not in ty) or '–'}",
        f"Sepet (sonraki dengeleme) eski: {', '.join(se) or '–'}",
        f"Sepet yeni: {', '.join(sy) or '–'}",
        "Banka ve sigortalar skor [bileşenler; F/K; reel kâr büyümesi] eski -> yeni:",
    ]
    sat += [banka_satiri(k, e, y) for k in bankalar if k in e.index or k in y.index]
    sat.append("Düşüşte dayananlar yalnız fiyatla seçilir; mali tablo düzeltmesinden etkilenmez. "
               "Canlıya geçiş Mustafa'nın onayıyla. Yatırım tavsiyesi değildir.")
    return sat


def main() -> int:
    from src import metrikler, tms29

    tms29.yukle()
    asama = os.environ.get("SECIM_ASAMA", "eski")
    df = tara()
    if asama == "eski":
        ARA.parent.mkdir(parents=True, exist_ok=True)
        df.to_pickle(ARA)
        print(f"[secim] eski tarama {len(df)} hisse -> {ARA}")
        return 0
    eski = pd.read_pickle(ARA)
    te_df, ty_df = takip(eski), takip(df)
    te, ty = list(te_df["kod"]), list(ty_df["kod"])
    sat = ozet(eski, df, te, ty, sepet(te_df), sepet(ty_df), sorted(metrikler.BANKALAR | SIGORTA))
    OZET.parent.mkdir(parents=True, exist_ok=True)
    OZET.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat))
    return 0


if __name__ == "__main__":
    sys.exit(main())
