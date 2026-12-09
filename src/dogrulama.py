"""Veri doğrulama: aynı veriyi iki ayrı kaynaktan karşılaştırır, sapmaları işaretler.

- Fiyat: TradingView (borsapy) ve Yahoo Finance
- F/K, PD/DD, piyasa değeri: İş Yatırım (borsapy) ve Yahoo Finance
- Kurum hedefi: hedeffiyat.com.tr ortalaması ve İş Yatırım hedefi (eski kalmış hedefleri yakalamak için)

Kullanım:
    python -m src.dogrulama            # takip listesi
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent

ESIKLER = {"fiyat": 0.02, "fk": 0.15, "pddd": 0.15, "piyasa_degeri": 0.10, "hedef": 0.25}


def sapma(a, b) -> float | None:
    if a in (None, 0) or b in (None, 0):
        return None
    try:
        return abs(float(a) / float(b) - 1)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def degerlendir(satir: dict) -> list[str]:
    """Eşiği aşan sapmaları ve şüpheli değerleri listeler."""
    uyarilar = []
    for alan, esik in ESIKLER.items():
        s = sapma(satir.get(f"{alan}_1"), satir.get(f"{alan}_2"))
        if s is not None and s > esik:
            uyarilar.append(f"{alan}: kaynaklar arası fark %{s*100:.0f}")
    fiyat, hedef = satir.get("fiyat_1"), satir.get("hedef_1")
    if fiyat and hedef and hedef / fiyat - 1 > 1.0:
        uyarilar.append("hedef potansiyeli %100'ün üstünde: kurum hedeflerinin tarihini kontrol edin")
    if satir.get("fk_1") is not None and satir["fk_1"] <= 0:
        uyarilar.append("F/K negatif veya sıfır (zarar)")
    return uyarilar


def _guvenli(fn):
    try:
        return fn()
    except Exception as e:
        print(f"[uyari] {type(e).__name__}: {e}", file=sys.stderr)
        return None


def _son(df) -> float | None:
    """Son geçerli kapanış (bugünün satırı henüz boş olabilir)."""
    if df is None or not len(df):
        return None
    kapanis = df["Close"].dropna()
    return float(kapanis.iloc[-1]) if len(kapanis) else None


def topla(kod: str) -> dict:
    import borsapy as bp
    import yfinance as yf

    t = bp.Ticker(kod)
    info = _guvenli(lambda: t.info)
    al = (lambda k: _guvenli(lambda: info.get(k))) if info is not None else (lambda k: None)
    y = _guvenli(lambda: yf.Ticker(f"{kod}.IS").info) or {}
    yh = _guvenli(lambda: yf.Ticker(f"{kod}.IS").history(period="5d"))
    bh = _guvenli(lambda: t.history(period="5d"))
    hedef = _guvenli(lambda: t.analyst_price_targets) or {}
    isy = _guvenli(lambda: t.recommendations) or {}
    return {
        "kod": kod,
        "fiyat_1": _son(bh), "fiyat_2": _son(yh),
        "fk_1": al("trailingPE"), "fk_2": y.get("trailingPE"),
        "pddd_1": al("priceToBook"), "pddd_2": y.get("priceToBook"),
        "piyasa_degeri_1": al("marketCap"), "piyasa_degeri_2": y.get("marketCap"),
        "hedef_1": hedef.get("mean"), "hedef_2": isy.get("target_price"),
        "analist_sayisi": hedef.get("numberOfAnalysts"),
    }


def rapor(satirlar: list[dict]) -> str:
    tablo = []
    for s in satirlar:
        uy = degerlendir(s)
        f = lambda v, d=2: "–" if v is None else (f"{v/1e9:,.1f} mlr" if v > 1e8 else f"{v:,.{d}f}")
        tablo.append({
            "Hisse": s["kod"],
            "Fiyat (TV / Yahoo)": f"{f(s['fiyat_1'])} / {f(s['fiyat_2'])}",
            "F/K (İşY / Yahoo)": f"{f(s['fk_1'])} / {f(s['fk_2'])}",
            "PD/DD (İşY / Yahoo)": f"{f(s['pddd_1'])} / {f(s['pddd_2'])}",
            "Piyasa değeri (İşY / Yahoo)": f"{f(s['piyasa_degeri_1'])} / {f(s['piyasa_degeri_2'])}",
            "Hedef (hedeffiyat ort. / İşY)": f"{f(s['hedef_1'])} / {f(s['hedef_2'])}",
            "Durum": "; ".join(uy) if uy else "tutarlı",
        })
    df = pd.DataFrame(tablo)
    sorunlu = (df["Durum"] != "tutarlı").sum()
    return f"""# Veri doğrulama – {date.today().isoformat()}

{len(df)} hisseden {sorunlu} tanesinde sapma veya şüpheli değer var.
Eşikler: fiyat %{ESIKLER['fiyat']*100:.0f}, F/K ve PD/DD %{ESIKLER['fk']*100:.0f}, piyasa değeri %{ESIKLER['piyasa_degeri']*100:.0f}, hedef %{ESIKLER['hedef']*100:.0f}.

{df.to_markdown(index=False)}

## Nasıl okunur

- İki kaynak birbirini tutuyorsa veri büyük ihtimalle doğrudur.
- F/K farkı her zaman hata değildir: kaynaklar farklı dönem kârı (son 12 ay / yıllık) veya enflasyon muhasebeli (TMS 29) kâr kullanabilir. Fark büyükse KAP'taki son bilançoyla kontrol edin.
- Yahoo'nun PD/DD ve F/K değerleri bazı şirketlerde (döviz raporlayan THYAO, ENKAI, PGSUS gibi) birim karışıklığı nedeniyle hatalıdır; bu durumda İş Yatırım değeri esas alınır.
- "Hedef potansiyeli %100'ün üstünde": hedeffiyat.com.tr ortalaması eski tarihli hedefleri de içerebilir. Son bilançodan sonra verilen hedeflere bakın.
- "–" o kaynaktan veri alınamadı demektir.
"""


def main() -> int:
    from src.tarama import takip_listesi

    satirlar = [topla(k) for k in takip_listesi()]
    metin = rapor(satirlar)
    (KOK / "raporlar" / f"dogrulama_{date.today().isoformat()}.md").write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
