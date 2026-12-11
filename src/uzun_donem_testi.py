"""Uzun dönem kontrolü: uygulamanın hisse seçme ölçütleri Borsa İstanbul'da 1990-2025 boyunca işe yaradı mı?

Kaynak: Jensen, Kelly ve Pedersen (2023), "Is There a Replication Crisis in Finance?", Journal of Finance.
Küresel faktör verisi, Türkiye, aylık, değer ağırlıklı (üst sınırlı) uzun-kısa portföyler.
https://jkpfactors.com — lisans CC BY-NC 4.0 (ticari olmayan kullanım, kaynak gösterilerek).

Ön kayıt: config/on_kayit.yaml, test: uzun_donem_testi (11.12.2026). Eşleme ve eşikler sonuçlardan önce yazıldı.
Bu test canlı skoru değiştirmez; yalnız hangi ölçütün Türkiye'de uzun dönem kanıtı olduğunu gösterir.
"""
from __future__ import annotations

import io
import sys
import zipfile
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
KLASOR = KOK / "data" / "jkp"
TABAN = "https://jkpfactors-data.s3.amazonaws.com/public"
ULKE = "tur"
AGIRLIK = "vw_cap"
BIT = "2025-12-31"
ALT_BOLUM = "2010-01-01"      # 1. alt dönem bu tarihten önce, 2. alt dönem sonra
SON_10 = "2016-01-01"
NW_GECIKME = 6
T_DESTEK = 2.0
T_ZAYIF = 1.0
T_COKLU = 2.78

KAYNAK_NOTU = ("Kaynak: Jensen, Kelly ve Pedersen (2023), küresel faktör verisi (jkpfactors.com), "
               "CC BY-NC 4.0. Ticari olmayan kullanım içindir.")

# Ön kayıtlı eşleme: (skor grubu, uygulamadaki ölçüt, JKP adı, dosya: "factors" ya da "themes")
ESLEME = [
    ("Değerleme", "F/K (kâr verimi)", "ni_me", "factors"),
    ("Değerleme", "PD/DD", "be_me", "factors"),
    ("Değerleme", "FD/FAVÖK", "ebitda_mev", "factors"),
    ("Değerleme", "Temettü verimi (Katman 2 değer)", "div12m_me", "factors"),
    ("Değerleme", "Değer teması", "value", "themes"),
    ("Kalite", "ROE", "ni_be", "factors"),
    ("Kalite", "Faaliyet marjı", "ebit_sale", "factors"),
    ("Kalite", "Nakit akışı / varlık", "ocf_at", "factors"),
    ("Kalite", "Kalite teması", "quality", "themes"),
    ("Bilanço", "Düşük borç teması", "low_leverage", "themes"),
    ("Trend", "6 aylık momentum (Katman 2)", "ret_6_1", "factors"),
    ("Trend", "Momentum teması", "momentum", "themes"),
    ("Risk", "Düşük oynaklık", "rvol_21d", "factors"),
    ("Risk", "Düşük risk teması", "low_risk", "themes"),
    ("Kâr yönü", "Kâr sürprizi", "niq_su", "factors"),
    ("Kâr yönü", "Çeyreklik ROE değişimi", "niq_be_chg1", "factors"),
    ("Kâr yönü", "Kâr büyümesi teması", "profit_growth", "themes"),
]
DOSYALAR = {"factors": "all_factors", "themes": "all_themes"}


def adres(secici: str, ulke: str = ULKE, agirlik: str = AGIRLIK) -> str:
    b = lambda x: f"%5B{x}%5D"   # noqa: E731  (JKP dosya adı köşeli parantezli)
    return f"{TABAN}/{b(ulke)}_{b(secici)}_{b('monthly')}_{b(agirlik)}.zip"


def indir(secici: str, klasor: Path = KLASOR, getir=None) -> pd.DataFrame:
    """JKP dosyasını indirir (yoksa) ve okur. Arşivde varsa ağa çıkmaz."""
    klasor.mkdir(parents=True, exist_ok=True)
    yol = klasor / f"{ULKE}_{secici}_monthly_{AGIRLIK}.csv.gz"
    if not yol.exists():
        if getir is None:
            def getir(u):
                with urlopen(Request(u, headers={"User-Agent": "veri-paneli"}), timeout=120) as r:
                    return r.read()
        z = zipfile.ZipFile(io.BytesIO(getir(adres(secici))))
        ad = next(n for n in z.namelist() if n.endswith(".csv"))
        df = pd.read_csv(z.open(ad), na_values="na")
        df.to_csv(yol, index=False, compression="gzip")
    return pd.read_csv(yol, parse_dates=["date"])


def newey_west_t(x: np.ndarray, gecikme: int = NW_GECIKME) -> float:
    """Ortalamanın Newey-West (Bartlett) standart hatasıyla t değeri."""
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 24:
        return float("nan")
    e = x - x.mean()
    s = e @ e / n
    for k in range(1, min(gecikme, n - 1) + 1):
        s += 2 * (1 - k / (gecikme + 1)) * (e[k:] @ e[:-k]) / n
    return float(x.mean() / np.sqrt(s / n)) if s > 0 else float("nan")


def istatistik(seri: pd.Series) -> dict:
    s = seri.dropna()
    s = s[s.index <= pd.Timestamp(BIT)]
    once, sonra = s[s.index < pd.Timestamp(ALT_BOLUM)], s[s.index >= pd.Timestamp(ALT_BOLUM)]
    son = s[s.index >= pd.Timestamp(SON_10)]
    return {"bas": s.index.min(), "ay": len(s), "ort": s.mean(), "t": newey_west_t(s.to_numpy()),
            "ort_once": once.mean() if len(once) >= 24 else np.nan,
            "ort_sonra": sonra.mean() if len(sonra) >= 24 else np.nan,
            "ort_son10": son.mean() if len(son) >= 24 else np.nan,
            "pozitif_yil": _pozitif_yil(s)}


def _pozitif_yil(s: pd.Series) -> float:
    y = (1 + s).groupby(s.index.year).prod() - 1
    return float((y > 0).mean()) if len(y) else np.nan


def karar(d: dict) -> str:
    """Ön kayıtlı karar: DESTEKLENİYOR / ZAYIF DESTEK / DESTEKLENMİYOR."""
    ort, t = d.get("ort"), d.get("t")
    if ort is None or pd.isna(ort) or pd.isna(t) or ort <= 0 or t < T_ZAYIF:
        return "DESTEKLENMİYOR"
    alt = [d.get("ort_once"), d.get("ort_sonra"), d.get("ort_son10")]
    if t >= T_DESTEK and all(v is not None and not pd.isna(v) and v > 0 for v in alt):
        return "DESTEKLENİYOR"
    return "ZAYIF DESTEK"


def grup_karari(kararlar: list[str]) -> str:
    if "DESTEKLENİYOR" in kararlar:
        return "Türkiye'de kanıtı var"
    if "ZAYIF DESTEK" in kararlar:
        return "zayıf kanıt"
    return "kanıt yok: ağırlığı azaltılmalı (adil testle sınanıp onayla)"


def degerlendir(veri: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """veri: {"factors": df, "themes": df} (JKP sütunları: name, date, ret)."""
    satirlar = []
    for grup, olcut, ad, dosya in ESLEME:
        df = veri.get(dosya)
        s = (df[df["name"] == ad].set_index("date")["ret"].sort_index() if df is not None and len(df)
             else pd.Series(dtype=float))
        d = istatistik(s) if len(s) else {"ay": 0}
        satirlar.append({"grup": grup, "olcut": olcut, "jkp": ad, **d, "karar": karar(d)})
    return pd.DataFrame(satirlar)


def _y(v, ondalik=2) -> str:
    return "–" if v is None or pd.isna(v) else f"%{v*100:+.{ondalik}f}"


def rapor(t: pd.DataFrame) -> str:
    p = [f"# Uzun dönem kontrolü: ölçütler Borsa İstanbul'da 1990-2025 işe yaradı mı? ({date.today():%d.%m.%Y})", "",
         "Her ölçüt için: o ölçüte göre en iyi hisseleri alıp en kötüleri açığa satan portföyün aylık getiri farkı "
         "(değer ağırlıklı, üst sınırlı). Pozitif ve istikrarlıysa ölçüt Türkiye'de uzun dönemde işe yaramış demektir. "
         "Ölçüt ve eşikler sonuçlardan önce yazıldı (config/on_kayit.yaml, uzun_donem_testi). "
         "Bilgi amaçlıdır, yatırım tavsiyesi değildir.", "",
         "| Grup | Ölçüt | Başlangıç | Ay | Aylık ort. | t (NW) | 2010 öncesi | 2010 sonrası | 2016-2025 | Pozitif yıl | Karar |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in t.iterrows():
        bas = r["bas"].strftime("%Y-%m") if "bas" in r and pd.notna(r.get("bas")) else "–"
        tt = "–" if pd.isna(r.get("t", np.nan)) else f"{r['t']:.2f}" + (" *" if r["t"] >= T_COKLU else "")
        poz = "–" if pd.isna(r.get("pozitif_yil", np.nan)) else f"%{r['pozitif_yil']*100:.0f}"
        p.append(f"| {r['grup']} | {r['olcut']} | {bas} | {r.get('ay', 0)} | {_y(r.get('ort'))} | {tt} | "
                 f"{_y(r.get('ort_once'))} | {_y(r.get('ort_sonra'))} | {_y(r.get('ort_son10'))} | {poz} | "
                 f"**{r['karar']}** |")
    p += ["", "\\* t >= 2,78: çoklu test eşiğini de geçiyor (yalnız bilgi).", "", "## Skor gruplarına göre", ""]
    for grup, k in t.groupby("grup", sort=False):
        p.append(f"- **{grup}:** {grup_karari(list(k['karar']))}.")
    p += ["", "## Sınırlar", "",
          "- Bu portföyler bizim kurallarımızın aynısı değil: tüm Türk hisselerini sıralayan akademik uzun-kısa "
          "portföyler. Uzun-kısa farkın işareti kurdan etkilenmez, ama düzeyi bizim TL getirimize çevrilemez.",
          "- Açığa satış BIST'te bireysel yatırımcı için pratik değil; burada yalnız ölçütün ayırt edip etmediği soruluyor.",
          "- Düşen bıçak filtresinin kendisi (zayıf fiyat ve düşen kâr birlikte) bu veriyle doğrudan sınanamaz; "
          "bileşenleri (momentum, kâr yönü) ayrı ayrı sınandı.",
          "- Sabancı Üniversitesi CEF raporunun (Atılgan, 2026) aynı veriyle bulduğu özet sonuçlar ön kayıttan önce "
          "okundu; eşleme uygulamadaki kurallardan yapıldı, sonuca göre seçilmedi.",
          f"- {KAYNAK_NOTU}"]
    return "\n".join(p) + "\n"


def main() -> int:
    veri = {}
    for dosya, secici in DOSYALAR.items():
        try:
            veri[dosya] = indir(secici)
        except Exception as e:  # ağ yoksa rapor eksik veriyle yazılır
            print(f"[uyari] JKP {secici}: {e}", file=sys.stderr)
    t = degerlendir(veri)
    metin = rapor(t)
    yol = KOK / "raporlar" / f"uzun_donem_testi_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
