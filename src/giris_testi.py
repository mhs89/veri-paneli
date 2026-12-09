"""Giriş zamanı testi: piyasa düşüşteyken hemen mi girmeli, teyit mi beklemeli, kademeli mi?

Kullanıcı sorusu (09.12.2026): "Kriterlere uyan hisse var ama piyasa düşüşte. Şimdi girmek mi, teyit beklemek mi,
yoksa yüzde 10 yükseldikten sonra girmek geç mi olur?"

Üç giriş yolu aynı momentum kurallarıyla (src/geri_test.py, config/kurallar.yaml → geri_test) karşılaştırılır:
  - Hemen al:  BIST 100 kapısına bakmadan alım (hisse yine kendi 40 haftalık ortalamasının üstünde olmalı)
  - Teyit bekle: mevcut kural; BIST 100 40 haftalık ortalamasının altındaysa yeni alım yok, para katılım fonunda
  - Kademeli:  kapı kapalıyken her pozisyonun yarısı, kapı açılınca kalan yarısı
Ölçümler (2020-2025, kurallar bu dönemle seçildi; 2026 ayrı):
  1. Tüm dönem: yıllık getiri, en büyük düşüş; alımların 6 ve 12 ayda enflasyonu yenme oranı
  2. Sıfırdan başlangıç: her 4 haftada bir 100.000 TL ile başlanır; 6 ve 12 ay sonraki portföy değeri aynı
     dönemin TÜFE'si ve katılım fonuyla kıyaslanır. Başlangıçta kapı kapalı (bugünkü durum) ve açık ayrı.
  3. Kapı açıldığında BIST 100 dipten ne kadar yükselmişti ("teyit beklersem ne kadar kaçırırım?").

    python -m src.giris_testi   -> raporlar/giris_testi_<tarih>.md
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import geri_test as gt

KOK = Path(__file__).resolve().parent.parent
YOLLAR = {"Hemen al": {"piyasa_kapisi": "hemen"},
          "Teyit bekle (mevcut kural)": {"piyasa_kapisi": "teyit"},
          "Kademeli (yarısı şimdi, yarısı teyitte)": {"piyasa_kapisi": "kademeli", "kademe_orani": 0.5}}
UFUKLAR = [(26, "6 ay"), (52, "12 ay")]


def kapi_serisi(endeks: pd.Series, hafta: int = 40) -> pd.Series:
    """Her hafta BIST 100 kapısı açık mı (40 haftalık ortalamanın üstünde)."""
    ort = endeks.rolling(hafta, min_periods=hafta).mean()
    return (endeks > ort) & ort.notna()


def kapi_acilislari(endeks: pd.Series, hafta: int = 40) -> pd.DataFrame:
    """Kapının her açılışında: kapalı kaldığı süre, endeksin o dönemdeki dibi ve dipten yükseliş.

    "Teyit bekleyen yatırımcı dipten ne kadar geç kaldı?" sorusunun cevabı (nominal, haftalık kapanış).
    """
    acik = kapi_serisi(endeks, hafta)
    gecerli = endeks.rolling(hafta, min_periods=hafta).mean().notna()
    satirlar, kapanis_t = [], None
    for i in range(1, len(acik)):
        if not gecerli.iloc[i]:
            continue
        if acik.iloc[i - 1] and not acik.iloc[i]:
            kapanis_t = acik.index[i]
        elif not acik.iloc[i - 1] and acik.iloc[i] and kapanis_t is not None:
            donem = endeks.loc[kapanis_t:acik.index[i]]
            dip = float(donem.min())
            satirlar.append({"Kapı kapandı": kapanis_t, "Kapı açıldı": acik.index[i],
                             "Kapalı (hafta)": len(donem) - 1,
                             "Kapanıştan açılışa endeks": float(endeks.iloc[i] / donem.iloc[0] - 1),
                             "Dipten açılışa endeks": float(endeks.iloc[i] / dip - 1)})
            kapanis_t = None
    return pd.DataFrame(satirlar)


def pencere_testi(fiyatlar, endeks, kural, nakit, enflasyon, fon: pd.Series | None,
                  bas: str, bit: str, adim: int = 4) -> pd.DataFrame:
    """Her `adim` haftada bir sıfırdan başlayan portföylerin 6 / 12 ay sonraki sonucu."""
    acik = kapi_serisi(endeks, kural.get("ortalama_hafta", 40))
    tarihler = endeks.index
    donem = kural.get("donem_hafta", 4)
    son = pd.Timestamp(bit)
    baslar = [t for j, t in enumerate(tarihler) if pd.Timestamp(bas) <= t and j % donem == 0
              and j + 52 < len(tarihler) and tarihler[j + 52] <= son + pd.Timedelta(days=7)][::max(1, adim // donem)]
    enf = enflasyon.reindex(tarihler).ffill() if enflasyon is not None else None
    fon_h = fon.reindex(tarihler).ffill() if fon is not None else None
    satirlar = []
    for ad, ek in YOLLAR.items():
        for t0 in baslar:
            j = tarihler.get_loc(t0)
            k2 = {**kural, **ek, "islem_baslangic": t0.strftime("%Y-%m-%d"),
                  "islem_bitis": tarihler[j + 52].strftime("%Y-%m-%d")}
            s = gt.simule_et(fiyatlar, endeks, k2, nakit_getiri=nakit, enflasyon=enflasyon)
            oz = s.ozsermaye
            for h, u in UFUKLAR:
                t1 = tarihler[j + h]
                if t1 not in oz.index:
                    continue
                g = float(oz.at[t1] / oz.at[t0] - 1)
                e = float(enf.at[t1] / enf.at[t0] - 1) if enf is not None and pd.notna(enf.at[t0]) else np.nan
                f = (float(fon_h.at[t1] / fon_h.at[t0] - 1)
                     if fon_h is not None and pd.notna(fon_h.at[t0]) and pd.notna(fon_h.at[t1]) else np.nan)
                satirlar.append({"Yol": ad, "Başlangıç": t0, "Ufuk": u, "Kapı başta": "açık" if acik.at[t0] else "kapalı",
                                 "Getiri": g, "TÜFE": e, "Katılım fonu": f})
    return pd.DataFrame(satirlar)


def pencere_ozeti(p: pd.DataFrame, ezme: float = 0.10) -> pd.DataFrame:
    if p.empty:
        return p
    satirlar = []
    for (yol, ufuk, kapi), g in p.groupby(["Yol", "Ufuk", "Kapı başta"], sort=False):
        reel = (1 + g["Getiri"]) / (1 + g["TÜFE"]) - 1
        fon_var = g["Katılım fonu"].notna()
        satirlar.append({
            "Başta kapı": kapi, "Ufuk": ufuk, "Yol": yol, "Pencere": len(g),
            "Medyan getiri": float(g["Getiri"].median()),
            "Medyan TÜFE": float(g["TÜFE"].median()),
            "Enflasyonu yenen": float((reel > 0).mean()),
            f"Açık farkla yenen (reel > %{ezme*100:.0f})": float((reel > ezme).mean()),
            "Katılım fonunu yenen": float((g.loc[fon_var, "Getiri"] > g.loc[fon_var, "Katılım fonu"]).mean())
            if fon_var.any() else np.nan,
            "En kötü": float(g["Getiri"].min()),
        })
    return pd.DataFrame(satirlar).sort_values(["Başta kapı", "Ufuk", "Yol"], ascending=[False, True, True])


def _y(v) -> str:
    return "–" if v is None or (isinstance(v, float) and np.isnan(v)) else f"%{v*100:.0f}"


def _tablo(t: pd.DataFrame) -> str:
    t = t.copy()
    for c in t.columns:
        if t[c].dtype.kind == "f" and c not in ("Kapalı (hafta)",):
            t[c] = t[c].map(_y)
        elif t[c].dtype.kind == "M":
            t[c] = t[c].dt.strftime("%d.%m.%Y")
    return t.to_markdown(index=False)


def main() -> int:
    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    fiyatlar, endeks, karsilastirma, nakit, enflasyon = gt.veri_hazirla(kural)
    fon = next((v for k, v in karsilastirma.items() if k.startswith("Katılım fonu")), None)
    bas, bit = kural.get("islem_baslangic", "2020-01-01"), kural.get("islem_bitis", "2025-12-31")

    tum = []
    for ad, ek in YOLLAR.items():
        k2 = {**kural, **ek}
        s = gt.simule_et(fiyatlar, endeks, k2, nakit_getiri=nakit, enflasyon=enflasyon)
        satir = gt.ozet(s, {}, strateji=ad).iloc[0].to_dict()
        if enflasyon is not None:
            for _, r in gt.ufuk_analizi(s, enflasyon, kural.get("ezme_esigi", 0.10)).iterrows():
                satir[f"Alımların enflasyonu yenme oranı ({r['Ufuk']})"] = r["Enflasyonu yenen"]
        tum.append(satir)
    tum = pd.DataFrame(tum).drop(columns=["Kazanan oranı", "Ort. tutma (hafta)", "Toplam getiri"], errors="ignore")
    for ad in ("BIST 100", "Enflasyon (TÜFE)"):
        if ad in karsilastirma:
            seri = karsilastirma[ad].loc[bas:bit].dropna()
            if len(seri) > 2:
                tum = pd.concat([tum, pd.DataFrame([{"Strateji": ad, "Yıllık getiri": gt.yillik_getiri(seri),
                                                     "En büyük düşüş": gt.en_buyuk_dusus(seri)}])], ignore_index=True)
    if fon is not None:
        seri = fon.loc[bas:bit].dropna()
        if len(seri) > 2:
            tum = pd.concat([tum, pd.DataFrame([{"Strateji": "Katılım fonu", "Yıllık getiri": gt.yillik_getiri(seri),
                                                 "En büyük düşüş": gt.en_buyuk_dusus(seri)}])], ignore_index=True)
    tum["İşlem sayısı"] = tum["İşlem sayısı"].map(lambda v: "–" if pd.isna(v) else f"{v:.0f}")

    pencere = pencere_testi(fiyatlar, endeks, kural, nakit, enflasyon, fon, bas, bit)
    pozet = pencere_ozeti(pencere, kural.get("ezme_esigi", 0.10))
    acilis = kapi_acilislari(endeks, kural.get("ortalama_hafta", 40))

    bugun = date.today().isoformat()
    satirlar = [f"# Giriş zamanı testi – {bugun}", "",
                "Soru: kriterlere uyan hisse var ama BIST 100 40 haftalık ortalamasının altında (piyasa kapısı kapalı). "
                "Hemen mi girmeli, teyit mi beklemeli, kademeli mi? Aynı momentum kurallarıyla (geri_test) "
                f"{bas} – {bit} arası, {len(fiyatlar)} hisse. Stop yok; nakit katılım fonunda bekler. "
                "Yatırım tavsiyesi değildir.", "",
                "## 1. Tüm dönem", "", _tablo(tum), "",
                "## 2. Sıfırdan başlayan portföyler (her 4 haftada bir başlangıç)", "",
                "\"Başta kapı kapalı\" satırları bugünkü duruma benzer: başlangıç haftasında BIST 100 ortalamasının "
                "altındaydı. Getiri: 6 / 12 ay sonra portföyün toplam değeri (nakit dahil).", "",
                _tablo(pozet) if not pozet.empty else "Pencere hesaplanamadı.", "",
                "## 3. Teyit beklersem ne kadar kaçırırım?", "",
                "Kapı (BIST 100 40 haftalık ortalama) her açıldığında endeks, kapalı dönemin dibinden ne kadar "
                "yükselmişti (son 10 yıl, nominal).", "",
                _tablo(acilis) if not acilis.empty else "Bu dönemde kapı açılışı yok.", ""]
    if not acilis.empty:
        satirlar += [f"Ortanca: kapı açıldığında endeks dipten {_y(acilis['Dipten açılışa endeks'].median())} "
                     f"yukarıdaydı; kapalı kalma süresi ortancası {acilis['Kapalı (hafta)'].median():.0f} hafta.", ""]
    yol = KOK / "raporlar" / f"giris_testi_{bugun}.md"
    yol.write_text("\n".join(satirlar), encoding="utf-8")
    print(f"Rapor: {yol}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
