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


def main() -> int:
    from src import evren as evm
    ev = evm.evren_verisi(tanilama=False)
    alt = aa.alt_sektor_haritasi()
    ev["sektor"] = ev.index.to_series().map(alt).fillna(ev["sektor"])
    from src import veri
    satir = [f"Finans adil tanı {pd.Timestamp.now():%Y-%m-%d %H:%M} · kaynak İş Yatırım tarama + kendi oranlar "
             f"({len(ev)} hisse); havuz {len(fa.havuz(ev, 'XXXX'))} likit finans şirketi"]
    kodlar = ["KTLEV"] + [k for k in fa.havuz(ev, "KTLEV") if k != "KTLEV"][:14]
    bos_once = bos_sonra = 0
    for kod in kodlar:
        if kod not in ev.index:
            satir.append(f"{kod}: evrende yok")
            continue
        try:
            fiyat = float(veri.fiyat_gecmisi(kod, "1mo")["Close"].dropna().iloc[-1])
        except Exception:
            satir.append(f"{kod}: fiyat yok")
            continue
        r = ev.loc[kod]
        gercek = fa.finans_mi
        fa.finans_mi = lambda g: False          # eski yöntem
        try:
            eski = aa.hesapla(kod, ev, fiyat, alt=alt)
        finally:
            fa.finans_mi = gercek
        t = _tekrar(kod)
        yeni = aa.hesapla(kod, ev, fiyat, alt=alt, tekrar=t)
        bos_once += eski.get("alt") is None
        bos_sonra += yeni.get("alt") is None
        ek = f" tek seferlik oran {t['oran']:.2f} {[c[0] for c in t['ceyrekler']]}" if t and t["ceyrekler"] else ""
        satir.append(f"{kod} ({r.get('sektor')}) fiyat {fiyat:.2f} F/K {r.get('fk'):.1f} PD/DD {r.get('pddd'):.2f} "
                     f"ROE {r.get('roe', float('nan')):.0%}{ek}\n  eski: {_kisa(eski, fiyat)}\n  yeni: {_kisa(yeni, fiyat)}")
        if kod == "KTLEV":
            c = ad.canli_adil_deger(kod, ev, fiyat=fiyat)
            satir.append("  diğer modeller: " + (", ".join(f"{m['model']} {m['potansiyel']:+.0%}"
                                                          f"{'' if m['kullanildi'] else '*'}" for m in c["modeller"])
                                                 or "yok") + f" · {c.get('neden') or ''}")
            grup, uy = aa.grup_uyeleri(kod, ev, alt)
            h = pd.to_numeric(ev["hacim_3a_mn_usd"], errors="coerce")
            satir.append(f"  alt grup '{grup}': {len(uy)} üye, likit (>=1 mn $) {int((h.reindex(uy) >= 1).sum())}")
    satir.append(f"Aralığı boş kalan: eski {bos_once}, yeni {bos_sonra} / {len(kodlar)} (* = aşırı uç, kullanılmadı)")
    metin = "\n".join(satir)
    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    CIKTI.write_text(metin + "\n", encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
