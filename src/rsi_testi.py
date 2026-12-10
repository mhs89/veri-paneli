"""RSI ölçeği testi: klasik (TL farkı) RSI mi, yüzde (logaritmik fiyat farkı) RSI mi?

Neden (10.12.2026, KTLEV): klasik RSI fiyat farkını TL olarak ölçer. Hisse 69 TL'den 3,7 TL'ye (%95) düştüğünde
dipteki haftaların TL kayıpları küçük kaldı; haftalık RSI 31'in altına inmedi, "aşırı satım" hiç görünmedi.
Yüzde ölçeğinde aynı dip 19,5'ti. Ölçek değişirse RSI kullanan kurallar (destek kalkanı, hacimli dip, tepe
ölçütü, portföy aşırı ısınma uyarısı, altın/gümüş sinyali) da değişir; bu yüzden değiştirmeden önce ölçülür.

Ölçümler (ikisi de aynı veriyle, config/on_kayit.yaml 10.12.2026 rsi_testi kaydı):
  1. Teşhis: 52 haftalık zirvesinin %60'tan fazla altındaki hisse-haftalarının kaçında RSI < 30 (aşırı satım
     görünüyor mu) ve 26 haftada %100'den fazla yükselmiş hisse-haftalarının kaçında RSI > 70.
  2. Kural sonuçları: RSI'lı sinyallerin 6 ve 12 aylık getirisi (src/filtre_testi.py ile aynı yöntem, 2020-2025).
  3. Gram altın: zirveden %10+ düşmüş ve haftalık RSI ≤ 35 sinyalinin 26 ve 52 hafta sonraki getirisi.

Kullanım: python -m src.rsi_testi   (rapor: raporlar/rsi_testi_<tarih>.md)
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import teknik
from src import teknik_filtreler as tf

KOK = Path(__file__).resolve().parent.parent
OLCEKLER = ("fark", "yuzde")
AD = {"fark": "klasik", "yuzde": "yüzde"}
COKUS, PATLAMA = 0.40, 1.0      # zirvenin %40'ı ya da altı; 26 haftada +%100
KURAL_PAYI = 0.02               # ön kayıt: yüzde ölçeği kuralları en fazla 2 puan kötüleştirebilir


def sinyaller(k: pd.DataFrame, v: pd.DataFrame, olcek: str) -> dict[str, pd.DataFrame]:
    eski = teknik.RSI_OLCEK
    teknik.RSI_OLCEK = olcek
    try:
        r = teknik.rsi(k)
        ad = AD[olcek]
        return {f"Aşırı satım RSI<30 ({ad})": r < 30,
                f"Aşırı alım RSI>70 ({ad})": r > 70,
                f"Destek kalkanı ({ad})": tf.destek_kalkani(k),
                f"Hacimli dip ({ad})": tf.hacimli_dip(k, v),
                f"Tepe, 4 ölçütten 2'si ({ad})": tf.tepe(k, v).fillna(False)}
    finally:
        teknik.RSI_OLCEK = eski


def teshis(k: pd.DataFrame, bas=None, bit=None) -> pd.DataFrame:
    zirve = k.rolling(52, min_periods=26).max()
    cokus = k <= COKUS * zirve
    patlama = k.pct_change(26, fill_method=None) > PATLAMA
    donem = pd.Series(True, index=k.index)
    if bas is not None:
        donem &= k.index >= pd.Timestamp(bas)
    if bit is not None:
        donem &= k.index <= pd.Timestamp(bit)
    satirlar = []
    for o in OLCEKLER:
        r = teknik.rsi(k, olcek=o)
        c, p = cokus[donem], patlama[donem]
        satirlar.append({"Ölçek": AD[o],
                         "Çöküşte hafta": int(c.sum().sum()),
                         "Çöküşte RSI<30": float((r[donem] < 30)[c].sum().sum() / max(c.sum().sum(), 1)),
                         "Çöküşte ortanca RSI": float(np.nanmedian(r[donem].where(c).to_numpy())),
                         "Patlamada hafta": int(p.sum().sum()),
                         "Patlamada RSI>70": float((r[donem] > 70)[p].sum().sum() / max(p.sum().sum(), 1)),
                         "Patlamada ortanca RSI": float(np.nanmedian(r[donem].where(p).to_numpy()))})
    return pd.DataFrame(satirlar)


def altin_testi(altin: pd.Series | None) -> pd.DataFrame:
    if altin is None or altin.dropna().empty:
        return pd.DataFrame()
    a = altin.dropna()
    zirveden = a / a.rolling(52, min_periods=26).max() - 1
    satirlar = []
    for o in OLCEKLER:
        r = teknik.rsi(a, olcek=o)
        s = (zirveden <= -0.10) & (r <= 35)
        # aynı dip için tekrar sinyalleri 13 hafta seyrelt
        idx, son = [], -10**9
        for i, v in enumerate(s.to_numpy()):
            if v and i - son >= 13:
                idx.append(i)
                son = i
        for ufuk in (26, 52):
            g = [a.iloc[i + ufuk] / a.iloc[i] - 1 for i in idx if i + ufuk < len(a)]
            satirlar.append({"Ölçek": AD[o], "Ufuk": f"{ufuk} hafta", "Sinyal": len(g),
                             "Ort. getiri": float(np.mean(g)) if g else np.nan,
                             "Yükselen": float(np.mean([x > 0 for x in g])) if g else np.nan})
    return pd.DataFrame(satirlar)


def karar(tablo: pd.DataFrame, tes: pd.DataFrame) -> tuple[bool, list[str]]:
    """Ön kayıtlı karar kuralı: (1) yüzde ölçeği çöküşleri klasikten daha çok 'aşırı satım' gösteriyor, (2) RSI'lı
    her kuralın 6 aylık ortalama BIST 100 farkı ve enflasyonu yenen oranı en fazla 2 puan kötüleşiyor."""
    notlar, gecti = [], True
    t = tes.set_index("Ölçek")
    if not t.loc["yüzde", "Çöküşte RSI<30"] > t.loc["klasik", "Çöküşte RSI<30"]:
        gecti = False
        notlar.append("Yüzde ölçeği çöküşleri daha çok göstermiyor.")
    alti = tablo[tablo["Ufuk"] == "6 ay"].set_index("Filtre")
    for ad in [f for f in alti.index if f.endswith("(klasik)")]:
        yeni = ad.replace("(klasik)", "(yüzde)")
        if yeni not in alti.index:
            continue
        for olcut in ("Ort. BIST 100 farkı", "Enflasyonu yenen"):
            e, y = alti.loc[ad].get(olcut), alti.loc[yeni].get(olcut)
            if pd.notna(e) and pd.notna(y) and y < e - KURAL_PAYI:
                gecti = False
                notlar.append(f"{yeni}: {olcut} {y*100:+.0f} puan, klasikte {e*100:+.0f} (2 puandan fazla kötü).")
    return gecti, notlar


def rapor(tablo: pd.DataFrame, tes: pd.DataFrame, alt: pd.DataFrame, gecti: bool, notlar: list[str],
          bas, bit, evren: int) -> str:
    from src.filtre_testi import _bicim

    def yuzde(t):
        t = t.copy()
        for c in t.columns:
            if "RSI<" in c or "RSI>" in c or c == "Yükselen":
                t[c] = t[c].map(lambda x: f"%{x*100:.0f}" if pd.notna(x) else "–")
            elif "ortanca" in c:
                t[c] = t[c].map(lambda x: f"{x:.0f}" if pd.notna(x) else "–")
            elif c == "Ort. getiri":
                t[c] = t[c].map(lambda x: f"%{x*100:+.0f}" if pd.notna(x) else "–")
        return t

    p = [f"# RSI ölçeği testi – {date.today():%d.%m.%Y}", "",
         "Klasik RSI fiyat farkını TL olarak ölçer; yüzde RSI aynı hesabı logaritmik fiyatla (yüzde değişimle) yapar. "
         f"Referans dönemi {pd.Timestamp(bas):%d.%m.%Y} – {pd.Timestamp(bit):%d.%m.%Y}, evren {evren} hisse (her tarihte en likit 100).", "",
         f"## Karar (ön kayıtlı kural): {'yüzde ölçeğine geçilir' if gecti else 'klasik ölçek kalır'}", ""]
    p += [f"- {n}" for n in notlar] or ["- Ölçütlerin hepsi sağlandı."]
    p += ["", "## 1. Teşhis: aşırı satım / aşırı alım görünüyor mu?", "",
          f"Çöküş: fiyat 52 haftalık zirvesinin %{COKUS*100:.0f}'ı ya da altında. Patlama: 26 haftada +%{PATLAMA*100:.0f}'den fazla.", "",
          yuzde(tes).to_markdown(index=False), "",
          "## 2. RSI kullanan kuralların sonucu", "",
          "Yöntem src/filtre_testi.py ile aynı (sinyalden sonraki hafta açılıştan alım, maliyetli, 13 hafta seyreltme). "
          "\"Taban\" satırı aynı hisselerden rastgele alımdır.", ""]
    for uad in ("6 ay", "12 ay"):
        t = tablo[(tablo["Ufuk"] == uad) & (tablo["Filtre"].str.contains("klasik|yüzde|Taban: likit", regex=True))]
        t = t[~t["Filtre"].str.endswith("+ momentum") | t["Filtre"].str.contains("klasik|yüzde")]
        p += [f"### {uad} sonra", "", _bicim(t.drop(columns="Ufuk")).to_markdown(index=False), ""]
    if not alt.empty:
        p += ["## 3. Gram altın: zirveden %10+ düşmüş ve haftalık RSI ≤ 35", "", yuzde(alt).to_markdown(index=False), "",
              "Altın sinyali az sayıda olduğu için yalnızca yön kontrolüdür.", ""]
    p += ["Bilgi amaçlıdır, yatırım tavsiyesi değildir."]
    return "\n".join(p)


def main() -> int:
    from src.filtre_testi import calistir
    from src.geri_test import veri_hazirla
    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    fiyatlar, endeks, karsilastirma, _, enflasyon = veri_hazirla(kural)
    k = pd.DataFrame({c: f["Close"] for c, f in fiyatlar.items()}).reindex(endeks.index)
    v = pd.DataFrame({c: f.get("Volume", pd.Series(dtype=float)) for c, f in fiyatlar.items()}).reindex(endeks.index)
    ek = {}
    for o in OLCEKLER:
        ek.update(sinyaller(k, v, o))
    tablo = calistir(fiyatlar, endeks, enflasyon, karsilastirma.get("Gram altın"), kural, ek)
    bas, bit = kural.get("islem_baslangic"), kural.get("islem_bitis")
    tes = teshis(k, bas, bit)
    alt = altin_testi(karsilastirma.get("Gram altın"))
    gecti, notlar = karar(tablo, tes)
    metin = rapor(tablo, tes, alt, gecti, notlar, bas or endeks.index[0], bit or endeks.index[-1], len(fiyatlar))
    yol = KOK / "raporlar" / f"rsi_testi_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    print(f"[bilgi] karar: {'yuzde' if gecti else 'fark'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
