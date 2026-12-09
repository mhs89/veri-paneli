"""Sinyal düzeyinde geniş örneklemli test: momentum kuralının seçtiği hisseler 6 ve 12 ayda enflasyonu yendi mi?

Portföy testi (geri_test.py) 5 pozisyonla 4 haftada bir alım yaptığı için 2020-2025'te yalnızca ~36 alım
gözlemi verir; bu kadar küçük örneklemle "kural işe yarıyor" demek mümkün değil. Burada:

  1. Her hafta kuralın o gün seçeceği ilk N hisse ayrı bir gözlemdir (portföyün dolu olup olmamasına
     bakılmaz). Alım bir sonraki haftanın açılışında (+kayma), çıkış 26 / 52 hafta sonraki kapanışta.
  2. Aynı hafta, aynı likit evrenin (o tarihteki hacme göre ilk 100) eşit ağırlıklı ortalaması da hesaplanır.
     Kuralın asıl katkısı "seçilenler - evren" farkıdır (rastgele seçime karşı üstünlük).
  3. Veri 2020'den geriye uzatılır: kural 2020-2025'e bakılarak seçildi, 2020 öncesi ve 2026 kuralın hiç
     görmediği dönemlerdir (örneklem dışı).
  4. Haftalık gözlemler üst üste biner (aynı hisse ardışık haftalarda seçilir); güven aralığı bu yüzden
     tarihleri 13 haftalık bloklar halinde yeniden örnekleyen bootstrap ile hesaplanır.

Bilinen sınırlar: evren bugün işlem gören hisselerdir (borsadan çıkanlar yok, sonucu iyimser gösterir);
temettü hariç; Borsa İstanbul'un geçmiş endeks üyelik listesi kullanılmadı.

    python -m src.sinyal_testi
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
UFUKLAR = {"6 ay": 26, "12 ay": 52}


# ---------------------------------------------------------------- seçim (saf, testli)

def haftalik_secimler(fiyatlar: dict[str, pd.DataFrame], endeks: pd.Series, kural: dict,
                      ilk_n: int | None = None) -> tuple[pd.DataFrame, dict[pd.Timestamp, list[str]]]:
    """Her hafta: (seçimler, likit evren). Seçim kuralı geri_test.simule_et'in alım adımıyla aynıdır.

    Dönüş: seçimler DataFrame [tarih, kod, sira]; evren {tarih: [kod...]} (kıyas için o haftanın likit evreni).
    Piyasa kapısı (BIST 100 40h ortalamasının altı) kapalıyken seçim yapılmaz; evren yine kaydedilir.
    """
    n = ilk_n or kural.get("pozisyon_sayisi", 5)
    gg_hafta, ort_hafta = kural.get("goreceli_guc_hafta", 26), kural.get("ortalama_hafta", 40)
    likidite_ilk = kural.get("likidite_ilk")
    tarihler = endeks.index
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(tarihler)
    ort = kapanis.rolling(ort_hafta, min_periods=ort_hafta).mean()
    endeks_ort = endeks.rolling(ort_hafta, min_periods=ort_hafta).mean()
    gg = kapanis.pct_change(gg_hafta, fill_method=None).sub(endeks.pct_change(gg_hafta), axis=0)
    hacim_ort = None
    if likidite_ilk:
        hacim = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(tarihler)
        hacim_ort = hacim.rolling(26, min_periods=13).mean()
    spek = None
    if kural.get("spek_filtre"):
        from src.teknik_filtreler import spekulatif
        s = kural["spek_filtre"]
        spek = spekulatif(kapanis, s.get("max_getiri_26h", 1.0), s.get("max_oynaklik", 0.70))

    satirlar, evren = [], {}
    for t in tarihler:
        if pd.isna(endeks_ort.at[t]):
            continue
        if hacim_ort is not None:
            likit = hacim_ort.loc[t].dropna().nlargest(likidite_ilk).index
        else:
            likit = kapanis.loc[t].dropna().index
        likit = [k for k in likit if pd.notna(kapanis.at[t, k])]
        if not likit:
            continue
        evren[t] = likit
        if not endeks.at[t] > endeks_ort.at[t]:
            continue  # piyasa kapısı kapalı: kural yeni alım yapmaz
        uygun = (kapanis.loc[t] > ort.loc[t]) & kapanis.columns.isin(likit)
        if spek is not None:
            uygun &= ~spek.loc[t].fillna(False).astype(bool)
        adaylar = gg.loc[t][uygun].dropna().sort_values(ascending=False).index[:n]
        satirlar += [{"tarih": t, "kod": k, "sira": i + 1} for i, k in enumerate(adaylar)]
    return pd.DataFrame(satirlar, columns=["tarih", "kod", "sira"]), evren


def ileri_getiri(acilis: pd.DataFrame, kapanis: pd.DataFrame, t: pd.Timestamp, kod: str, hafta: int,
                 kayma: float = 0.0) -> float | None:
    """t haftasında sinyal: bir sonraki haftanın açılışında al, `hafta` hafta sonraki kapanışta değerle."""
    idx = kapanis.index
    i = idx.get_loc(t)
    if i + hafta >= len(idx):
        return None
    t_al, t_cik = idx[i + 1], idx[i + hafta]
    al = acilis.at[t_al, kod] if pd.notna(acilis.at[t_al, kod]) else kapanis.at[t_al, kod]
    cik = kapanis.loc[:t_cik, kod].dropna()
    if pd.isna(al) or not len(cik) or al <= 0:
        return None
    return float(cik.iloc[-1] / (al * (1 + kayma)) - 1)


def gozlemler(fiyatlar: dict[str, pd.DataFrame], endeks: pd.Series, enflasyon: pd.Series | None,
              secim: pd.DataFrame, evren: dict, kural: dict) -> pd.DataFrame:
    """Her (hafta, ufuk) için: seçilenlerin ortalama getirisi, evren ortalaması, TÜFE, BIST 100; ayrıca
    hisse başına getiriler (enflasyonu yenen oranı için). Satır = hafta x ufuk."""
    kayma = kural.get("kayma", 0.0) or 0.0
    komisyon = 2 * (kural.get("komisyon", 0.0) or 0.0)
    tarihler = endeks.index
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(tarihler)
    acilis = pd.DataFrame({k: v["Open"] for k, v in fiyatlar.items()}).reindex(tarihler)
    enf = enflasyon.reindex(tarihler).ffill().bfill() if enflasyon is not None else None
    secim_hafta = {t: g["kod"].tolist() for t, g in secim.groupby("tarih")} if len(secim) else {}
    satirlar = []
    for ad, h in UFUKLAR.items():
        for t, likit in evren.items():
            i = tarihler.get_loc(t)
            if i + h >= len(tarihler):
                continue
            t2 = tarihler[i + h]
            enf_d = float(enf.at[t2] / enf.at[t] - 1) if enf is not None else np.nan
            ev = [ileri_getiri(acilis, kapanis, t, k, h, kayma) for k in likit]
            ev = [g - komisyon for g in ev if g is not None]
            sec = [ileri_getiri(acilis, kapanis, t, k, h, kayma) for k in secim_hafta.get(t, [])]
            sec = [g - komisyon for g in sec if g is not None]
            satirlar.append({
                "tarih": t, "ufuk": ad, "enf": enf_d, "bist": float(endeks.at[t2] / endeks.at[t] - 1),
                "evren": float(np.mean(ev)) if ev else np.nan,
                "evren_yenen": float(np.mean([(1 + g) / (1 + enf_d) - 1 > 0 for g in ev])) if ev and enf is not None else np.nan,
                "secim": float(np.mean(sec)) if sec else np.nan, "secim_n": len(sec),
                "secim_getiriler": sec,
            })
    return pd.DataFrame(satirlar)


# ---------------------------------------------------------------- özet ve güven aralığı (saf, testli)

def _reel(g, e):
    return (1 + g) / (1 + e) - 1


def blok_bootstrap(degerler: pd.Series, istatistik, blok: int = 13, tekrar: int = 1000,
                   tohum: int = 0) -> tuple[float, float]:
    """Zaman sıralı seride bloklarla yeniden örnekleme; %90 güven aralığı (5. ve 95. yüzdelik)."""
    d = degerler.dropna().to_numpy()
    if len(d) < 2 * blok:
        return (np.nan, np.nan)
    rng = np.random.default_rng(tohum)
    blok_sayisi = int(np.ceil(len(d) / blok))
    sonuc = []
    for _ in range(tekrar):
        baslar = rng.integers(0, len(d) - blok + 1, blok_sayisi)
        ornek = np.concatenate([d[b:b + blok] for b in baslar])[: len(d)]
        sonuc.append(istatistik(ornek))
    return float(np.percentile(sonuc, 5)), float(np.percentile(sonuc, 95))


def donem_ozeti(g: pd.DataFrame, ezme: float = 0.10) -> dict:
    """Bir dönem ve ufuk için özet satırı. g: gozlemler()'in o döneme ve ufka ait satırları."""
    s = g[g["secim_n"] > 0].copy()
    if s.empty:
        return {"Hafta": 0, "Seçim gözlemi": 0}
    s["secim_reel"] = _reel(s["secim"], s["enf"])
    s["evren_reel"] = _reel(s["evren"], s["enf"])
    s["fark"] = s["secim"] - s["evren"]
    hisse = [(gt, e) for gl, e in zip(s["secim_getiriler"], s["enf"]) for gt in gl]
    reel_h = pd.Series([_reel(gt, e) for gt, e in hisse])
    alt, ust = blok_bootstrap(s["fark"].reset_index(drop=True), np.mean)
    yenen_alt, yenen_ust = blok_bootstrap((s["secim_reel"] > 0).astype(float).reset_index(drop=True), np.mean)
    return {
        "Hafta": len(s), "Seçim gözlemi": len(reel_h),
        "Enflasyonu yenen (hisse)": float((reel_h > 0).mean()),
        "Açık farkla yenen (reel > %10)": float((reel_h > ezme).mean()),
        "Seçilenler reel (ort.)": float(s["secim_reel"].mean()),
        "Seçilenler reel (medyan)": float(s["secim_reel"].median()),
        "Evren reel (ort.)": float(s["evren_reel"].mean()),
        "Evrende enflasyonu yenen": float(g["evren_yenen"].mean()),
        "Seçilen - evren (ort.)": float(s["fark"].mean()),
        "Fark %90 aralığı": (alt, ust),
        "Haftaların enflasyonu yenme oranı %90 aralığı": (yenen_alt, yenen_ust),
    }


def donemlere_bol(obs: pd.DataFrame, ref_bas: str, ref_bit: str) -> dict[str, pd.DataFrame]:
    rb, rs = pd.Timestamp(ref_bas), pd.Timestamp(ref_bit)
    return {
        f"{rb.year} öncesi (örneklem dışı)": obs[obs["tarih"] < rb],
        f"{rb.year}-{rs.year} (kuralın seçildiği dönem)": obs[(obs["tarih"] >= rb) & (obs["tarih"] <= rs)],
        f"{rs.year + 1} ve sonrası (örneklem dışı)": obs[obs["tarih"] > rs],
        "Tümü": obs,
    }


def _yuzde(v, isaret=True) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"%{v * 100:+.0f}" if isaret else f"%{v * 100:.0f}"


def _aralik(a) -> str:
    if not isinstance(a, tuple) or any(np.isnan(x) for x in a):
        return "örneklem az"
    return f"{_yuzde(a[0])} / {_yuzde(a[1])}"


def tablo(ozetler: dict[tuple[str, str, str], dict]) -> str:
    """ozetler: {(senaryo, dönem, ufuk): donem_ozeti(...)} -> markdown tablo."""
    bas = ("| Senaryo | Dönem | Ufuk | Hafta | Hisse gözlemi | Enflasyonu yenen | Açık farkla yenen | "
           "Reel ort. | Reel medyan | Evren reel ort. | Seçilen − evren | %90 aralığı |")
    sat = [bas, "|" + "---|" * 12]
    for (sen, don, ufuk), o in ozetler.items():
        if not o.get("Seçim gözlemi"):
            sat.append(f"| {sen} | {don} | {ufuk} | 0 | 0 | – | – | – | – | – | – | – |")
            continue
        sat.append(f"| {sen} | {don} | {ufuk} | {o['Hafta']} | {o['Seçim gözlemi']} | "
                   f"{_yuzde(o['Enflasyonu yenen (hisse)'], False)} | {_yuzde(o['Açık farkla yenen (reel > %10)'], False)} | "
                   f"{_yuzde(o['Seçilenler reel (ort.)'])} | {_yuzde(o['Seçilenler reel (medyan)'])} | "
                   f"{_yuzde(o['Evren reel (ort.)'])} | {_yuzde(o['Seçilen - evren (ort.)'])} | "
                   f"{_aralik(o['Fark %90 aralığı'])} |")
    return "\n".join(sat)


def yorum(ozetler: dict) -> list[str]:
    """Kural dışı, sabit cümleler: aralık sıfırı içeriyorsa 'kanıt yok' denir."""
    cikti = []
    for (sen, don, ufuk), o in ozetler.items():
        if don != "Tümü" or not o.get("Seçim gözlemi"):
            continue
        a = o["Fark %90 aralığı"]
        if not isinstance(a, tuple) or any(np.isnan(x) for x in a):
            hukum = "örneklem güven aralığı için yetersiz"
        elif a[0] > 0:
            hukum = "seçilenler evrenden **anlamlı biçimde iyi** (aralığın tamamı sıfırın üstünde)"
        elif a[1] < 0:
            hukum = "seçilenler evrenden **anlamlı biçimde kötü**"
        else:
            hukum = "seçilenlerle evren arasında **anlamlı fark yok** (aralık sıfırı içeriyor): rastgele seçimden iyi olduğu kanıtlanamadı"
        cikti.append(f"- {sen}, {ufuk}: {hukum}.")
    return cikti


# ---------------------------------------------------------------- çalıştırma

def calistir(fiyatlar, endeks, enflasyon, kural: dict, senaryolar: dict[str, dict]) -> dict:
    ozetler = {}
    for sen, ek in senaryolar.items():
        k = {**kural, **ek}
        secim, evren = haftalik_secimler(fiyatlar, endeks, k)
        obs = gozlemler(fiyatlar, endeks, enflasyon, secim, evren, k)
        if obs.empty:
            continue
        for don, g in donemlere_bol(obs, kural.get("islem_baslangic", "2020-01-01"),
                                    kural.get("islem_bitis", "2025-12-31")).items():
            for ufuk in UFUKLAR:
                ozetler[(sen, don, ufuk)] = donem_ozeti(g[g["ufuk"] == ufuk], kural.get("ezme_esigi", 0.10))
    return ozetler


def rapor(ozetler: dict, evren_sayisi: int, bas: pd.Timestamp, bit: pd.Timestamp, n: int,
          eski_alim: int | None = None) -> str:
    satirlar = [
        f"# Sinyal düzeyinde geniş örneklem testi – {date.today():%d.%m.%Y}", "",
        f"Veri: {bas:%m.%Y} – {bit:%m.%Y}, {evren_sayisi} hisse (bugün işlem görenler). Her hafta kuralın seçeceği "
        f"ilk {n} hisse ayrı gözlemdir; alım ertesi haftanın açılışında, kayma ve komisyon düşülür, temettü hariç. "
        "Bilgi amaçlıdır, yatırım tavsiyesi değildir.", "",
        "**Neden bu test?** Portföy testi 2020-2025'te yalnızca "
        + (f"{eski_alim} " if eski_alim else "birkaç düzine ")
        + "alım gözlemi veriyordu. Burada aynı kural her hafta ölçülür ve veri 2020 öncesine uzatılır, "
        "böylece gözlem sayısı yüzlerce haftaya çıkar. Kural 2020-2025'e bakılarak seçildiği için 2020 öncesi ve "
        "2026 **örneklem dışı** dönemlerdir: asıl kanıt oradan gelir.", "",
        "**Nasıl okunur:** \"Seçilen − evren\", kuralın seçtiği hisselerin aynı hafta aynı likit 100 hissenin "
        "ortalamasından ne kadar iyi ya da kötü olduğudur. \"%90 aralığı\" bu farkın belirsizliğidir; aralık sıfırı "
        "içeriyorsa kuralın rastgele seçimden iyi olduğu kanıtlanamaz. Haftalık gözlemler üst üste bindiği için "
        "aralık 13 haftalık bloklarla hesaplandı.", "",
        "## Sonuç", "", *yorum(ozetler), "",
        "## Ayrıntı", "", tablo(ozetler), "",
        "## Sınırlar", "",
        "- Borsadan çıkan (batan, birleşen) şirketler veride yok: sonuçlar olduğundan iyi görünebilir.",
        "- Evren her tarihte o tarihteki işlem hacmine göre en likit 100 hissedir (bugünkü endeks listesi değil).",
        "- Temel skor (F/K, kalite, bilanço) bu teste girmez; onun geniş testi temel_test raporundadır.",
        "- Piyasa kapısı kapalı haftalarda (BIST 100 40 haftalık ortalamasının altında) seçim yapılmaz.",
    ]
    return "\n".join(satirlar) + "\n"


def uzun_veri(evren: list[str], baslangic: str, es_zamanli: int = 8):
    """2020 öncesine uzanan haftalık veri (borsapy'nin "max" dönemi 10 yılla sınırlı; başlangıç tarihi verilir).

    Dönüş: (fiyatlar, endeks, enflasyon). Alınamayan hisse atlanır; endeks alınamazsa hata."""
    from concurrent.futures import ThreadPoolExecutor

    import borsapy as bp

    from src import geri_test, veri

    def bir(kod):
        try:
            g = veri.kurumsal_islem_duzelt(veri._standartlastir(
                bp.Ticker(kod).history(start=baslangic, interval="1d")), kod)
            return kod, (geri_test._haftalik(g) if len(g) > 200 else None)
        except Exception as e:
            print(f"[uyari] {kod} uzun fiyat: {type(e).__name__}: {e}", file=sys.stderr)
            return kod, None

    with ThreadPoolExecutor(max_workers=es_zamanli) as h:
        fiyatlar = {k: v for k, v in h.map(bir, evren) if v is not None}
    endeks = geri_test._haftalik(veri._standartlastir(bp.Index("XU100").history(start=baslangic)))["Close"]
    tufe = bp.Inflation().tufe(start=baslangic)
    tufe.index = pd.to_datetime(tufe.index).tz_localize(None)
    enflasyon = (1 + tufe["MonthlyInflation"].sort_index() / 100).cumprod().resample("W-FRI").last().ffill()
    return fiyatlar, endeks, enflasyon


def main() -> int:
    import borsapy as bp

    from src import geri_test
    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    # Ayarlar config/kurallar.yaml -> sinyal_testi (yoksa varsayılanlar: 2010'dan, haftada ilk 5, eski test 36 alım)
    ayar = {"baslangic": "2010-01-01", "ilk_n": 5, "eski_alim_sayisi": 36, **(kurallari_oku().get("sinyal_testi") or {})}
    veri_ = None
    try:
        evren = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
        veri_ = uzun_veri(evren, ayar.get("baslangic", "2010-01-01"))
        if len(veri_[0]) < 50 or len(veri_[1]) < 300:
            raise ValueError(f"uzun veri yetersiz ({len(veri_[0])} hisse, {len(veri_[1])} hafta)")
    except Exception as e:
        print(f"[uyari] uzun veri alınamadı, 10 yıllık veriyle devam: {type(e).__name__}: {e}", file=sys.stderr)
        f, en, _, _, enf = geri_test.veri_hazirla({**kural, "periyot": "10y"})
        veri_ = (f, en, enf)
    fiyatlar, endeks, enflasyon = veri_
    if not fiyatlar:
        print("[hata] fiyat verisi yok", file=sys.stderr)
        return 1
    if enflasyon is not None:
        endeks = endeks[endeks.index >= enflasyon.index[0]]  # TÜFE'siz dönem reel getiri veremez
    n = ayar.get("ilk_n", kural.get("pozisyon_sayisi", 5))
    senaryolar = {"Sizin kurallar": {"pozisyon_sayisi": n},
                  "Spekülatifler hariç": {"pozisyon_sayisi": n,
                                          "spek_filtre": {"max_getiri_26h": 1.0, "max_oynaklik": 0.70}}}
    ozetler = calistir(fiyatlar, endeks, enflasyon, kural, senaryolar)
    metin = rapor(ozetler, len(fiyatlar), endeks.index[0], endeks.index[-1], n, ayar.get("eski_alim_sayisi"))
    yol = KOK / "raporlar" / f"sinyal_testi_{date.today().isoformat()}.md"
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
