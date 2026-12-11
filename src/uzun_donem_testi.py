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


# ----------------------------------------------------------------- pencereler (kullanıcı: son 10 yıl ana pencere)
PENCERELER = [("1990-2025 (arka plan)", None), ("2016-2025 (ana)", "2016-01-01"), ("2022-2025 (örneklem dışı)", "2022-01-01")]
OOS_BAS = "2022-01-01"
AGIRLIK_BAS, AGIRLIK_BIT = "2016-01-01", "2021-12-31"


def _seri(veri: dict, ad: str, dosya: str) -> pd.Series:
    df = veri.get(dosya)
    if df is None or not len(df):
        return pd.Series(dtype=float)
    s = df[df["name"] == ad].set_index("date")["ret"].sort_index()
    return s[s.index <= pd.Timestamp(BIT)]


def _pencere(s: pd.Series, bas: str | None, bit: str = BIT) -> pd.Series:
    s = s.dropna()
    if bas:
        s = s[s.index >= pd.Timestamp(bas)]
    return s[s.index <= pd.Timestamp(bit)]


def pencere_tablosu(veri: dict) -> pd.DataFrame:
    satirlar = []
    for grup, olcut, ad, dosya in ESLEME:
        s = _seri(veri, ad, dosya)
        r = {"grup": grup, "olcut": olcut}
        for etiket, bas in PENCERELER:
            w = _pencere(s, bas)
            r[f"{etiket} ort"] = w.mean() if len(w) >= 24 else np.nan
            r[f"{etiket} t"] = newey_west_t(w.to_numpy()) if len(w) >= 24 else np.nan
        satirlar.append(r)
    return pd.DataFrame(satirlar)


# ----------------------------------------------------------------- yeni skor (ön kayıt: yeni_skor_agirlik)
YENI_GRUPLAR = {
    "Temettü": [("div12m_me", "factors")],
    "Ucuzluk": [("ni_me", "factors"), ("be_me", "factors"), ("ebitda_mev", "factors")],
    "Kâr yönü": [("niq_su", "factors"), ("niq_be_chg1", "factors")],
    "Momentum": [("ret_6_1", "factors")],
    "Kalite": [("ni_be", "factors"), ("ebit_sale", "factors"), ("ocf_at", "factors")],
    "Düşük borç": [("low_leverage", "themes")],
    "Düşük oynaklık": [("rvol_21d", "factors")],
}
# Bugünkü canlı ağırlıklar aynı vekillerle (değerleme 0,20 temettü ve ucuzluk arasında yarı yarıya)
BUGUNKU = {"Temettü": 0.10, "Ucuzluk": 0.10, "Kalite": 0.20, "Düşük borç": 0.15, "Momentum": 0.15,
           "Düşük oynaklık": 0.10}
TAVAN, MOM_TABAN, MOM_TAVAN = 0.40, 0.10, 0.25


def grup_serileri(veri: dict) -> pd.DataFrame:
    """Her grup: vekillerinin aylık eşit ortalaması (o ay verisi olanlar)."""
    return pd.DataFrame({g: pd.concat([_seri(veri, a, d) for a, d in v], axis=1).mean(axis=1)
                         for g, v in YENI_GRUPLAR.items()})


def _tavanla(w: dict, tavan: float, sabit: set[str] = frozenset()) -> dict:
    w = dict(w)
    for _ in range(20):
        fazla = sum(max(0.0, v - tavan) for k, v in w.items() if k not in sabit)
        if fazla <= 1e-12:
            break
        for k in w:
            if k not in sabit and w[k] > tavan:
                w[k] = tavan
        alici = {k: v for k, v in w.items() if k not in sabit and 0 < v < tavan}
        top = sum(alici.values())
        if not top:
            break
        for k, v in alici.items():
            w[k] = v + fazla * v / top
    return w


def agirliklari_bul(g: pd.DataFrame, bas: str = AGIRLIK_BAS, bit: str = AGIRLIK_BIT) -> tuple[dict, dict]:
    """Ön kayıtlı kural. Döndürür: (ağırlıklar, grup t değerleri)."""
    tdeg = {k: newey_west_t(_pencere(g[k], bas, bit).to_numpy()) for k in g}
    ham = {k: (t if pd.notna(t) and t >= 1.0 else 0.0) for k, t in tdeg.items() if k != "Momentum"}
    mom = _pencere(g["Momentum"], bas, bit) if "Momentum" in g else pd.Series(dtype=float)
    mom_w = 0.0
    if len(mom) and mom.mean() > 0:
        t_m = tdeg.get("Momentum")
        mom_w = 0.0 if pd.isna(t_m) else max(0.0, t_m)
    top = sum(ham.values()) + mom_w
    if top <= 0:
        return {k: 0.0 for k in g}, tdeg
    w = {k: v / top for k, v in ham.items()}
    if len(mom) and mom.mean() > 0:
        m = min(max(mom_w / top, MOM_TABAN), MOM_TAVAN)
        kalan = sum(w.values())
        w = {k: v * (1 - m) / kalan for k, v in w.items()} if kalan else w
        w["Momentum"] = m
    else:
        w["Momentum"] = 0.0
    w = _tavanla(w, TAVAN, sabit={"Momentum"})
    # Tavanın fazlasını alacak grup kalmadıysa (ör. yalnız iki grup) ağırlıklar yine 1'e tamamlanır; bileşik
    # zaten ağırlık toplamına böldüğü için sonuç değişmez, yalnız tablo okunur olur.
    diger = sum(v for k, v in w.items() if k != "Momentum")
    if diger > 0:
        hedef = 1 - w.get("Momentum", 0.0)
        w = {k: (v * hedef / diger if k != "Momentum" else v) for k, v in w.items()}
    return {k: w.get(k, 0.0) for k in g}, tdeg


def bilesik(g: pd.DataFrame, w: dict) -> pd.Series:
    """Ağırlıklı toplam; o ay verisi olmayan grubun ağırlığı diğerlerine orantılı dağılır."""
    a = pd.Series({k: v for k, v in w.items() if v > 0 and k in g})
    if a.empty:
        return pd.Series(dtype=float)
    x = g[a.index]
    agir = x.notna().mul(a, axis=1)
    return (x.fillna(0).mul(a, axis=1).sum(axis=1) / agir.sum(axis=1)).where(agir.sum(axis=1) > 0).dropna()


def yeni_skor_karari(yeni: pd.Series, bugun: pd.Series) -> tuple[bool, list[str], dict]:
    oos_y, oos_b = _pencere(yeni, OOS_BAS), _pencere(bugun, OOS_BAS)
    ana = _pencere(yeni, "2016-01-01")
    yil = (1 + oos_y).groupby(oos_y.index.year).prod() - 1
    d = {"oos_ort": oos_y.mean(), "oos_bugun": oos_b.mean(), "oos_poz_yil": int((yil > 0).sum()),
         "oos_yil": len(yil), "ana_t": newey_west_t(ana.to_numpy()), "ana_ort": ana.mean()}
    neden = []
    if not d["oos_ort"] > 0:
        neden.append("2022-2025 ortalaması pozitif değil")
    if not d["oos_ort"] > d["oos_bugun"]:
        neden.append("2022-2025'te bugünkü ağırlıkları geçemedi")
    if d["oos_poz_yil"] < 3:
        neden.append(f"2022-2025'te yalnız {d['oos_poz_yil']} yıl pozitif (en az 3)")
    if not (pd.notna(d["ana_t"]) and d["ana_t"] >= 2):
        neden.append("2016-2025 t değeri 2'nin altında")
    return not neden, neden, d


def momentum_riski(m: pd.Series, bas: str = "2016-01-01") -> dict:
    s = _pencere(m, bas)
    if len(s) < 24:
        return {}
    kum = (1 + s).cumprod()
    return {"en_kotu_3ay": float(((1 + s).rolling(3).apply(np.prod, raw=True) - 1).min()),
            "en_kotu_12ay": float(((1 + s).rolling(12).apply(np.prod, raw=True) - 1).min()),
            "en_buyuk_dusus": float((kum / kum.cummax() - 1).min()),
            "en_kotu_ay": s.idxmin().strftime("%Y-%m")}


def yeni_skor_md(veri: dict) -> str:
    g = grup_serileri(veri)
    if g.dropna(how="all").empty:
        return "## Yeni skor ağırlıkları\n\nVeri yok.\n"
    w, tdeg = agirliklari_bul(g)
    yeni, bugun = bilesik(g, w), bilesik(g, BUGUNKU)
    gecti, neden, d = yeni_skor_karari(yeni, bugun)
    p = ["## Yeni skor ağırlıkları (ön kayıt: yeni_skor_agirlik)", "",
         "Ağırlıklar yalnız 2016-2021 verisiyle, önceden yazılmış kuralla bulundu; 2022-2025 hiç kullanılmadı ve "
         "örneklem dışı kontrol olarak ayrıldı.", "",
         "| Grup | 2016-2021 t | Yeni ağırlık | Bugünkü ağırlık |", "|---|---|---|---|"]
    for k in g:
        p.append(f"| {k} | {'–' if pd.isna(tdeg[k]) else f'{tdeg[k]:.2f}'} | %{w[k]*100:.0f} | "
                 f"%{BUGUNKU.get(k, 0)*100:.0f} |")
    p += ["", "| Bileşik | 2016-2025 aylık ort. | 2016-2025 t | 2022-2025 aylık ort. | 1990-2025 aylık ort. (arka plan) |",
          "|---|---|---|---|---|"]
    for ad, s in (("Yeni ağırlıklar", yeni), ("Bugünkü ağırlıklar", bugun)):
        a = _pencere(s, "2016-01-01")
        p.append(f"| {ad} | {_y(a.mean())} | {newey_west_t(a.to_numpy()):.2f} | {_y(_pencere(s, OOS_BAS).mean())} | "
                 f"{_y(s.mean())} |")
    p += ["", f"2022-2025'te pozitif yıl: {d['oos_poz_yil']}/{d['oos_yil']}.", "",
          f"**Karar: {'GEÇTİ' if gecti else 'GEÇMEDİ'}.** " +
          ("Ağırlıklar hisse düzeyinde sınanmaya aday; canlıya ancak o test ve kullanıcı onayıyla girer." if gecti
           else "Gerekçe: " + "; ".join(neden) + ".")]
    mr = momentum_riski(g["Momentum"])
    if mr:
        katki = (w["Momentum"] * _pencere(g["Momentum"], "2016-01-01").mean()) / _pencere(yeni, "2016-01-01").mean() \
            if _pencere(yeni, "2016-01-01").mean() else np.nan
        p += ["", "### Momentumun payı ve riski (2016-2025)", "",
              f"- Yeni bileşiğin getirisine katkısı: {'–' if pd.isna(katki) else f'%{katki*100:.0f}'} (ağırlık %{w['Momentum']*100:.0f}).",
              f"- En kötü 3 ay: {_y(mr['en_kotu_3ay'], 1)}; en kötü 12 ay: {_y(mr['en_kotu_12ay'], 1)}; "
              f"en büyük tepe-dip düşüş: {_y(mr['en_buyuk_dusus'], 1)}; en kötü ay {mr['en_kotu_ay']}.",
              "- Bunlar uzun-kısa portföyün kayıpları: piyasa sert dönünce (düşenler hızla yükselince) momentum böyle kaybettirir."]
    return "\n".join(p) + "\n"


def pencere_md(t: pd.DataFrame) -> str:
    bas = ["Grup", "Ölçüt"] + [e for e, _ in PENCERELER]
    p = ["## Her ölçüt üç pencerede (aylık ortalama, parantezde t)", "",
         "Kullanıcı kararı: son 10 yıl (2016-2025) ana pencere; 35 yıl arka plan; 2022-2025 örneklem dışı kontrol.", "",
         "| " + " | ".join(bas) + " |", "|" + "---|" * len(bas)]
    for _, r in t.iterrows():
        h = [r["grup"], r["olcut"]]
        for e, _ in PENCERELER:
            o, tt = r[f"{e} ort"], r[f"{e} t"]
            h.append("–" if pd.isna(o) else f"{_y(o)} ({tt:.1f})")
        p.append("| " + " | ".join(h) + " |")
    return "\n".join(p) + "\n"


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
    metin = rapor(t) + "\n" + pencere_md(pencere_tablosu(veri)) + "\n" + yeni_skor_md(veri)
    yol = KOK / "raporlar" / f"uzun_donem_testi_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
