"""Tanı (tek seferlik, Actions, 15.12.2026): adil aralık fiyatın altında mı kalıyor? KTLEV ayrıntısı.

Mustafa: "KTLEV 5-7,38 az değil mi", "adil değerleri düşük borsada bile daha az çıkarman şaşırtıcı".
Ön kayıt finans_adil_k_olagan. Bütün likit hisselerde fiyatın aralığın altında / içinde / üstünde olma payı,
finans şirketlerinde eski k (politika/10Y + 5) ve yeni k (enflasyon beklentisi + reel faiz + risk primi) ile.
python -m src.adil_yanlilik_tani  ->  raporlar/adil_yanlilik_tani_ozet.txt (~30 satır)
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from src import adil_aralik as aa
from src import finans_adil as fa
from src.finans_adil_tani import _tekrar

KOK = Path(__file__).resolve().parents[1]
CIKTI = KOK / "raporlar" / "adil_yanlilik_tani_ozet.txt"
LIKIT_MN_USD = 0.5
ORNEK = ["KTLEV", "ANHYT", "ISMEN", "AKBNK", "ASELS", "THYAO"]


def _fiyat(kod: str) -> float | None:
    from src import veri
    try:
        return float(veri.fiyat_gecmisi(kod, "5d")["Close"].dropna().iloc[-1])
    except Exception:
        return None


def _yer(s: dict, fiyat: float) -> str | None:
    if s.get("alt") is None:
        return None
    return "alt" if fiyat < s["alt"] else ("ust" if fiyat > s["ust"] else "ic")


def _pay(yerler: list[str]) -> str:
    n = len(yerler)
    if not n:
        return "yok"
    return (f"n={n}: fiyat aralığın altında (ucuz) %{yerler.count('alt') / n * 100:.0f}, içinde "
            f"%{yerler.count('ic') / n * 100:.0f}, üstünde (pahalı) %{yerler.count('ust') / n * 100:.0f}")


def _kisa(s: dict, fiyat: float) -> str:
    if s.get("alt") is None:
        return "boş"
    return f"{s['alt']:.2f}-{s['ust']:.2f} (orta {s['orta'] / fiyat - 1:+.0%})"


def _ktlev_fiyat(satir: list[str]) -> None:
    """Bedelsiz kontrolü: düzeltilmiş seri, ham borsapy serisi, yfinance 52 hafta."""
    from src import veri
    import borsapy as bp
    try:
        d = veri.fiyat_gecmisi("KTLEV", "2y", onbellek=False)["Close"].dropna()
        h = veri._standartlastir(bp.Ticker("KTLEV").history(period="2y", interval="1d"))["Close"].dropna()
        y1 = d[d.index >= d.index[-1] - pd.Timedelta(days=365)]
        h1 = h[h.index >= h.index[-1] - pd.Timedelta(days=365)]
        oran = (h / h.shift(1)).dropna()
        sicrama = [f"{t:%d.%m.%Y} x{v:.2f}" for t, v in oran.items() if v < 0.85 or v > 1.18]
        satir.append(f"  KTLEV fiyat serisi: uygulama (düzeltilmiş) 52h {y1.min():.2f}-{y1.max():.2f}; ham borsapy 52h "
                     f"{h1.min():.2f}-{h1.max():.2f}; ham sıçramalar {sicrama[:6]}")
        aylik = d.resample("ME").last().tail(8)
        satir.append("  KTLEV aylık kapanış (düzeltilmiş): " + ", ".join(f"{t:%m.%y} {v:.2f}" for t, v in aylik.items()))
    except Exception as e:
        satir.append(f"  KTLEV fiyat serisi alınamadı: {type(e).__name__}: {e}")
    try:
        import yfinance as yf
        i = yf.Ticker("KTLEV.IS").info
        satir.append(f"  yfinance: 52h {i.get('fiftyTwoWeekLow')}-{i.get('fiftyTwoWeekHigh')}, F/K {i.get('trailingPE')}, "
                     f"PD/DD {i.get('priceToBook')}, hisse sayısı {i.get('sharesOutstanding')}")
    except Exception as e:
        satir.append(f"  yfinance alınamadı: {type(e).__name__}")


def main() -> int:
    from src import evren as evm
    ev = evm.evren_verisi(tanilama=False)
    alt = aa.alt_sektor_haritasi()
    ev["sektor"] = ev.index.to_series().map(alt).fillna(ev["sektor"])
    yeni_v = fa.varsayimlari_getir()
    ham = (yeni_v or {}).get("ham") or {}
    eski_v = fa.varsayimlar(**ham, olagan=False)
    on_v = fa.varsayimlar(tahvil=ham.get("tahvil"), enf_bekl=ham.get("enf_bekl"), tufe=ham.get("tufe"), olagan=False)
    hacim = pd.to_numeric(ev.get("hacim_3a_mn_usd"), errors="coerce")
    kodlar = [k for k in ev.index if pd.notna(hacim.get(k)) and hacim.get(k) >= LIKIT_MN_USD]
    with ThreadPoolExecutor(max_workers=8) as h:
        fiyatlar = dict(zip(kodlar, h.map(_fiyat, kodlar)))

    def v_txt(v):
        return f"k %{v['k'] * 100:.1f}, g %{v['g'] * 100:.1f} ({v['k_metin']})" if v else "yok"

    satir = [f"Adil değer yanlılık tanısı {pd.Timestamp.now():%Y-%m-%d %H:%M} · {len(kodlar)} likit hisse, ham {ham}",
             f"Eski k: {v_txt(eski_v)}", f"10Y ile (bilgi): {v_txt(on_v)}; 'yalnız k' = yeni k, eski kâr/ROE hesabı", f"Yeni k: {v_txt(yeni_v)}"]
    yer = {"finans_disi": [], "finans_eski": [], "finans_yeni": [], "finans_10y": [], "roe40": []}
    model_alt = {}
    ornek = {}
    for kod in kodlar:
        fiyat = fiyatlar.get(kod)
        if not fiyat:
            continue
        r = ev.loc[kod]
        finans = fa.finans_mi(ev["sektor"].get(kod))
        try:
            t = _tekrar(kod) if finans else None
            yeni = aa.hesapla(kod, ev, fiyat, alt=alt, tekrar=t, varsayim=yeni_v)
            eski = on = yeni
            if finans:
                fa.OLAGAN_YAKIN = fa.ROE_GUNCEL = False   # düzeltme öncesi kâr/ROE hesabı
                try:
                    t0 = _tekrar(kod)
                    eski = aa.hesapla(kod, ev, fiyat, alt=alt, tekrar=t0, varsayim=eski_v)
                    on = aa.hesapla(kod, ev, fiyat, alt=alt, tekrar=t0, varsayim=yeni_v)
                finally:
                    fa.OLAGAN_YAKIN = fa.ROE_GUNCEL = True
        except Exception as e:
            print(f"[uyari] {kod}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        for m in yeni["modeller"]:
            model_alt.setdefault(m["model"], []).append(m["fiyatlar"][1] < fiyat)
        if finans:
            for ad_, s in (("finans_eski", eski), ("finans_yeni", yeni), ("finans_10y", on)):
                if (y := _yer(s, fiyat)):
                    yer[ad_].append(y)
        elif (y := _yer(yeni, fiyat)):
            yer["finans_disi"].append(y)
            roe = pd.to_numeric(r.get("roe"), errors="coerce")
            if pd.notna(roe) and roe > 0.40:
                yer["roe40"].append(y)
        if kod in ORNEK:
            ornek[kod] = (fiyat, eski, yeni, on, t, r)
    satir += [f"Finans dışı: {_pay(yer['finans_disi'])}",
              f"  bunların ROE > %40 olanları: {_pay(yer['roe40'])}",
              f"Finans eski k: {_pay(yer['finans_eski'])}",
              f"Finans yalnız k: {_pay(yer['finans_10y'])}",
              f"Finans yeni k: {_pay(yer['finans_yeni'])}",
              "Model ortası fiyatın altında kalan pay: " + "; ".join(
                  f"{m} %{sum(v) / len(v) * 100:.0f} (n={len(v)})" for m, v in sorted(model_alt.items()))]
    for kod in ORNEK:
        if kod not in ornek:
            satir.append(f"{kod}: veri yok")
            continue
        fiyat, eski, yeni, on, t, r = ornek[kod]
        m = "; ".join(f"{x['model']} {x['fiyatlar'][0]:.2f}-{x['fiyatlar'][2]:.2f}{'' if x.get('kullanildi') else '*'}"
                      for x in yeni["modeller"])
        satir.append(f"{kod} ({r.get('sektor')}) fiyat {fiyat:.2f} F/K {r.get('fk')} PD/DD {r.get('pddd')} ROE "
                     f"{r.get('roe')} tekrar oranı {(t or {}).get('oran', 1):.2f}: eski {_kisa(eski, fiyat)} · yalnız k "
                     f"{_kisa(on, fiyat)} · yeni {_kisa(yeni, fiyat)} [{m}]")
        if kod == "KTLEV":
            try:
                from src import metrikler, temel_ozet as to, sirket_raporu as sr
                gs = to.gelir_serileri(sr.temel_tablolar(kod, kod in metrikler.BANKALAR).get("gelir"))
                nk = gs["net_kar"].dropna().tail(8)
                satir.append("  KTLEV çeyrek net kâr (mlr TL): " + ", ".join(f"{d} {v / 1e9:.1f}" for d, v in nk.items()))
                satir.append(f"  tek seferlik: {fa.tek_seferlik_metni(t)}")
                satir.append(f"  piyasa değeri mn TL {r.get('piyasa_degeri_mn_tl')}, özkaynak {r.get('ozkaynak')}, "
                             f"net kâr {r.get('net_kar')}")
            except Exception as e:
                satir.append(f"  KTLEV kâr serisi alınamadı: {type(e).__name__}: {e}")
            _ktlev_fiyat(satir)
    satir.append("Yalnız bilgi; puan, takip listesi, sepet değişmez. Yatırım tavsiyesi değildir.")
    metin = "\n".join(satir)
    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    CIKTI.write_text(metin + "\n", encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
