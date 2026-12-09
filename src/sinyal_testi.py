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

Benzer projelerden alınan ve aynı kapılardan geçirilen aday kurallar (config/on_kayit.yaml, 09.12.2026):
  - Düşük oynaklık (efedilaver/bist-factor-research: değer dışında anlamlı tek sinyal), 52 hafta zirvesine
    yakınlık (Akif3445/bist-analyzer: en güçlü momentum türü), Abdi-Ranaldo alış-satış farkı ile gerçekçi
    maliyet (caganco/ballast-bist), kur/oynaklık şok kapısı (utkuyucel/bifx korku endeksi fikri).
  - Kapılar (src/dogruluk.py): rastgele portföylerin %90'ı, Deflated Sharpe %95, 2026 kilitli dönem.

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

    secim_turu = kural.get("secim", "momentum")
    if secim_turu == "dusuk_oynaklik":
        # 52 haftalık haftalık getiri oynaklığı en düşük olanlar önde (sıralama için işaret ters)
        skor = -kapanis.pct_change(fill_method=None).rolling(52, min_periods=40).std()
    elif secim_turu == "zirveye_yakinlik":
        skor = kapanis / kapanis.rolling(52, min_periods=40).max()
    else:
        skor = gg
    kapi = kapi_serisi(endeks, endeks_ort, kural.get("sok_kapisi"), kural.get("_kur"))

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
        if not kapi.get(t, False):
            continue  # piyasa kapısı kapalı: kural yeni alım yapmaz
        uygun = pd.Series(kapanis.columns.isin(likit), index=kapanis.columns)
        if secim_turu == "momentum":
            uygun &= kapanis.loc[t] > ort.loc[t]
        if spek is not None:
            uygun &= ~spek.loc[t].fillna(False).astype(bool)
        adaylar = skor.loc[t][uygun].dropna().sort_values(ascending=False).index[:n]
        satirlar += [{"tarih": t, "kod": k, "sira": i + 1} for i, k in enumerate(adaylar)]
    return pd.DataFrame(satirlar, columns=["tarih", "kod", "sira"]), evren


def kapi_serisi(endeks: pd.Series, endeks_ort: pd.Series, sok: dict | None = None,
                kur: pd.Series | None = None) -> pd.Series:
    """Piyasa kapısı: BIST 100 40 haftalık ortalamasının üstündeyse açık. `sok` verilirse (bifx korku
    endeksi fikri) ayrıca kapanır: dolar/TL `kur_hafta` haftada `kur_esik`ten çok yükseldiyse ya da BIST 100'ün
    13 haftalık oynaklığı o güne kadarki geçmişin `oynaklik_yuzdelik` yüzdeliğini aştıysa. Geleceğe bakmaz."""
    acik = (endeks > endeks_ort) & endeks_ort.notna()
    if not sok:
        return acik
    oyn = endeks.pct_change().rolling(13, min_periods=13).std()
    esik = oyn.expanding(min_periods=52).quantile(sok.get("oynaklik_yuzdelik", 0.80))
    sok_var = (oyn > esik).fillna(False)
    if kur is not None:
        k = kur.reindex(endeks.index).ffill()
        sok_var |= (k.pct_change(sok.get("kur_hafta", 4), fill_method=None) > sok.get("kur_esik", 0.10)).fillna(False)
    return acik & ~sok_var


def abdi_ranaldo(gunluk: pd.DataFrame, pencere: int = 63) -> pd.Series:
    """Günlük yüksek/düşük/kapanıştan alış-satış farkı tahmini (Abdi & Ranaldo 2017; caganco/ballast-bist,
    Apache-2.0, fikir olarak). Tam fark oranı; pencere ortalamasından, negatif tahminler sıfırlanır."""
    if gunluk is None or not {"High", "Low", "Close"} <= set(gunluk.columns):
        return pd.Series(dtype=float)
    lh = np.log(gunluk[["High", "Low", "Close"]].where(lambda d: d > 0))
    eta = (lh["High"] + lh["Low"]) / 2
    c = lh["Close"]
    s2 = 4 * (c - eta) * (c - eta.shift(-1))
    ort = s2.rolling(pencere, min_periods=pencere // 2).mean().shift(1)  # o gün bilinen veriyle
    return np.sqrt(ort.clip(lower=0))


def getiri_matrisi(acilis: pd.DataFrame, kapanis: pd.DataFrame, hafta: int, kayma: float = 0.0,
                   yayilim: pd.DataFrame | None = None, cikislar: dict | None = None,
                   ayrilis: float = -0.30) -> pd.DataFrame:
    """ileri_getiri'nin tüm tarih ve hisseler için hızlı hali. yayilim verilirse alımda ve satışta yarım
    fark (o haftanın tahmini) ayrıca ödenir. cikislar {kod: son işlem tarihi}: elde tutulurken borsadan
    çıkan pay son fiyatından `ayrilis` kayıpla değerlenir (src/evren_gecmisi.AYRILIS_GETIRISI)."""
    al = acilis.shift(-1).where(acilis.shift(-1).notna(), kapanis.shift(-1))
    cik = kapanis.ffill().shift(-hafta)
    al = al.where(al > 0)
    if yayilim is not None:
        y = (yayilim.reindex_like(kapanis).ffill().fillna(0) / 2).shift(-1)
        al = al * (1 + y)
        cik = cik * (1 - (yayilim.reindex_like(kapanis).ffill().fillna(0) / 2).shift(-hafta))
    if cikislar:
        cik_tarihi = pd.Series(kapanis.index, index=kapanis.index).shift(-hafta)
        for kod, son in cikislar.items():
            if kod in cik.columns and son is not None:
                cik.loc[cik_tarihi > pd.Timestamp(son), kod] *= 1 + ayrilis
    g = cik / (al * (1 + kayma)) - 1
    g.iloc[len(g) - hafta:] = np.nan
    return g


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
    hisse başına getiriler (enflasyonu yenen oranı ve rastgele kıyas için). Satır = hafta x ufuk."""
    kayma = kural.get("kayma", 0.0) or 0.0
    komisyon = 2 * (kural.get("komisyon", 0.0) or 0.0)
    tarihler = endeks.index
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(tarihler)
    acilis = pd.DataFrame({k: v["Open"] for k, v in fiyatlar.items()}).reindex(tarihler)
    yayilim = None
    if kural.get("maliyet") == "abdi_ranaldo":
        yayilim = pd.DataFrame({k: v["Yayilim"] for k, v in fiyatlar.items() if "Yayilim" in v}).reindex(tarihler)
    enf = enflasyon.reindex(tarihler).ffill().bfill() if enflasyon is not None else None
    secim_hafta = {t: g["kod"].tolist() for t, g in secim.groupby("tarih")} if len(secim) else {}
    satirlar = []
    for ad, h in UFUKLAR.items():
        gm = getiri_matrisi(acilis, kapanis, h, kayma, yayilim, kural.get("_cikislar")) - komisyon
        for t, likit in evren.items():
            i = tarihler.get_loc(t)
            if i + h >= len(tarihler):
                continue
            t2 = tarihler[i + h]
            enf_d = float(enf.at[t2] / enf.at[t] - 1) if enf is not None else np.nan
            satir = gm.loc[t]
            ev = satir.reindex(likit).dropna()
            sec = satir.reindex(secim_hafta.get(t, [])).dropna().tolist()
            satirlar.append({
                "tarih": t, "ufuk": ad, "enf": enf_d, "bist": float(endeks.at[t2] / endeks.at[t] - 1),
                "evren": float(ev.mean()) if len(ev) else np.nan,
                "evren_yenen": float(((1 + ev) / (1 + enf_d) - 1 > 0).mean()) if len(ev) and enf is not None else np.nan,
                "secim": float(np.mean(sec)) if sec else np.nan, "secim_n": len(sec),
                "secim_getiriler": sec, "evren_getiriler": ev.to_numpy(dtype=float),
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

def calistir(fiyatlar, endeks, enflasyon, kural: dict, senaryolar: dict[str, dict],
             kilit: pd.Timestamp | None = None, gozlem_sakla: dict | None = None) -> dict:
    """kilit verilirse o tarih ve sonrasındaki haftalar özetlere girmez (kilitli dönem gizli kalır).
    gozlem_sakla bir dict ise her senaryonun ham gözlemleri oraya yazılır (dürüstlük kapıları için)."""
    ozetler = {}
    for sen, ek in senaryolar.items():
        k = {**kural, **ek}
        secim, evren = haftalik_secimler(fiyatlar, endeks, k)
        obs = gozlemler(fiyatlar, endeks, enflasyon, secim, evren, k)
        if obs.empty:
            continue
        if kilit is not None:  # çıkışı da kilitten önce olmalı (12 aylık gözlem 2026 fiyatına bakmasın)
            bitis = obs["tarih"] + pd.to_timedelta(obs["ufuk"].map(UFUKLAR) * 7, unit="D")
            obs = obs[bitis < kilit]
        if gozlem_sakla is not None:
            gozlem_sakla[sen] = obs
        for don, g in donemlere_bol(obs, kural.get("islem_baslangic", "2020-01-01"),
                                    kural.get("islem_bitis", "2025-12-31")).items():
            for ufuk in UFUKLAR:
                ozetler[(sen, don, ufuk)] = donem_ozeti(g[g["ufuk"] == ufuk], kural.get("ezme_esigi", 0.10))
    return ozetler


# ---------------------------------------------------------------- dürüstlük kapıları (src/dogruluk.py)

def ortusmeyen(obs: pd.DataFrame, ufuk: str = "6 ay") -> pd.DataFrame:
    """Seçim yapılan haftalardan birbiriyle örtüşmeyen (ufuk kadar arayla) olanlar: Sharpe için bağımsız örnek."""
    h = UFUKLAR[ufuk]
    s = obs[(obs["ufuk"] == ufuk) & (obs["secim_n"] > 0)].sort_values("tarih")
    tut, son = [], None
    for i, t in zip(s.index, s["tarih"]):
        if son is None or (t - son).days >= 7 * h:
            tut.append(i)
            son = t
    return s.loc[tut]


def kapilar(obs: pd.DataFrame, ad: str, n: int, deneme: int | None = None, sr_varyans: float | None = None,
            kaydet: bool = False) -> dict:
    """Bir senaryo için üç kapının ilk ikisi: rastgele portföy kıyası (6 ve 12 ay) ve Deflated Sharpe
    (örtüşmeyen 6 aylık, enflasyon üstü getiri). Üçüncüsü (kilitli dönem) ayrı bakılır."""
    from src import dogruluk as dg

    sonuc = {}
    for ufuk in UFUKLAR:
        g = obs[(obs["ufuk"] == ufuk) & (obs["secim_n"] > 0)]
        secim = dict(zip(g["tarih"], g["secim"]))
        evren = dict(zip(g["tarih"], g["evren_getiriler"]))
        sonuc[ufuk] = dg.rastgele_kiyas(secim, evren, n=n)
    o = ortusmeyen(obs)
    fazla = (o["secim"] - o["enf"]).to_numpy(dtype=float)
    if kaydet:
        dg.deneme_kaydet("sinyal_testi", ad, "6 ay", fazla)
    d = dg.deflated_sharpe(fazla, deneme if deneme is not None else dg.deneme_sayisi(),
                           sr_varyans if sr_varyans is not None else dg.sharpe_varyansi("6 ay"))
    sonuc["dsr"] = d
    sonuc["gecti"] = bool(all(sonuc[u] and sonuc[u]["gecti"] for u in UFUKLAR)
                          and d and d.get("dsr") is not None and d["dsr"] >= 0.95)
    return sonuc


def kapilar_md(ad: str, k: dict) -> list[str]:
    from src import dogruluk as dg

    s = [dg.rastgele_md(ad, u, k.get(u)) for u in UFUKLAR]
    s.append(dg.dsr_md(ad, k.get("dsr")))
    s.append(f"- **{ad} – sonuç:** " + ("ilk iki kapıdan **geçti**; kilitli dönemle doğrulanmalı."
                                         if k.get("gecti") else "kapılardan **geçmedi**: kurallara eklenmez."))
    return s


def sok_analizi(obs: pd.DataFrame, kapi_ma: pd.Series, kapi_sok: pd.Series) -> list[str]:
    """Şok kapısının yalnızca kendisinin kapattığı haftalarda (40h ortalama kapısı açıkken) likit evrenin
    sonraki reel getirisi, iki kapının da açık olduğu haftalardan düşük mü? Düşükse kapı işe yarıyor."""
    satir = []
    for ufuk in UFUKLAR:
        g = obs[obs["ufuk"] == ufuk].set_index("tarih")
        reel = _reel(g["evren"], g["enf"])
        ma = kapi_ma.reindex(reel.index).fillna(False).astype(bool)
        sk = kapi_sok.reindex(reel.index).fillna(False).astype(bool)
        yalniz_sok = reel[ma & ~sk].dropna()
        acik = reel[ma & sk].dropna()
        if len(yalniz_sok) < 10 or len(acik) < 10:
            satir.append(f"- {ufuk}: şok kapısının tek başına kapattığı hafta sayısı az ({len(yalniz_sok)}); karar verilemez.")
            continue
        fark = float(yalniz_sok.mean() - acik.mean())
        hukum = ("şok haftalarında sonraki getiri **daha düşük**: kapı işe yarıyor olabilir" if fark < -0.05 else
                 "şok haftalarında sonraki getiri düşük değil: kapı fırsat kaçırtıyor" if fark > 0 else
                 "fark küçük: kapının katkısı belirsiz")
        satir.append(f"- {ufuk}: şok kapısının kapattığı {len(yalniz_sok)} haftada likit evrenin reel getirisi "
                     f"ort. {_yuzde(yalniz_sok.mean())}, iki kapının açık olduğu {len(acik)} haftada "
                     f"{_yuzde(acik.mean())} (fark {_yuzde(fark)}); {hukum}.")
    return satir


def rapor(ozetler: dict, evren_sayisi: int, bas: pd.Timestamp, bit: pd.Timestamp, n: int,
          eski_alim: int | None = None, durustluk: list[str] | None = None, kilit: list[str] | None = None,
          sok: list[str] | None = None, cikan_sayisi: int = 0) -> str:
    satirlar = [
        f"# Sinyal düzeyinde geniş örneklem testi – {date.today():%d.%m.%Y}", "",
        f"Veri: {bas:%m.%Y} – {bit:%m.%Y}, {evren_sayisi} hisse ("
        + (f"bugün işlem görenler + 2015 sonundan beri borsadan çıkan {cikan_sayisi} pay" if cikan_sayisi
           else "bugün işlem görenler") + "). Her hafta kuralın seçeceği "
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
        *(["## Şans ve aşırı uyum kapıları (kilitli dönem hariç)", "",
           "Bir kural ancak (1) aynı haftalarda aynı likit evrenden rastgele seçilen portföylerin en az %90'ından "
           "iyiyse, (2) denenen tüm kurallar hesaba katıldığında Deflated Sharpe en az %95 ise ve (3) kilitli 2026 "
           "döneminde de evreni geçiyorsa kurallara eklenir.", "", *durustluk, ""] if durustluk else []),
        *(["## Kilitli dönem (2026)", "", *kilit, ""] if kilit else []),
        *(["## Şok kapısı (kur ve oynaklık sıçraması) işe yarıyor mu?", "", *sok, ""] if sok else []),
        "## Sınırlar", "",
        ("- Borsadan çıkan paylar yalnız 2015 sonundan beri var (Borsa İstanbul bülteni); elde tutulurken çıkan pay "
         "son fiyatından %30 kayıpla değerlenir. 2015 öncesinde çıkanlar yok: o yıllar biraz iyimser olabilir."
         if cikan_sayisi else
         "- Borsadan çıkan (batan, birleşen) şirketler veride yok: sonuçlar olduğundan iyi görünebilir."),
        "- Evren her tarihte o tarihteki işlem hacmine göre en likit 100 hissedir (bugünkü endeks listesi değil).",
        "- Temel skor (F/K, kalite, bilanço) bu teste girmez; onun geniş testi temel_test raporundadır.",
        "- Gerçekçi maliyet senaryosu alış-satış farkını günlük yüksek/düşük/kapanıştan tahmin eder (Abdi-Ranaldo); "
        "diğer senaryolarda sabit kayma ve komisyon kullanılır.",
        "- Piyasa kapısı kapalı haftalarda (BIST 100 40 haftalık ortalamasının altında) seçim yapılmaz.",
    ]
    return "\n".join(satirlar) + "\n"


CIKISLAR: dict[str, pd.Timestamp] = {}   # uzun_veri doldurur: borsadan çıkan pay -> son işlem günü


def fiyatlar_ekle_cikanlar(fiyatlar: dict, arsiv: pd.DataFrame | None = None) -> list[str]:
    """Borsa İstanbul bülten arşivinden (src/evren_gecmisi, 2015 sonundan beri) borsadan çıkan payları
    haftalık fiyat olarak ekler; son işlem günleri CIKISLAR'a yazılır. Arşiv yoksa hiçbir şey eklenmez."""
    from src import evren_gecmisi as eg

    try:
        arsiv = eg.arsiv_oku() if arsiv is None else arsiv
    except Exception as e:
        print(f"[uyari] bülten arşivi okunamadı: {type(e).__name__}: {e}", file=sys.stderr)
        return []
    if arsiv is None or arsiv.empty:
        return []
    from src import geri_test

    eklenen = []
    for kod, g in eg.cikan_fiyatlari(arsiv).items():
        if kod in fiyatlar:
            continue
        h = geri_test._haftalik(g)
        if len(h) < 13:
            continue
        fiyatlar[kod] = h
        CIKISLAR[kod] = pd.Timestamp(g.attrs.get("son_islem", g.index[-1]))
        eklenen.append(kod)
    return eklenen


PARCA_SINIRI = "2010-01-01"   # tek istekte çok eski başlangıç birçok hissede boş dönüyor: iki parçada istenir


def uzun_tarihce(nesne, baslangic: str, ad: str = "", sinir: str = PARCA_SINIRI) -> pd.DataFrame:
    """Günlük tarihçe; sınırdan eskisi ayrı istenir ve birleştirilir. Eski parça alınamazsa yeni parça yeter."""
    parcalar = []
    if pd.Timestamp(baslangic) < pd.Timestamp(sinir):
        try:
            eski = nesne.history(start=baslangic, end=(pd.Timestamp(sinir) - pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                                 interval="1d")
            if eski is not None and len(eski):
                parcalar.append(eski)
        except Exception as e:
            print(f"[bilgi] {ad} {sinir} öncesi alınamadı: {type(e).__name__}", file=sys.stderr)
        baslangic = sinir
    parcalar.append(nesne.history(start=baslangic, interval="1d"))
    dolu = [x for x in parcalar if x is not None and len(x)]
    if not dolu:
        return parcalar[-1]
    df = pd.concat(dolu)
    return df[~df.index.duplicated(keep="last")].sort_index()


def uzun_veri(evren: list[str], baslangic: str, es_zamanli: int = 8):
    """2020 öncesine uzanan haftalık veri (borsapy'nin "max" dönemi 10 yılla sınırlı; başlangıç tarihi verilir,
    kaynak ne kadar eskiye gidiyorsa oradan başlar; reel getiri için TÜFE'nin başladığı tarih sınırdır).

    Dönüş: (fiyatlar, endeks, enflasyon). Alınamayan hisse atlanır; endeks alınamazsa hata."""
    from concurrent.futures import ThreadPoolExecutor

    import borsapy as bp

    from src import geri_test, veri

    def bir(kod):
        try:
            g = veri.kurumsal_islem_duzelt(veri._standartlastir(uzun_tarihce(bp.Ticker(kod), baslangic, kod)), kod)
            if len(g) <= 200:
                return kod, None
            h = geri_test._haftalik(g)
            h["Yayilim"] = abdi_ranaldo(g).resample("W-FRI").last().reindex(h.index)
            return kod, h
        except Exception as e:
            print(f"[uyari] {kod} uzun fiyat: {type(e).__name__}: {e}", file=sys.stderr)
            return kod, None

    with ThreadPoolExecutor(max_workers=es_zamanli) as h:
        fiyatlar = {k: v for k, v in h.map(bir, evren) if v is not None}
    fiyatlar_ekle_cikanlar(fiyatlar)
    endeks = geri_test._haftalik(veri._standartlastir(uzun_tarihce(bp.Index("XU100"), baslangic, "XU100")))["Close"]
    tufe = bp.Inflation().tufe(start=baslangic)
    tufe.index = pd.to_datetime(tufe.index).tz_localize(None)
    enflasyon = (1 + tufe["MonthlyInflation"].sort_index() / 100).cumprod().resample("W-FRI").last().ffill()
    return fiyatlar, endeks, enflasyon


SOK_KAPISI = {"kur_hafta": 4, "kur_esik": 0.10, "oynaklik_yuzdelik": 0.80}   # ön kayıt: config/on_kayit.yaml


def senaryolar_(n: int) -> dict[str, dict]:
    spek = {"max_getiri_26h": 1.0, "max_oynaklik": 0.70}
    return {
        "Sizin kurallar": {"pozisyon_sayisi": n},
        "Spekülatifler hariç": {"pozisyon_sayisi": n, "spek_filtre": spek},
        "Sizin kurallar, gerçekçi maliyet": {"pozisyon_sayisi": n, "maliyet": "abdi_ranaldo"},
        "Düşük oynaklık": {"pozisyon_sayisi": n, "secim": "dusuk_oynaklik"},
        "52 hafta zirvesine yakınlık": {"pozisyon_sayisi": n, "secim": "zirveye_yakinlik"},
        "Sizin kurallar + şok kapısı": {"pozisyon_sayisi": n, "sok_kapisi": SOK_KAPISI},
    }


def main() -> int:
    import borsapy as bp

    from src import dogruluk as dg
    from src import geri_test, veri
    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    # Ayarlar config/kurallar.yaml -> sinyal_testi (yoksa varsayılanlar: kaynağın verdiği en eski tarihten)
    ayar = {"baslangic": "2000-01-01", "ilk_n": 5, "eski_alim_sayisi": 36, **(kurallari_oku().get("sinyal_testi") or {})}
    veri_ = None
    try:
        evren = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
        veri_ = uzun_veri(evren, ayar.get("baslangic", "2000-01-01"))
        if len(veri_[0]) - len(CIKISLAR) < 300 or len(veri_[1]) < 300:  # likit 100 evreni için yüzlerce hisse gerekir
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
    try:
        kur = geri_test._gunluk_kapanis_haftalik(
            veri._standartlastir(bp.FX("USD").history(start=ayar.get("baslangic", "2000-01-01")))["Close"])
    except Exception as e:
        print(f"[uyari] dolar/TL alınamadı, şok kapısı yalnız oynaklıkla: {type(e).__name__}: {e}", file=sys.stderr)
        kur = None
    n = ayar.get("ilk_n", kural.get("pozisyon_sayisi", 5))
    kural = {**kural, "_kur": kur, "_cikislar": dict(CIKISLAR)}
    senaryolar = senaryolar_(n)

    kilit_t = dg.kilit_tarihi()
    acik = dg.kilit_acik_mi("sinyal_testi")
    if acik:
        dg.kilit_acilisi_kaydet("sinyal_testi")
    gozlem = {}
    ozetler = calistir(fiyatlar, endeks, enflasyon, kural, senaryolar, kilit=kilit_t, gozlem_sakla=gozlem)

    deneme, sr_var = dg.deneme_sayisi(), dg.sharpe_varyansi("6 ay")
    durustluk, gecen = [], []
    for sen, obs in gozlem.items():
        k = kapilar(obs, sen, n, deneme + len(senaryolar), sr_var, kaydet=True)
        durustluk += kapilar_md(sen, k)
        if k["gecti"]:
            gecen.append(sen)

    kilit_md = [dg.kilit_md("sinyal_testi", acik)]
    if acik:
        ac = calistir(fiyatlar, endeks, enflasyon, kural, senaryolar)
        for sen in senaryolar:
            for ufuk in UFUKLAR:
                o = ac.get((sen, f"{kilit_t.year} ve sonrası (örneklem dışı)", ufuk)) or {}
                if o.get("Seçim gözlemi"):
                    kilit_md.append(f"- {sen}, {ufuk}: seçilen − evren {_yuzde(o['Seçilen - evren (ort.)'])}, "
                                    f"seçilenler reel {_yuzde(o['Seçilenler reel (ort.)'])} ({o['Hafta']} hafta).")
    elif gecen:
        kilit_md.append(f"- İlk iki kapıdan geçenler: {', '.join(gecen)}. Kilit bir kez açılarak doğrulanmalı.")

    sok = None
    if "Sizin kurallar" in gozlem:
        ort = endeks.rolling(kural.get("ortalama_hafta", 40), min_periods=kural.get("ortalama_hafta", 40)).mean()
        kapi_ma = kapi_serisi(endeks, ort)
        kapi_sok = kapi_serisi(endeks, ort, SOK_KAPISI, kur)
        sok = sok_analizi(gozlem["Sizin kurallar"], kapi_ma, kapi_sok)

    metin = rapor(ozetler, len(fiyatlar), endeks.index[0], endeks.index[-1], n, ayar.get("eski_alim_sayisi"),
                  durustluk=durustluk, kilit=kilit_md, sok=sok, cikan_sayisi=len(CIKISLAR))
    yol = KOK / "raporlar" / f"sinyal_testi_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
