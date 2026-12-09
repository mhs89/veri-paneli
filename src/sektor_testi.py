"""Sektör rüzgârı testi (8 Ara 2026, kullanıcı isteği). Kurallar sonuca bakılmadan önce sabitlendi.

Sektör endekslerinin geçmişi veri kaynağından alınamadığı için her sektör, o sektörün bugünkü endeks üyesi hisselerin
eşit ağırlıklı haftalık sepetiyle kurulur (en az 3 hisse). Her 13 haftada bir (çeyrek) yeniden seçilir.

  A. Sektör momentumu: son 26 haftada en çok yükselen 3 sektör, eşit ağırlık. (Akademik bulgu: Moskowitz-Grinblatt
     1999 "sektör momentumu", hisse momentumunun önemli kısmını açıklar.)
  B. Makro rüzgâr: her sektörün son 52 haftalık getirisinin dolar/TL, Brent petrol ve politika faizi değişimine
     duyarlılığı (beta) ölçülür; son 13 haftada hangi yönde hareket ettiklerine göre (yukarı +1, aşağı −1) beta × yön
     toplamı en yüksek 3 sektör.
  C. A ve B'nin sıralarının ortalaması, en iyi 3 sektör.
Kıyas: tüm sektör sepetlerinin eşit ağırlığı (aynı evren), BIST 100, ve her çeyrek rastgele 3 sektör seçen 300 portföy.
Ölçüt (önceden): 2020-2025'te eşit ağırlıklı sektörlerden yıllık en az 3 puan fazla, farklı sonuç veren 6 aylık
dönemlerin en az %60'ında daha iyi, rastgele 3 sektör seçimlerinin en az %90'ından iyi, 2026'da eşit ağırlığın
gerisinde kalmamak.

Test edilemeyen: sektörel haber / düzenleyici duyuru akışının geçmişi ücretsiz kaynakta yok. Canlıda uyarı olarak
kullanılabilir (src/sektor_gelismeleri.py), ama karar kuralına geçmeden önce kayıt birikmeli.

    python -m src.sektor_testi -> raporlar/sektor_testi_<tarih>.md
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
REFERANS = (pd.Timestamp("2020-01-01"), pd.Timestamp("2025-12-31"))
MALIYET = 0.004
ADIM = 13
N_SEKTOR = 3


def sepetler(getiri: pd.DataFrame, harita: dict[str, str], en_az: int = 3) -> pd.DataFrame:
    """Sektör -> eşit ağırlıklı haftalık getiri (o hafta fiyatı olan üyelerin ortalaması)."""
    gruplar: dict[str, list[str]] = {}
    for kod, sek in harita.items():
        if kod in getiri.columns:
            gruplar.setdefault(sek, []).append(kod)
    return pd.DataFrame({s: getiri[k].mean(axis=1, skipna=True) for s, k in gruplar.items() if len(k) >= en_az})


def momentum_sirasi(endeks: pd.DataFrame, t: pd.Timestamp, hafta: int = 26) -> pd.Series:
    s = endeks.loc[:t]
    if len(s) <= hafta:
        return pd.Series(dtype=float)
    return (s.iloc[-1] / s.iloc[-1 - hafta] - 1).dropna()


def makro_puani(sek_g: pd.DataFrame, faktorler: pd.DataFrame, t: pd.Timestamp) -> pd.Series:
    """Son 52 haftada sektör getirisinin faktör değişimlerine betası × faktörün son 13 haftalık yönü."""
    g = sek_g.loc[:t].tail(52)
    f = faktorler.loc[:t]
    fd = f.pct_change(fill_method=None).reindex(g.index)
    if "faiz" in f:
        fd["faiz"] = f["faiz"].diff().reindex(g.index)
    yon = np.sign(f.iloc[-1] - f.iloc[-14]) if len(f) > 14 else pd.Series(0.0, index=f.columns)
    puan = pd.Series(0.0, index=g.columns)
    for c in fd.columns:
        x = fd[c]
        if x.notna().sum() < 26 or x.var() == 0 or pd.isna(yon.get(c)):
            continue
        z = (x - x.mean()) / x.std()
        for s in g.columns:
            y = g[s]
            ok = y.notna() & z.notna()
            if ok.sum() >= 26:
                beta = float(np.cov(y[ok], z[ok])[0, 1] / z[ok].var())
                puan[s] += beta * yon[c]
    return puan


def secimler(sek_g: pd.DataFrame, faktorler: pd.DataFrame, tarihler, kural: str, rng=None) -> dict:
    endeks = (1 + sek_g.fillna(0.0)).cumprod().where(sek_g.notna().cumsum() > 0)
    out = {}
    for t in tarihler:
        mevcut = [s for s in sek_g.columns if sek_g[s].loc[:t].notna().sum() >= 30]
        if len(mevcut) < N_SEKTOR:
            continue
        if kural == "rastgele":
            out[t] = list(rng.choice(mevcut, size=N_SEKTOR, replace=False))
            continue
        m = momentum_sirasi(endeks[mevcut], t)
        if kural == "momentum":
            out[t] = list(m.nlargest(N_SEKTOR).index)
            continue
        mk = makro_puani(sek_g[mevcut], faktorler, t)
        if kural == "makro":
            out[t] = list(mk.nlargest(N_SEKTOR).index)
        else:
            birlesik = (m.rank(pct=True).reindex(mevcut).fillna(0.5) + mk.rank(pct=True).reindex(mevcut).fillna(0.5)) / 2
            out[t] = list(birlesik.nlargest(N_SEKTOR).index)
    return out


def deger(sek_g: pd.DataFrame, secim: dict) -> pd.Series:
    w = pd.DataFrame(np.nan, index=sek_g.index, columns=sek_g.columns)
    for t, s in secim.items():
        w.loc[t] = 0.0
        w.loc[t, s] = 1.0 / len(s)
    w = w.ffill().fillna(0.0)
    ws = w.shift(1).fillna(0.0)
    r = (ws * sek_g.fillna(0.0)).sum(axis=1) - w.diff().abs().sum(axis=1).shift(1).fillna(0.0) * MALIYET / 2
    return (1 + r).cumprod()


def yillik(s: pd.Series, a, b=None) -> float:
    q = s[(s.index >= a) & ((s.index <= b) if b is not None else True)].dropna()
    if len(q) < 5:
        return np.nan
    yil = (q.index[-1] - q.index[0]).days / 365.25
    return (q.iloc[-1] / q.iloc[0]) ** (1 / yil) - 1


def toplam(s: pd.Series, a, b=None) -> float:
    q = s[(s.index >= a) & ((s.index <= b) if b is not None else True)].dropna()
    return float(q.iloc[-1] / q.iloc[0] - 1) if len(q) > 2 else np.nan


def dusus(s: pd.Series, a, b) -> float:
    q = s[(s.index >= a) & (s.index <= b)].dropna()
    return float((q / q.cummax() - 1).min()) if len(q) else np.nan


def karar(ad: str, st: pd.Series, esit: pd.Series, rastgele: np.ndarray, donem: pd.DataFrame,
          kilitli: bool = False) -> tuple[bool, list]:
    dy = yillik(st, *REFERANS) - yillik(esit, *REFERANS)
    fark = (pd.to_numeric(donem[ad], errors="coerce") - pd.to_numeric(donem["Eşit ağırlık (tüm sektörler)"], errors="coerce")).dropna()
    fark = fark[fark.abs() >= 0.005]
    oran = float((fark > 0).mean()) if len(fark) else 0.0
    yuzde = float((rastgele < toplam(st, *REFERANS)).mean())
    o26 = REFERANS[1] + pd.Timedelta(days=1)
    k = [(f"Eşit ağırlıktan yıllık en az 3 puan fazla ({dy*100:+.1f} puan)", dy >= 0.03),
         (f"Farklı 6 aylık dönemlerin en az %60'ında daha iyi (%{oran*100:.0f})", oran >= 0.6),
         (f"Rastgele 3 sektör seçiminin en az %90'ından iyi (%{yuzde*100:.0f})", yuzde >= 0.9)]
    if kilitli:
        return all(v for _, v in k), k + [("Kilitli dönem (2026) açılmadı; son karar onunla birlikte verilir", True)]
    k += [(f"2026'da eşit ağırlığın gerisinde kalmadı ({toplam(st, o26)*100:+.0f}% / {toplam(esit, o26)*100:+.0f}%)",
          toplam(st, o26) >= toplam(esit, o26))]
    return all(v for _, v in k), k


def main() -> int:
    import borsapy as bp

    from src import dagilim_testi as dt
    from src import evren as ev
    from src.geri_test import veri_hazirla
    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    fiyatlar, endeks, _, _, enflasyon = veri_hazirla({**kural, "evren_endeks": "XUTUM"})
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(endeks.index)
    getiri = kapanis.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(-0.6, 1.5)
    harita = ev.sektor_haritasi()
    sek_g = sepetler(getiri, harita)
    uye = pd.Series(harita).value_counts()
    print(f"[bilgi] sektörü bilinen hisse: {len(harita)}, sepet sayısı: {sek_g.shape[1]}", file=sys.stderr)

    idx = endeks.index
    faktor = pd.DataFrame(index=idx)
    try:
        u = bp.FX("USD").history(start="2017-01-01")["Close"]
        u.index = pd.to_datetime(u.index).tz_localize(None)
        faktor["dolar"] = u.resample("W-FRI").last().reindex(idx, method="ffill")
    except Exception as e:
        print(f"[uyari] dolar: {e}", file=sys.stderr)
    try:
        import yfinance as yf
        b = yf.Ticker("BZ=F").history(start="2017-01-01", auto_adjust=False)["Close"]
        b.index = pd.to_datetime(b.index).tz_localize(None)
        faktor["brent"] = b.resample("W-FRI").last().reindex(idx, method="ffill")
    except Exception as e:
        print(f"[uyari] Brent: {e}", file=sys.stderr)
    try:
        _, faiz, *_ = dt.veri_topla("2018-01-01")
        if faiz is not None:
            f = faiz[~faiz.index.duplicated(keep="last")].sort_index()
            faktor["faiz"] = f.reindex(idx, method="ffill")
    except Exception as e:
        print(f"[uyari] faiz: {e}", file=sys.stderr)
    print(f"[bilgi] makro faktörler: {list(faktor.columns)}", file=sys.stderr)

    t0 = idx[idx >= REFERANS[0] - pd.Timedelta(days=7)]
    tarihler = list(t0[::ADIM])
    seriler = {
        "A. Sektör momentumu (en güçlü 3)": deger(sek_g, secimler(sek_g, faktor, tarihler, "momentum")),
        "B. Makro rüzgâr (dolar, petrol, faiz duyarlılığı)": deger(sek_g, secimler(sek_g, faktor, tarihler, "makro")),
        "C. Momentum + makro": deger(sek_g, secimler(sek_g, faktor, tarihler, "birlesik")),
        "Eşit ağırlık (tüm sektörler)": deger(sek_g, {t: [s for s in sek_g.columns if sek_g[s].loc[:t].notna().sum() >= 30]
                                                       for t in tarihler}),
    }
    rng = np.random.default_rng(11)
    rastgele = np.array([toplam(deger(sek_g, secimler(sek_g, faktor, tarihler, "rastgele", rng)), *REFERANS)
                         for _ in range(300)])
    bist = endeks / endeks.iloc[0]
    from src import dogruluk as dg

    acik = dg.kilit_acik_mi("sektor_testi")
    if acik:
        dg.kilit_acilisi_kaydet("sektor_testi")
    donem = dt.donemler({**seriler, "BIST 100": bist}, enflasyon, REFERANS[0], idx[-1] if acik else REFERANS[1])
    dsr = {}
    for ad, st in seriler.items():
        if ad[:2] in ("A.", "B.", "C."):
            f = dg.fazla_getiri(st, enflasyon, *REFERANS)
            dg.deneme_kaydet("sektor_testi", ad, "6 ay", f)
            dsr[ad] = f
    dsr_md = "\n".join(dg.dsr_md(ad, dg.deflated_sharpe(f, dg.deneme_sayisi(), dg.sharpe_varyansi("6 ay")))
                       for ad, f in dsr.items())
    o26 = REFERANS[1] + pd.Timedelta(days=1)
    ozet, kararlar = [], {}
    for ad, s in {**seriler, "BIST 100": bist}.items():
        ozet.append({"Strateji": ad, "Yıllık getiri 2020-2025": yillik(s, *REFERANS),
                     "En büyük düşüş": dusus(s, *REFERANS), "2026": toplam(s, o26) if acik else None})
        if ad[:2] in ("A.", "B.", "C."):
            kararlar[ad] = karar(ad, s, seriler["Eşit ağırlık (tüm sektörler)"], rastgele, donem, kilitli=not acik)

    def y(v):
        return f"%{v*100:+.0f}" if v is not None and pd.notna(v) else "–"
    oz = pd.DataFrame(ozet)
    for c in oz.columns[1:]:
        oz[c] = oz[c].map(y)
    for c in donem.columns[1:]:
        donem[c] = donem[c].map(y)
    karar_md = "\n\n".join(f"**{ad}: {'GEÇTİ' if g else 'geçmedi'}**\n\n" + "\n".join(f"- {'✅' if v else '❌'} {m}" for m, v in k)
                           for ad, (g, k) in kararlar.items())
    son_t = idx[-1]
    son_m = secimler(sek_g, faktor, [son_t], "momentum")
    son_mk = secimler(sek_g, faktor, [son_t], "makro")
    metin = f"""# Sektör rüzgârı testi ({date.today():%d.%m.%Y})

Sektör endekslerinin geçmişi alınamadığı için her sektör, bugünkü endeks üyelerinin eşit ağırlıklı sepetiyle kuruldu
({sek_g.shape[1]} sektör, en az 3 hisse). Çeyrekte bir yeniden seçim, %{MALIYET*100:.1f} gidiş-dönüş maliyeti, temettü hariç.
Kurallar test öncesinde sabitlendi. Bilgi amaçlıdır, yatırım tavsiyesi değildir.

## Sonuç

{karar_md}

## Özet

{oz.to_markdown(index=False)}

Rastgele 3 sektör seçen 300 portföyün 2020-2025 toplam getirisi: ortanca {y(float(np.median(rastgele)))}, en iyi %10 {y(float(np.quantile(rastgele, 0.9)))} ve üstü.

{dg.kilit_md("sektor_testi", acik)}

### Deflated Sharpe (6 aylık, enflasyon üstü getiri, 2020-2025)

{dsr_md}

## Her 6 aylık dönem

{donem.to_markdown(index=False)}

## Bugün hangi sektörler öne çıkıyor?

- Momentuma göre: {", ".join(next(iter(son_m.values()), [])) or "–"}
- Makro rüzgâra göre: {", ".join(next(iter(son_mk.values()), [])) or "–"}

## Sınırlar

- Sektör üyeleri bugünkü listedir; geçmişte endeksten çıkan hisseler yok (hayatta kalma yanılgısı lehine çalışır).
- Sektörel haber, düzenleyici duyuru ve olay akışının geçmişi ücretsiz kaynakta yok; test edilemedi. Canlıda uyarı olarak
  kullanılabilir, kayıt birikince aynı ölçütle test edilir.
- Sepet üye sayıları: {", ".join(f"{s} {n}" for s, n in uye.items())}.
- Canlı kurallar değişmedi.
"""
    (KOK / "raporlar" / f"sektor_testi_{date.today().isoformat()}.md").write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
