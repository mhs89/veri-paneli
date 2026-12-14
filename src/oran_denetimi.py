"""Tüm hisselerde oran denetimi (Mustafa 14.12.2026 'önce yanlışlarımızı düzeltelim').

`python -m src.oranlar` bizim hesabımızı (data/oranlar.csv) İş Yatırım ve Yahoo ile yan yana yazar. Bu modül o tablodan
~10 satırlık özet çıkarır: kaç hissede %10'dan büyük fark var, bilançosu eski kalan hisseler, en kötü 10 örnek ve
olası nedeni. Hiçbir şeyi düzeltmez; düzeltme ayrı iştir. Çıktı: raporlar/oran_denetimi_ozet_<tarih>.txt.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
ESIK = 0.10
ORANLAR = {"fk": "F/K", "pddd": "PD/DD", "fd_favok": "FD/FAVÖK", "roe": "ROE"}


def _ceyrek(s) -> tuple[int, int] | None:
    try:
        y, c = str(s).split("Q")
        return int(y), int(c)
    except Exception:
        return None


def neden(r: pd.Series, en_yeni: dict) -> str:
    from src.oranlar import DOVIZ_RAPORLAYAN

    q, grup = _ceyrek(r.get("son_ceyrek")), r.get("finans_turu") or "sanayi"
    tum = max(en_yeni.values()) if en_yeni else None
    if q and tum and q < tum:
        return (f"eski çeyrek ({q[0]}Q{q[1]}; evrende {tum[0]}Q{tum[1]} var"
                + (", grubun tamamı eski)" if en_yeni.get(grup, tum) < tum else ")"))
    if r.name in DOVIZ_RAPORLAYAN:
        return "Yahoo döviz birimi"
    if abs(pd.to_numeric(r.get("tek_seferlik_pay"), errors="coerce") or 0) >= 0.25:
        return "tek seferlik kâr"
    fi = pd.to_numeric(r.get("fark_fk_isy"), errors="coerce")
    fy = pd.to_numeric(r.get("fark_fk_yahoo"), errors="coerce")
    if pd.notna(fi) and fi <= ESIK and pd.notna(fy) and fy > ESIK:
        return "yalnız Yahoo farklı (dönem/kâr tanımı)"
    if pd.notna(fi) and fi > ESIK and (pd.isna(fy) or fy <= ESIK):
        return "yalnız İş Yatırım hazır oranı farklı"
    return "incele"


def ozet(df: pd.DataFrame, bugun: date) -> list[str]:
    hes = df[df["son_ceyrek"].notna()] if "son_ceyrek" in df else df.iloc[0:0]
    grup = hes.get("finans_turu", pd.Series("sanayi", index=hes.index)).fillna("sanayi")
    qs = hes["son_ceyrek"].map(_ceyrek)
    en_yeni = {g: max(q for q in qs[grup == g] if q) for g in grup.unique() if any(qs[grup == g])}
    tum = max(en_yeni.values()) if en_yeni else None
    eski = [k for k in hes.index if qs[k] and tum and qs[k] < tum]
    satir = [f"Oran denetimi ({bugun}): {len(df)} hisse, kendi hesabı olan {len(hes)}; eşik %{ESIK*100:.0f} "
             f"(ROE 5 puan)."]
    for o, ad in ORANLAR.items():
        p = []
        for k, kad in (("isy", "İş Y."), ("yahoo", "Yahoo")):
            c = pd.to_numeric(df.get(f"fark_{o}_{k}"), errors="coerce") if f"fark_{o}_{k}" in df else pd.Series(dtype=float)
            esik = 0.05 if o == "roe" else ESIK
            p.append(f"{kad} {int((c > esik).sum())}/{int(c.notna().sum())}")
        satir.append(f"{ad}: farklı {', '.join(p)}")
    dag = ", ".join(f"{g} {sum(1 for k in hes.index if grup[k] == g and qs[k] == q)}/{int((grup == g).sum())} "
                    f"hissede {q[0]}Q{q[1]}" for g, q in en_yeni.items())
    satir.append(f"En yeni çeyrek: {dag}. Eski kalan {len(eski)}: {', '.join(sorted(eski)[:15])}"
                 f"{' …' if len(eski) > 15 else ''}")
    sut = [f"fark_{o}_{k}" for o in ("fk", "pddd", "fd_favok") for k in ("isy", "yahoo") if f"fark_{o}_{k}" in df]
    fark = df[sut].apply(pd.to_numeric, errors="coerce").max(axis=1) if sut else pd.Series(dtype=float)
    for kod in fark.sort_values(ascending=False).dropna().index[:10]:
        r = df.loc[kod]
        f = lambda v: "–" if pd.isna(pd.to_numeric(v, errors="coerce")) else f"{float(v):.2f}"
        satir.append(f"{kod}: F/K bizim {f(r.get('fk'))} İş Y. {f(r.get('fk_isy'))} Yahoo {f(r.get('fk_yahoo'))}, "
                     f"PD/DD {f(r.get('pddd'))}/{f(r.get('pddd_isy'))}/{f(r.get('pddd_yahoo'))}, en büyük fark "
                     f"%{fark[kod]*100:.0f}; neden: {neden(r, en_yeni)}")
    sayac = pd.Series([neden(df.loc[k], en_yeni).split(" (")[0] for k in fark[fark > ESIK].index]).value_counts()
    satir.append("Fark nedenleri (eşik üstü): " + ", ".join(f"{k} {v}" for k, v in sayac.items()))
    bank = [k for k in hes.index if grup[k] == "banka"]
    if bank:
        g = lambda v: "–" if pd.isna(pd.to_numeric(v, errors="coerce")) else f"{float(v):.2f}"
        satir.append("Bankalar F/K bizim/İş Y./Yahoo (çeyrek): " + "; ".join(
            f"{k} {g(df.loc[k].get('fk'))}/{g(df.loc[k].get('fk_isy'))}/{g(df.loc[k].get('fk_yahoo'))} "
            f"({df.loc[k].get('son_ceyrek')})" for k in sorted(bank)))
    satir.append("Temettü verimi ve borç oranlarında ikinci kaynak yok; karşılaştırılmadı. Yatırım tavsiyesi değildir.")
    return satir


def main() -> int:
    from src.oranlar import CSV

    if not CSV.exists():
        print("[hata] data/oranlar.csv yok; önce python -m src.oranlar", file=sys.stderr)
        return 1
    df = pd.read_csv(CSV, index_col=0)
    bugun = date.today()
    s = ozet(df, bugun)
    (KOK / "raporlar").mkdir(exist_ok=True)
    (KOK / "raporlar" / f"oran_denetimi_ozet_{bugun.isoformat()}.txt").write_text("\n".join(s) + "\n", encoding="utf-8")
    print("\n".join(s))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
