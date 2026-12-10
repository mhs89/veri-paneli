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
    if kural.get("kapi_yok"):
        kapi = pd.Series(True, index=tarihler)
    uyg = kural.get("_uygulama") or {}
    tem_verim = esas = None
    oz = {}
    if secim_turu in ("uygulama", "puan"):
        tem_verim = temettu_verimi(uyg.get("temettu") or {}, kapanis)
        esas = (uyg.get("esas") if uyg.get("esas") is not None else pd.DataFrame(index=tarihler)).reindex(
            index=tarihler, columns=kapanis.columns)
        oz = {"momentum": gg, "temettu": tem_verim, "esas": esas,
              "zirve": kapanis / kapanis.rolling(52, min_periods=40).max(),
              "surekli": temettu_surekliligi(uyg.get("temettu") or {}, kapanis),
              "sektor": sektor_momentumu(gg, uyg.get("sektor") or {}),
              "_harita": uyg.get("sektor") or {}}
        for ad in ("reel_buyume", "karli", "net_borc_favok"):
            d = uyg.get(ad)
            oz[ad] = (d if d is not None else pd.DataFrame(index=tarihler)).reindex(index=tarihler, columns=kapanis.columns)
    dusus = None
    if kural.get("dusus_esigi"):
        dusus = endeks <= endeks.rolling(52, min_periods=26).max() * (1 - kural["dusus_esigi"])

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
        if dusus is not None and not bool(dusus.at[t]):
            continue  # yalnız BIST 100 zirvesinden yeterince düşmüşken alım
        if secim_turu == "puan":
            adaylar = puan_secimi(oz, t, uygun, hacim_ort.loc[t] if hacim_ort is not None else None, kural)
        elif secim_turu == "uygulama":
            adaylar = uygulama_secimi(gg.loc[t], tem_verim.loc[t], esas.loc[t], uygun, hacim_ort.loc[t] if hacim_ort is not None else None,
                                      kural.get("uygulama_bolum", (6, 4)))
        else:
            adaylar = skor.loc[t][uygun].dropna().sort_values(ascending=False).index[:n]
        satirlar += [{"tarih": t, "kod": k, "sira": i + 1} for i, k in enumerate(adaylar)]
    return pd.DataFrame(satirlar, columns=["tarih", "kod", "sira"]), evren


def sektor_momentumu(gg: pd.DataFrame, harita: dict[str, str], en_az: int = 3) -> pd.DataFrame:
    """Her hisseye kendi sektörünün (en az `en_az` hisseli) 26 haftalık göreceli gücünün ortalaması:
    sektör dönüşü bileşeni. Sektörü bilinmeyen hisse boş (orta sıra)."""
    if not harita:
        return pd.DataFrame(index=gg.index, columns=gg.columns, dtype=float)
    sek = pd.Series({k: harita.get(k) for k in gg.columns}).dropna()
    sonuc = pd.DataFrame(index=gg.index, columns=gg.columns, dtype=float)
    for ad, uyeler in sek.groupby(sek).groups.items():
        uyeler = list(uyeler)
        if len(uyeler) < en_az:
            continue
        ort = gg[uyeler].mean(axis=1)
        for k in uyeler:
            sonuc[k] = ort
    return sonuc


def ust_sektorler(oz: dict, t: pd.Timestamp, adaylar, k: int, olcut: str = "sektor", en_az: int = 3) -> list[str]:
    """Adaylar içinde en az `en_az` hissesi olan sektörleri ölçüte göre sıralar (sektor: 26h göreceli güç;
    reel_buyume: sektördeki hisselerin reel büyüme ortancası); en iyi k sektörün hisselerini döndürür."""
    harita = oz["_harita"]
    sek = pd.Series({a: harita.get(a) for a in adaylar}).dropna()
    if sek.empty:
        return []
    deger = oz[olcut].loc[t].reindex(sek.index)
    tablo = pd.DataFrame({"s": sek, "d": deger}).groupby("s")["d"].agg(["median", "count"])
    tablo = tablo[(tablo["count"] >= en_az) & tablo["median"].notna()]
    secilen = set(tablo["median"].nlargest(k).index)
    return [a for a, x in sek.items() if x in secilen]


def rejim_tablosu(gozlem: dict[str, pd.DataFrame], senaryolar: dict, rejimler: dict[str, pd.Series]) -> str:
    """Her senaryonun rastgele portföylere göre yüzdeliği, makro rejimlere göre ayrı (6 ay). rejimler:
    ad -> o hafta rejim geçerli mi (bool). Hangi koşulda hangi bileşenin işe yaradığını gösterir."""
    from src import dogruluk as dg

    adlar = [a for a, r in rejimler.items() if r is not None]
    sat = ["| Senaryo | " + " | ".join(f"{a}: evet | {a}: hayır" for a in adlar) + " |",
           "|" + "---|" * (1 + 2 * len(adlar))]
    for sen, obs in gozlem.items():
        n = min(senaryolar.get(sen, {}).get("pozisyon_sayisi", 5), 10)
        g = obs[(obs["ufuk"] == "6 ay") & (obs["secim_n"] > 0)]
        hucre = []
        for a in adlar:
            r = rejimler[a].reindex(g["tarih"]).fillna(False).astype(bool).to_numpy()
            for maske in (r, ~r):
                gg_ = g[maske]
                k = dg.rastgele_kiyas(dict(zip(gg_["tarih"], gg_["secim"])),
                                      dict(zip(gg_["tarih"], gg_["evren_getiriler"])), n=n)
                hucre.append("–" if not k or k["donem"] < 26 else f"%{k['yuzdelik']*100:.0f} ({k['donem']}h)")
        sat.append(f"| {sen} | " + " | ".join(hucre) + " |")
    return "\n".join(sat)


def temettu_surekliligi(temettu: dict[str, pd.Series], kapanis: pd.DataFrame, yil: int = 5,
                        en_az: int = 4) -> pd.DataFrame:
    """Son `yil` tamamlanmış takvim yılının en az `en_az`ünde temettü ödemiş mi (o gün bilinen)."""
    sut = {}
    for k in kapanis.columns:
        d = temettu.get(k)
        if d is None or not len(d):
            sut[k] = pd.Series(False, index=kapanis.index)
            continue
        yillar = set(pd.DatetimeIndex(d.index).year)
        sut[k] = pd.Series([sum((t.year - i) in yillar for i in range(1, yil + 1)) >= en_az for t in kapanis.index],
                           index=kapanis.index)
    return pd.DataFrame(sut, index=kapanis.index).reindex(columns=kapanis.columns)


def puan_secimi(oz: dict[str, pd.DataFrame], t: pd.Timestamp, uygun: pd.Series, hacim: pd.Series | None,
                kural: dict) -> list[str]:
    """Genel puanlı seçim (bileşen ayrıştırma ve yeni adaylar için). kural:
      bilesenler: sıraları ortalanacak göstergeler (momentum, temettu, esas, zirve, reel_buyume); eksik = orta sıra
      filtreler: reel_buyume_pozitif, temettu_surekli, temettu_tavan (verim üst sınırı), kalite (kârlı ve
                 net borç/FAVÖK < 2 ve son 12 ayda temettü), likit_sira (puan yerine likiditeye göre)
      pozisyon_sayisi (varsayılan 10), bolum (6, 4): en likit 30'dan / diğerlerinden."""
    from src.birlesik_test import hisse_sec

    f = kural.get("filtreler") or {}
    u = uygun.copy()
    if f.get("reel_buyume_pozitif"):
        u &= oz["reel_buyume"].loc[t].reindex(u.index) > 0
    if f.get("temettu_surekli"):
        u &= oz["surekli"].loc[t].reindex(u.index).fillna(False).astype(bool)
    if f.get("temettu_tavan") is not None:
        u &= ~(oz["temettu"].loc[t].reindex(u.index) > f["temettu_tavan"])
    if f.get("kalite"):
        u &= (oz["karli"].loc[t].reindex(u.index) > 0) & (oz["net_borc_favok"].loc[t].reindex(u.index) < 2) \
            & (oz["temettu"].loc[t].reindex(u.index) > 0)
    if f.get("ust_sektor") and oz.get("_harita"):
        u &= pd.Series(u.index.isin(ust_sektorler(oz, t, u[u.fillna(False).astype(bool)].index,
                                                   f["ust_sektor"], f.get("sektor_olcut", "sektor"))), index=u.index)
    adaylar = list(u[u.fillna(False).astype(bool)].index)
    if not adaylar:
        return []
    n = kural.get("pozisyon_sayisi", 10)
    if f.get("likit_sira"):
        puan = hacim.reindex(adaylar).fillna(0) if hacim is not None else pd.Series(1.0, index=adaylar)
    else:
        bil = kural.get("bilesenler") or ["momentum"]
        puan = pd.DataFrame({b: oz[b].loc[t].reindex(adaylar) for b in bil}).rank(pct=True).fillna(0.5).mean(axis=1)
    if kural.get("bolum"):
        otuz = set(hacim.reindex(adaylar).dropna().nlargest(30).index) if hacim is not None else set(adaylar[:30])
        return hisse_sec(puan, otuz, *kural["bolum"])
    return list(puan.sort_values(ascending=False).index[:n])


def temettu_verimi(temettu: dict[str, pd.Series], kapanis: pd.DataFrame) -> pd.DataFrame:
    """Son 52 haftada dağıtılan temettü / o haftanın kapanışı (o gün bilinen)."""
    sut = {}
    for k in kapanis.columns:
        d = temettu.get(k)
        if d is None or not len(d):
            continue
        h = d.resample("W-FRI").sum().reindex(kapanis.index, fill_value=0.0)
        sut[k] = h.rolling(52, min_periods=1).sum() / kapanis[k]
    return pd.DataFrame(sut, index=kapanis.index).reindex(columns=kapanis.columns)


def uygulama_secimi(momentum: pd.Series, temettu: pd.Series, esas: pd.Series, uygun: pd.Series,
                    hacim: pd.Series | None, bolum=(6, 4)) -> list[str]:
    """Uygulamanın birleşik stratejisindeki hisse seçimi (src/birlesik_test.puanla + hisse_sec): momentum,
    temettü verimi ve esas faaliyet kârı payı sıralarının ortalaması, eksik veri orta sıra; 6 hisse en likit
    30'dan (BIST 30 vekili), 4 hisse diğerlerinden."""
    from src.birlesik_test import hisse_sec, puanla

    adaylar = list(uygun[uygun].index)
    if not adaylar:
        return []
    puan = puanla(adaylar, momentum, temettu, esas)
    otuz = set(hacim.reindex(adaylar).dropna().nlargest(30).index) if hacim is not None else set(adaylar[:30])
    return hisse_sec(puan, otuz, *bolum)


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
          sok: list[str] | None = None, cikan_sayisi: int = 0, alt_donem: str = "",
          rejim: str = "") -> str:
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
        *(["## Alt dönemlerde rastgele portföylere göre yüzdelik", "",
           "Her hücre: kuralın, aynı haftalarda aynı evrenden rastgele seçilen 500 portföyün yüzde kaçından iyi "
           "olduğu. %90 ve üstü ✅. Bir kural ancak dönemlerin çoğunda yüksek kalıyorsa tesadüf değildir.", "",
           alt_donem, ""] if alt_donem else []),
        *(["## Makro koşullara göre (6 ay, rastgele portföylere göre yüzdelik)", "",
           "Aynı kural farklı koşullarda: borsa trendde mi, kur hızlı yükseliyor mu, reel faiz eksi mi, faiz düşüyor "
           "mu? Parantez içi hafta sayısı. 26 haftadan az gözlemli hücre boş. Yabancı akışı ücretsiz geçmiş verisi "
           "olmadığı için ölçülemedi.", "", rejim, ""] if rejim else []),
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
        "- \"Uygulamanın hisse seçimi\" birleşik stratejinin hisse tarafıdır (momentum + temettü verimi + esas faaliyet "
        "payı, spekülatifler hariç, 10 hisse: 6'sı en likit 30'dan). BIST 100/30 üyeliği yerine o haftanın en likit "
        "100/30 hissesi kullanılır; esas faaliyet payı 2018'den önce yoktur (orta sıra). Piyasa kapısı uygulanmaz; "
        "altın/fon dağılımı bu teste girmez (yalnız hisse seçimi rastgele seçimle kıyaslanır).",
        "- Piyasa kapısı kapalı haftalarda (BIST 100 40 haftalık ortalamasının altında) seçim yapılmaz.",
    ]
    return "\n".join(satirlar) + "\n"


def tam_seri(getir, baslangic: str, ad: str, deneme: int = 3, tolerans_gun: int = 400):
    """Kaynak bazen kısa geçmiş döndürüyor (bir çalıştırmada TÜFE/endeks 2012'den başladı ve tüm sonuçlar
    kaydı). Başlangıçtan `tolerans_gun`den geç başlayan seri yeniden istenir; en uzunu kullanılır ve uyarı yazılır."""
    import time

    en_iyi = None
    for i in range(deneme):
        try:
            s = getir()
        except Exception as e:
            print(f"[uyari] {ad} alınamadı ({i + 1}. deneme): {type(e).__name__}", file=sys.stderr)
            s = None
        if s is not None and len(s) and (en_iyi is None or s.index.min() < en_iyi.index.min()):
            en_iyi = s
        if en_iyi is not None and (en_iyi.index.min() - pd.Timestamp(baslangic)).days <= tolerans_gun:
            return en_iyi
        time.sleep(5 * (i + 1))
    if en_iyi is None:
        raise ValueError(f"{ad} alınamadı")
    print(f"[uyari] {ad} geçmişi {en_iyi.index.min():%m.%Y}'den başlıyor (istenen {baslangic})", file=sys.stderr)
    return en_iyi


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
    endeks = tam_seri(lambda: geri_test._haftalik(veri._standartlastir(
        uzun_tarihce(bp.Index("XU100"), baslangic, "XU100")))["Close"], baslangic, "XU100")

    def _tufe():
        t = bp.Inflation().tufe(start=baslangic)
        t.index = pd.to_datetime(t.index).tz_localize(None)
        return t
    tufe = tam_seri(_tufe, baslangic, "TÜFE")
    enflasyon = (1 + tufe["MonthlyInflation"].sort_index() / 100).cumprod().resample("W-FRI").last().ffill()
    return fiyatlar, endeks, enflasyon


def uygulama_verisi(fiyatlar: dict, tarihler: pd.DatetimeIndex, likidite_ilk: int = 100,
                    esas_bas: tuple[int, int] = (2018, 1), enflasyon: pd.Series | None = None) -> dict:
    """Puanlı seçimler için temettü (tüm hisseler) ve bilanço göstergeleri (2018'den beri en az bir hafta
    likit ilk 100'e girmiş hisseler; İş Yatırım bilançosu 2018 öncesi yok -> o yıllarda orta sıra / filtre dışı).
    Bilanço göstergeleri haftaya o gün açıklanmış son çeyrekle eşlenir:
      esas (esas faaliyet kârı payı), reel_buyume (son 12 ay satış ve faaliyet kârı yıllık büyümesinin TÜFE
      üstü kısmı, ikisinin küçüğü), karli (son 12 ay net kâr), net_borc_favok."""
    from datetime import date as _d

    from src import temel_test as tt
    from src import tms29
    from src.fikir_testi import _temettuler

    try:
        tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29 TÜFE yüklenemedi: {type(e).__name__}", file=sys.stderr)
    temettu = _temettuler(sorted(fiyatlar))
    hacim = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(tarihler)
    h = hacim.rolling(26, min_periods=13).mean()
    h = h[h.index >= pd.Timestamp(esas_bas[0], 1, 1)]
    kodlar = sorted({k for _, r in h.iterrows() for k in r.dropna().nlargest(likidite_ilk).index})
    son = tt.aciklanmis_son_ceyrek(_d.today())
    ceyrekler, (y, c) = [], esas_bas
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    hafta_ceyrek = pd.Series({t: tt.aciklanmis_son_ceyrek(t.date()) for t in tarihler if t.year >= esas_bas[0]},
                             dtype=object)
    tufe_y = None
    if enflasyon is not None:
        e = enflasyon.reindex(tarihler).ffill()
        tufe_y = e / e.shift(52) - 1
    alanlar = {"esas": {}, "reel_buyume": {}, "karli": {}, "net_borc_favok": {}}
    for k in kodlar:
        try:
            v = tt.mali_veri(k, ceyrekler)
        except Exception as e:
            print(f"[uyari] {k} bilanço: {type(e).__name__}", file=sys.stderr)
            continue
        q = {}
        for yc in set(hafta_ceyrek):
            g = tt.gostergeler(v, *yc, None)
            y0, c0 = tt.onceki(*yc, 4)
            byme = []
            for kalem in ("satis", "faaliyet"):
                a, b = tt.ttm(v, kalem, *yc), tt.ttm(v, kalem, y0, c0)
                byme.append(a / b if a is not None and b and b > 0 and a > 0 else (0.0 if a is not None and b and b > 0 else None))
            q[yc] = {"esas": g.get("esas_faaliyet_payi"), "karli": g.get("net_kar_ttm"),
                     "net_borc_favok": g.get("net_borc_favok"),
                     "oran": min(byme) if None not in byme else None}
        haftalik = pd.DataFrame([q[x] for x in hafta_ceyrek], index=hafta_ceyrek.index).apply(pd.to_numeric, errors="coerce")
        for ad in ("esas", "karli", "net_borc_favok"):
            alanlar[ad][k] = haftalik[ad]
        oran = haftalik["oran"]
        alanlar["reel_buyume"][k] = (oran / (1 + tufe_y.reindex(oran.index)) - 1) if tufe_y is not None else oran - 1
    sonuc = {ad: pd.DataFrame(d).reindex(tarihler) for ad, d in alanlar.items()}
    return {"temettu": temettu, **sonuc, "esas_hisse": len(alanlar["esas"])}


SOK_KAPISI = {"kur_hafta": 4, "kur_esik": 0.10, "oynaklik_yuzdelik": 0.80}   # ön kayıt: config/on_kayit.yaml


def senaryolar_(n: int, uygulama: bool = False) -> dict[str, dict]:
    spek = {"max_getiri_26h": 1.0, "max_oynaklik": 0.70}
    temel = {
        "Sizin kurallar": {"pozisyon_sayisi": n},
        "Spekülatifler hariç": {"pozisyon_sayisi": n, "spek_filtre": spek},
        "Sizin kurallar, gerçekçi maliyet": {"pozisyon_sayisi": n, "maliyet": "abdi_ranaldo"},
        "Düşük oynaklık": {"pozisyon_sayisi": n, "secim": "dusuk_oynaklik"},
        "52 hafta zirvesine yakınlık": {"pozisyon_sayisi": n, "secim": "zirveye_yakinlik"},
        "Sizin kurallar + şok kapısı": {"pozisyon_sayisi": n, "sok_kapisi": SOK_KAPISI},
    }
    if not uygulama:
        return temel
    # Uygulamanın hisse seçimi, bileşen ayrıştırması ve yeni adaylar (ön kayıt: config/on_kayit.yaml, 09.12.2026).
    # Hepsi: spekülatifler hariç, piyasa kapısı yok, 10 hisse.
    o = {"spek_filtre": spek, "kapi_yok": True, "pozisyon_sayisi": 10}
    p = {**o, "secim": "puan"}
    return {
        "Uygulamanın hisse seçimi (birleşik strateji puanı)": {**o, "secim": "uygulama"},
        "Ayrıştırma: yalnız momentum": {**p, "bilesenler": ["momentum"], "bolum": (6, 4)},
        "Ayrıştırma: yalnız temettü verimi": {**p, "bilesenler": ["temettu"], "bolum": (6, 4)},
        "Ayrıştırma: yalnız esas faaliyet payı": {**p, "bilesenler": ["esas"], "bolum": (6, 4)},
        "Ayrıştırma: momentum + temettü": {**p, "bilesenler": ["momentum", "temettu"], "bolum": (6, 4)},
        "Ayrıştırma: momentum + esas": {**p, "bilesenler": ["momentum", "esas"], "bolum": (6, 4)},
        "Ayrıştırma: temettü + esas": {**p, "bilesenler": ["temettu", "esas"], "bolum": (6, 4)},
        "Ayrıştırma: 6/4 bölmesiz uygulama puanı": {**p, "bilesenler": ["momentum", "temettu", "esas"]},
        "Geniş yayılım: spekülatifler hariç, puansız (en likit 30)": {**p, "pozisyon_sayisi": 30,
                                                                       "filtreler": {"likit_sira": True}},
        "Spekülatifler hariç + 52h zirvesi (10 hisse)": {**p, "bilesenler": ["zirve"]},
        "Sektör dönüşü: en güçlü sektörlerin hisseleri": {**p, "bilesenler": ["sektor"], "bolum": (6, 4)},
        "Sektör seçimi: en güçlü 3 sektörün en likit hisseleri": {**p, "filtreler": {"ust_sektor": 3, "likit_sira": True}},
        "En güçlü 3 sektörde uygulama puanı": {**p, "bilesenler": ["momentum", "temettu", "esas"],
                                              "filtreler": {"ust_sektor": 3}},
        "Reel büyümesi en yüksek 3 sektörde uygulama puanı": {**p, "bilesenler": ["momentum", "temettu", "esas"],
                                                             "filtreler": {"ust_sektor": 3, "sektor_olcut": "reel_buyume"}},
        "Önerilen puan: momentum + temettü + sektör (esassız)": {**p, "bilesenler": ["momentum", "temettu", "sektor"],
                                                                "bolum": (6, 4)},
        "Uygulama puanı + sektör dönüşü": {**p, "bilesenler": ["momentum", "temettu", "esas", "sektor"],
                                          "bolum": (6, 4)},
        "Reel büyüme (satış ve faaliyet kârı TÜFE üstü)": {**p, "bilesenler": ["reel_buyume"],
                                                          "filtreler": {"reel_buyume_pozitif": True}},
        "Düşüş sonrası kalite (BIST 100 zirveden %20+ aşağı)": {**p, "dusus_esigi": 0.20,
                                                                "filtreler": {"kalite": True, "likit_sira": True}},
        "Temettü: süreklilik + %10 verim tavanı": {**p, "bilesenler": ["temettu"],
                                                  "filtreler": {"temettu_surekli": True, "temettu_tavan": 0.10}},
        "Uygulama puanı + temettü sürekliliği/tavanı": {**p, "bilesenler": ["momentum", "temettu", "esas"],
                                                       "bolum": (6, 4),
                                                       "filtreler": {"temettu_surekli": True, "temettu_tavan": 0.10}},
        **temel,
    }


ALT_DONEMLER = [("2005-2009", "2005-01-01", "2009-12-31"), ("2010-2014", "2010-01-01", "2014-12-31"),
                ("2015-2019", "2015-01-01", "2019-12-31"), ("2020-2025", "2020-01-01", "2025-12-31")]


def alt_donem_tablosu(gozlem: dict[str, pd.DataFrame], senaryolar: dict) -> str:
    """Her senaryo ve alt dönem için rastgele portföylere göre yüzdelik (6 ay / 12 ay). %90 ve üstü = geçti."""
    from src import dogruluk as dg

    bas = "| Senaryo | " + " | ".join(f"{a} 6 ay | {a} 12 ay" for a, _, _ in ALT_DONEMLER) + " |"
    sat = [bas, "|" + "---|" * (1 + 2 * len(ALT_DONEMLER))]
    for sen, obs in gozlem.items():
        n = min(senaryolar.get(sen, {}).get("pozisyon_sayisi", 5), 10)
        hucre = []
        for _, a, b in ALT_DONEMLER:
            for ufuk in UFUKLAR:
                g = obs[(obs["ufuk"] == ufuk) & (obs["secim_n"] > 0) & (obs["tarih"] >= a) & (obs["tarih"] <= b)]
                r = dg.rastgele_kiyas(dict(zip(g["tarih"], g["secim"])), dict(zip(g["tarih"], g["evren_getiriler"])), n=n)
                hucre.append("–" if not r else f"%{r['yuzdelik']*100:.0f}{' ✅' if r['gecti'] else ''}")
        sat.append(f"| {sen} | " + " | ".join(hucre) + " |")
    return "\n".join(sat)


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
    uyg = None
    try:
        uyg = uygulama_verisi(fiyatlar, endeks.index, kural.get("likidite_ilk", 100), enflasyon=enflasyon)
    except Exception as e:
        print(f"[uyari] uygulama puanı verisi alınamadı: {type(e).__name__}: {e}", file=sys.stderr)
    if uyg is not None:
        try:
            from src import evren as ev_
            uyg["sektor"] = ev_.sektor_haritasi()
        except Exception as e:
            print(f"[uyari] sektör haritası alınamadı: {type(e).__name__}", file=sys.stderr)
    kural = {**kural, "_kur": kur, "_cikislar": dict(CIKISLAR), "_uygulama": uyg}
    senaryolar = senaryolar_(n, uygulama=uyg is not None)

    kilit_t = dg.kilit_tarihi()
    acik = dg.kilit_acik_mi("sinyal_testi")
    if acik:
        dg.kilit_acilisi_kaydet("sinyal_testi")
    gozlem = {}
    ozetler = calistir(fiyatlar, endeks, enflasyon, kural, senaryolar, kilit=kilit_t, gozlem_sakla=gozlem)

    deneme, sr_var = dg.deneme_sayisi(), dg.sharpe_varyansi("6 ay")
    durustluk, gecen = [], []
    for sen, obs in gozlem.items():
        k = kapilar(obs, sen, min(senaryolar[sen].get("pozisyon_sayisi", n), 10), deneme + len(senaryolar), sr_var,
                    kaydet=True)
        durustluk += kapilar_md(sen, k)
        if k["gecti"]:
            gecen.append(sen)

    kilit_md = [dg.kilit_md("sinyal_testi", acik)]
    if acik:
        ac_obs = {}
        ac = calistir(fiyatlar, endeks, enflasyon, kural, senaryolar, gozlem_sakla=ac_obs)
        for sen in senaryolar:
            for ufuk in UFUKLAR:
                o = ac.get((sen, f"{kilit_t.year} ve sonrası (örneklem dışı)", ufuk)) or {}
                if o.get("Seçim gözlemi"):
                    g = ac_obs[sen]
                    g = g[(g["ufuk"] == ufuk) & (g["secim_n"] > 0) & (g["tarih"] >= kilit_t)]
                    r = dg.rastgele_kiyas(dict(zip(g["tarih"], g["secim"])), dict(zip(g["tarih"], g["evren_getiriler"])),
                                          n=min(senaryolar[sen].get("pozisyon_sayisi", n), 10))
                    ry = f", rastgele portföylerin %{r['yuzdelik']*100:.0f}'inden iyi" if r else ""
                    kilit_md.append(f"- {sen}, {ufuk}: seçilen − evren {_yuzde(o['Seçilen - evren (ort.)'])}, "
                                    f"seçilenler reel {_yuzde(o['Seçilenler reel (ort.)'])}{ry} ({o['Hafta']} hafta).")
    elif gecen:
        kilit_md.append(f"- İlk iki kapıdan geçenler: {', '.join(gecen)}. Kilit bir kez açılarak doğrulanmalı.")

    sok = None
    if "Sizin kurallar" in gozlem:
        ort = endeks.rolling(kural.get("ortalama_hafta", 40), min_periods=kural.get("ortalama_hafta", 40)).mean()
        kapi_ma = kapi_serisi(endeks, ort)
        kapi_sok = kapi_serisi(endeks, ort, SOK_KAPISI, kur)
        sok = sok_analizi(gozlem["Sizin kurallar"], kapi_ma, kapi_sok)

    rejimler = {"BIST 100 trendde (40h ort. üstü)": endeks > endeks.rolling(40, min_periods=40).mean()}
    if kur is not None:
        k_ = kur.reindex(endeks.index).ffill()
        rejimler["Kur hızlı yükseliyor (26h +%15)"] = k_.pct_change(26, fill_method=None) > 0.15
    try:
        from src import dagilim_testi as dt_
        from src.birlesik_test import reel_faiz
        _, faiz, tufe_y, *_ = dt_.veri_topla(ayar.get("baslangic", "2000-01-01"), vergi_sonrasi=False)
        rf = reel_faiz(faiz, tufe_y, endeks.index)
        if rf.notna().sum() > 100:
            rejimler["Reel faiz eksi"] = (rf < 0).where(rf.notna(), False)
            f_ = faiz[~faiz.index.duplicated(keep="last")].sort_index().reindex(endeks.index, method="ffill")
            rejimler["Faiz düşüyor/sabit (13h)"] = (f_ <= f_.shift(13)).where(f_.shift(13).notna(), False)
    except Exception as e:
        print(f"[uyari] faiz rejimi alınamadı: {type(e).__name__}: {e}", file=sys.stderr)
    rejim_md = rejim_tablosu(gozlem, senaryolar, rejimler)

    metin = rapor(ozetler, len(fiyatlar), endeks.index[0], endeks.index[-1], n, ayar.get("eski_alim_sayisi"),
                  durustluk=durustluk, kilit=kilit_md, sok=sok, cikan_sayisi=len(CIKISLAR),
                  alt_donem=alt_donem_tablosu(gozlem, senaryolar), rejim=rejim_md)
    yol = KOK / "raporlar" / f"sinyal_testi_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
