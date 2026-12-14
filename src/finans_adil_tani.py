"""Tanı (tek seferlik, Actions): finans şirketlerinde adil aralık eski ve yeni yöntemle. Özet ~15 satır.

python -m src.finans_adil_tani  ->  raporlar/finans_adil_tani_ozet.txt (ve ekrana)
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from src import adil_aralik as aa
from src import adil_deger as ad
from src import finans_adil as fa

KOK = Path(__file__).resolve().parents[1]
CIKTI = KOK / "raporlar" / "finans_adil_tani_ozet.txt"


def _tekrar(kod: str) -> dict | None:
    from src import metrikler
    from src import sirket_raporu as sr
    from src import temel_ozet as to
    try:
        gs = to.gelir_serileri(sr.temel_tablolar(kod, kod in metrikler.BANKALAR).get("gelir"))
        return fa.tek_seferlik(gs["net_kar"]) if "net_kar" in gs else None
    except Exception as e:
        print(f"[uyari] {kod} çeyrek kârı: {e}", file=sys.stderr)
        return None


def _kisa(s: dict, fiyat: float) -> str:
    if s.get("alt") is not None:
        return f"{s['alt']:.2f}-{s['ust']:.2f} ({s['orta'] / fiyat - 1:+.0%}, {s['belirsizlik']})"
    m = ", ".join(f"{x['model']} {x['fiyatlar'][1]:.2f}{'' if x.get('kullanildi') else '*'}" for x in s["modeller"])
    return f"BOŞ [{m or 'model yok'}] {(s.get('neden') or '')[:70]}"


def _hareket(kod: str, alt, ust) -> str:
    from src import hareket_analizi as ha
    from src import hareket_yorumu as hy
    from src import teknik
    from src import veri
    try:
        df = veri.fiyat_gecmisi(kod, "2y")
        k = pd.to_numeric(df["Close"], errors="coerce").dropna()
        rsi = float(teknik.rsi(k).dropna().iloc[-1])
        hac = ha.hacim_orani(df, hy.GUN)
        y = hy.yorumla(k, alt, ust, rsi, hac, [])
        return f"{y['etiket']} (KAP bakılmadı): {y['metin']}"
    except Exception as e:
        return f"hareket hesaplanamadı: {e}"


def main() -> int:
    """finans_adil_gerekceli tanısı: eski (birleşik havuz, emsal PD/DD bandı) ve yeni yöntem yan yana."""
    from src import evren as evm
    from src import veri
    ev = evm.evren_verisi(tanilama=False)
    alt = aa.alt_sektor_haritasi()
    ev["sektor"] = ev.index.to_series().map(alt).fillna(ev["sektor"])
    v = fa.varsayimlari_getir()
    satir = [f"Finans gerekçeli tanı {pd.Timestamp.now():%Y-%m-%d %H:%M} · İş Yatırım tarama ({len(ev)} hisse)",
             "Varsayım: " + (f"k %{v['k'] * 100:.1f} ({v['k_metin']}), g %{v['g'] * 100:.1f} ({v['g_metin']}); "
                             f"ham {v.get('ham')}" if v else "ALINAMADI")]
    disi = fa.havuz(ev, "KTLEV")
    satir.append(f"KTLEV havuzu (banka dışı likit): {len(disi)} {disi[:12]}")
    finans = [k for k in ev.index if ev["sektor"].get(k) in fa.FINANS_GRUPLARI]
    banka = [k for k in fa.havuz(ev, "GARAN")][:4]
    kodlar = ["KTLEV"] + [k for k in finans if k != "KTLEV" and ev["sektor"].get(k) != fa.BANKA
                          and pd.to_numeric(ev.loc[k].get("hacim_3a_mn_usd"), errors="coerce") >= 1][:7] + banka
    for kod in kodlar:
        try:
            fiyat = float(veri.fiyat_gecmisi(kod, "1mo")["Close"].dropna().iloc[-1])
        except Exception:
            satir.append(f"{kod}: fiyat yok")
            continue
        r = ev.loc[kod]
        t = _tekrar(kod)
        fa.GEREKCELI = False
        try:
            eski = aa.hesapla(kod, ev, fiyat, alt=alt, tekrar=t)
        finally:
            fa.GEREKCELI = True
        yeni = aa.hesapla(kod, ev, fiyat, alt=alt, tekrar=t, varsayim=v)
        tf = fa.tarama_fiyati(r)
        m = "; ".join(f"{x['model']} {x['fiyatlar'][0]:.2f}-{x['fiyatlar'][2]:.2f}{'' if x.get('kullanildi') else '*'}"
                      for x in yeni["modeller"])
        satir.append(f"{kod} ({r.get('sektor')}) fiyat {fiyat:.2f} tarama {tf if tf is None else round(tf, 2)} "
                     f"PD/DD {r.get('pddd'):.2f} ROE {r.get('roe', float('nan')):.0%} oran "
                     f"{(t or {}).get('oran', 1):.2f}\n  eski: {_kisa(eski, fiyat)}\n  yeni: {_kisa(yeni, fiyat)} [{m}]")
        if kod == "KTLEV":
            satir.append("  hareket: " + _hareket(kod, yeni.get("alt"), yeni.get("ust")))
    metin = "\n".join(satir)
    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    CIKTI.write_text(metin + "\n", encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
