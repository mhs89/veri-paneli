"""Geçmiş veri testi (fiyat kuralları).

Kurallar (config/kurallar.yaml -> geri_test):
- Her `donem_hafta` haftada bir sıralama: son 26 haftada BIST 100'ü en çok geçen ve
  40 haftalık ortalamasının üstündeki hisseler; boş yerlere en iyi `pozisyon_sayisi` hisse alınır.
- Piyasa yönü: BIST 100 40 haftalık ortalamasının altındaysa yeni alım yapılmaz
  (`dusus_satisi` açıksa ortalamasının altına düşen pozisyonlar da satılır).
- Zarar durdurma: `stop_yuzde` (varsayılan yok).
- 26. haftada enflasyonun (veya endeksin) gerisindeyse satılır; en fazla 52 hafta tutulur.
- Nakitte bekleyen para `nakit_getiri` serisi kadar kazanır (verilmezse 0).

Bu bir MOMENTUM testidir: temel skor (F/K, PD/DD, kalite) ve kurum hedefleri teste dahil değildir.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Islem:
    kod: str
    giris_tarihi: pd.Timestamp
    giris: float
    adet: float
    cikis_tarihi: pd.Timestamp | None = None
    cikis: float | None = None
    neden: str = ""
    endeks_giris: float = 0.0

    @property
    def getiri(self) -> float | None:
        return None if self.cikis is None else self.cikis / self.giris - 1


@dataclass
class Sonuc:
    ozsermaye: pd.Series
    islemler: list[Islem] = field(default_factory=list)
    kapanis: pd.DataFrame | None = None


BUGUNKU_XU100: set[str] = set()


def simule_et(
    fiyatlar: dict[str, pd.DataFrame],
    endeks: pd.Series,
    kural: dict,
    nakit_getiri: pd.Series | None = None,
    baslangic_sermaye: float = 100_000.0,
    enflasyon: pd.Series | None = None,
    evren_kumesi: set[str] | None = None,
    korunma_getiri: pd.Series | None = None,
    kapi_serisi: pd.Series | None = None,
) -> Sonuc:
    """fiyatlar: kod -> haftalık OHLC (Open, Low, Close, isteğe bağlı Volume). endeks: haftalık kapanış.

    kural["likidite_ilk"]: her alım tarihinde yalnızca O TARİHTEKİ son 26 haftalık işlem hacmine göre
    ilk N hisse aday olur (bugünkü endeks bileşimini geçmişe taşıma yanlılığını azaltır).
    kural["giris"]: "sonraki_acilis" (sinyal Cuma kapanışında, alım bir sonraki haftanın açılışında)
    veya "ayni_kapanis". kural["kayma"]: alım fiyatına eklenen kayma (ör. 0.003).
    evren_kumesi: verilirse yalnızca bu hisseler aday olur (ör. bugünkü BIST 100, karşılaştırma için).
    kapi_serisi: verilirse piyasa kapısı (haftalık True/False) 40 haftalık ortalama yerine bu seriden okunur
    (ör. günlük EMA 20/50 kesişimi, src/ema_kapi_testi.py). kural["kapi_kapaninca_sat"]: kapı kapandığı
    hafta tüm pozisyonlar satılır."""
    n = kural.get("pozisyon_sayisi", 5)
    donem = kural.get("donem_hafta", 4)
    stop = kural.get("stop_yuzde")            # None: zarar durdurma yok
    olcut = kural.get("inceleme_olcutu", "endeks")  # 26. hafta: "enflasyon" veya "endeks"
    dusus_satisi = kural.get("dusus_satisi", True)
    komisyon = kural.get("komisyon", 0.002)
    gg_hafta = kural.get("goreceli_guc_hafta", 26)
    ort_hafta = kural.get("ortalama_hafta", 40)
    inceleme, max_tutma = kural.get("inceleme_hafta", 26), kural.get("max_tutma_hafta", 52)
    likidite_ilk = kural.get("likidite_ilk")
    sonraki_acilis = kural.get("giris", "ayni_kapanis") == "sonraki_acilis"
    kayma = kural.get("kayma", 0.0) or 0.0
    pencereler = [(pd.Timestamp(a), pd.Timestamp(b)) for a, b in (kural.get("koruma_pencereleri") or [])]
    kor_r = korunma_getiri.reindex(endeks.index).fillna(0.0) if korunma_getiri is not None else None
    kar_al = kural.get("kar_al")  # ör. 0.6: haftalık kapanış alışın %60 üstüne çıkınca sat (adil değere ulaşma vekili)
    # Piyasa kapısı (BIST 100 40 haftalık ortalama): "teyit" (varsayılan; düşüşte yeni alım yok), "hemen"
    # (kapıya bakmadan al) veya "kademeli" (düşüşte pozisyonun `kademe_orani` kadarı, kapı açılınca kalanı)
    kapi = kural.get("piyasa_kapisi", "teyit")
    kademe_orani = kural.get("kademe_orani", 0.5)
    kapi_h = (kapi_serisi.reindex(endeks.index).ffill().fillna(False).astype(bool)
              if kapi_serisi is not None else None)
    kapaninca_sat = kural.get("kapi_kapaninca_sat", False)

    islem_bas = pd.Timestamp(kural["islem_baslangic"]) if kural.get("islem_baslangic") else None
    islem_bit = pd.Timestamp(kural["islem_bitis"]) if kural.get("islem_bitis") else None
    tarihler = endeks.index if islem_bit is None else endeks.index[endeks.index <= islem_bit]
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(tarihler)
    acilis = pd.DataFrame({k: v["Open"] for k, v in fiyatlar.items()}).reindex(tarihler)
    dusuk = pd.DataFrame({k: v["Low"] for k, v in fiyatlar.items()}).reindex(tarihler)
    son_bilinen = kapanis.ffill()
    spek_ayar = kural.get("spek_filtre")
    spek = None
    if spek_ayar:
        from src.teknik_filtreler import spekulatif, spekulatif_canli
        if spek_ayar.get("tanim") == "canli":
            spek = spekulatif_canli(kapanis, endeks.reindex(tarihler), spek_ayar.get("max_goreceli_26h", 1.0))
        else:
            spek = spekulatif(kapanis, spek_ayar.get("max_getiri_26h", 1.0), spek_ayar.get("max_oynaklik", 0.70))  # işlem görmeyen hisse son bilinen fiyattan değerlenir
    tepe_ayar = kural.get("tepe_filtre")
    tepe_m = None
    if tepe_ayar:
        from src.teknik_filtreler import tepe
        v_t = pd.DataFrame({k: v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(tarihler)
        tepe_m = tepe(kapanis, v_t, tepe_ayar.get("en_az", 2))
    hacim_ort = None
    if likidite_ilk:
        hacim = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(tarihler)
        hacim_ort = hacim.rolling(26, min_periods=13).mean()
    ort = kapanis.rolling(ort_hafta, min_periods=ort_hafta).mean()
    endeks_ort = endeks.rolling(ort_hafta, min_periods=ort_hafta).mean()
    gg = kapanis.pct_change(gg_hafta, fill_method=None).sub(endeks.pct_change(gg_hafta), axis=0)
    enf = enflasyon.reindex(tarihler).ffill().bfill() if enflasyon is not None else None
    nakit_r = (nakit_getiri.reindex(tarihler).fillna(0.0) if nakit_getiri is not None
               else pd.Series(0.0, index=tarihler))

    nakit = baslangic_sermaye
    acik: dict[str, Islem] = {}
    hafta_no: dict[str, int] = {}
    kapanan: list[Islem] = []
    degerler = []
    bekleyen: list[str] = []
    bekleyen_ek: list[str] = []      # kademeli: kapı açılınca tamamlanacak yarım pozisyonlar
    bekleyen_oran = 1.0
    yarim: set[str] = set()

    def portfoy_degeri(t) -> float:
        return nakit + sum(a.adet * son_bilinen.at[t, k] for k, a in acik.items() if pd.notna(son_bilinen.at[t, k]))

    def al(kod, t, i, fiyat, pay, oran):
        nonlocal nakit
        tutar = min(pay * oran, nakit)
        if tutar <= 0 or len(acik) >= n:
            return False
        nakit -= tutar
        acik[kod] = Islem(kod, t, fiyat, tutar * (1 - komisyon) / fiyat, endeks_giris=endeks.iloc[i])
        hafta_no[kod] = 0
        if oran < 1:
            yarim.add(kod)
        return True

    def tamamla(kod, t, fiyat, pay):
        nonlocal nakit
        isl = acik.get(kod)
        if isl is None:
            yarim.discard(kod)
            return
        mevcut = isl.adet * (son_bilinen.at[t, kod] if pd.notna(son_bilinen.at[t, kod]) else fiyat)
        tutar = min(max(pay - mevcut, 0.0), nakit)
        if tutar > 0:
            ek = tutar * (1 - komisyon) / fiyat
            isl.giris = (isl.giris * isl.adet + fiyat * ek) / (isl.adet + ek)  # ortalama maliyet
            isl.adet += ek
            nakit -= tutar
        yarim.discard(kod)

    def sat(kod, tarih, fiyat, neden):
        nonlocal nakit
        isl = acik.pop(kod)
        hafta_no.pop(kod)
        yarim.discard(kod)
        isl.cikis_tarihi, isl.cikis, isl.neden = tarih, fiyat, neden
        nakit += isl.adet * fiyat * (1 - komisyon)
        kapanan.append(isl)

    for i, t in enumerate(tarihler):
        korumada = any(a <= t <= b for a, b in pencereler)
        nakit *= 1 + (kor_r.iloc[i] if korumada and kor_r is not None else nakit_r.iloc[i])
        if korumada and acik:
            for kod in list(acik):
                c = son_bilinen.at[t, kod]
                sat(kod, t, c if pd.notna(c) else acik[kod].giris, "seçim çevresi koruma")
            bekleyen = []
        if kapi_h is not None:
            yukselis = bool(kapi_h.iloc[i])
        else:
            yukselis = pd.notna(endeks_ort.iloc[i]) and endeks.iloc[i] > endeks_ort.iloc[i]

        # Geçen hafta sinyal verilen alımlar bu haftanın açılışında yapılır
        if bekleyen or bekleyen_ek:
            fiyat_al = {k: acilis.at[t, k] if pd.notna(acilis.at[t, k]) else kapanis.at[t, k]
                        for k in bekleyen + bekleyen_ek}
            fiyat_al = {k: f * (1 + kayma) for k, f in fiyat_al.items() if pd.notna(f)}
            pay = portfoy_degeri(t) / n
            for kod in bekleyen_ek:
                if kod in fiyat_al:
                    tamamla(kod, t, fiyat_al[kod], pay)
            for kod in bekleyen:
                if kod in fiyat_al and not al(kod, t, i, fiyat_al[kod], pay, bekleyen_oran):
                    break
            bekleyen, bekleyen_ek = [], []

        # Açık pozisyon kontrolleri
        for kod in list(acik):
            isl = acik[kod]
            hafta_no[kod] += 1
            c, o, lo = kapanis.at[t, kod], acilis.at[t, kod], dusuk.at[t, kod]
            if pd.isna(c):
                continue
            stop_seviyesi = isl.giris * (1 - stop) if stop else None
            if hafta_no[kod] == inceleme:
                if olcut == "enflasyon" and enf is not None:
                    cita, cita_ad = enf.iloc[i] / enf.at[isl.giris_tarihi], "enflasyon"
                else:
                    cita, cita_ad = endeks.iloc[i] / isl.endeks_giris, "endeks"
            if stop_seviyesi is not None and lo <= stop_seviyesi:
                sat(kod, t, min(o, stop_seviyesi) if pd.notna(o) else stop_seviyesi, "stop")
            elif kar_al and c >= isl.giris * (1 + kar_al):
                sat(kod, t, c, f"kâr hedefi (+%{kar_al*100:.0f})")
            elif hafta_no[kod] >= max_tutma:
                sat(kod, t, c, "süre doldu")
            elif hafta_no[kod] == inceleme and c / isl.giris < cita:
                sat(kod, t, c, f"{inceleme}. hafta {cita_ad} gerisinde")
            elif kapaninca_sat and not yukselis:
                sat(kod, t, c, "piyasa kapısı kapandı")
            elif dusus_satisi and not yukselis and pd.notna(ort.at[t, kod]) and c < ort.at[t, kod]:
                sat(kod, t, c, "piyasa düşüşte, ortalama altı")

        # Yeni alımlar
        alim_izni = yukselis if kapi == "teyit" else True
        oran = 1.0 if (kapi != "kademeli" or yukselis) else kademe_orani
        donem_basi = not korumada and i % donem == 0 and (islem_bas is None or t >= islem_bas)
        ekle = [k for k in acik if k in yarim] if (donem_basi and kapi == "kademeli" and yukselis) else []
        if ekle and sonraki_acilis:
            bekleyen_ek = ekle
        elif ekle:
            pay = portfoy_degeri(t) / n
            for kod in ekle:
                tamamla(kod, t, kapanis.at[t, kod] * (1 + kayma), pay)
        if alim_izni and donem_basi and len(acik) < n:
            uygun = kapanis.loc[t] > ort.loc[t]
            if kural.get("max_ort_uzaklik") is not None:  # "uzaksa bekle": ortalamanın çok üstündeyse alma
                uygun &= kapanis.loc[t] <= ort.loc[t] * (1 + kural["max_ort_uzaklik"])
            if hacim_ort is not None:
                ilk = hacim_ort.loc[t].dropna().nlargest(likidite_ilk).index
                uygun &= uygun.index.isin(ilk)
            if evren_kumesi is not None:
                uygun &= uygun.index.isin(list(evren_kumesi))
            if spek is not None:
                uygun &= ~spek.loc[t].fillna(False).astype(bool)
            if tepe_m is not None:
                uygun &= ~tepe_m.loc[t].reindex(uygun.index).fillna(False).astype(bool)
            adaylar = gg.loc[t][uygun].dropna().sort_values(ascending=False)
            adaylar = [k for k in adaylar.index if k not in acik][: n - len(acik)]
            if adaylar and sonraki_acilis:
                bekleyen, bekleyen_oran = adaylar, oran
            elif adaylar:
                pay = portfoy_degeri(t) / n
                for kod in adaylar:
                    if not al(kod, t, i, kapanis.at[t, kod] * (1 + kayma), pay, oran):
                        break

        pozisyon_degeri = sum(
            a.adet * (son_bilinen.at[t, k] if pd.notna(son_bilinen.at[t, k]) else a.giris) for k, a in acik.items()
        )
        degerler.append(nakit + pozisyon_degeri)

    son = tarihler[-1]
    for kod in list(acik):
        c = son_bilinen.at[son, kod]
        sat(kod, son, c if pd.notna(c) else acik[kod].giris, "test sonu")
    oz = pd.Series(degerler, index=tarihler)
    if islem_bas is not None:
        oz = oz[oz.index >= islem_bas]
    return Sonuc(oz, kapanan, kapanis.loc[tarihler])


def ufuk_analizi(sonuc: Sonuc, enflasyon: pd.Series, ezme_esigi: float = 0.10) -> pd.DataFrame:
    """Her alımın 26 ve 52 hafta sonraki getirisini aynı dönemin enflasyonuyla karşılaştırır.

    Satış kurallarından bağımsızdır: "bulduğumuz hisse 6 ve 12 ayda enflasyonu yendi mi?" sorusunu yanıtlar.
    ezme_esigi: reel getiri bu oranı geçerse "enflasyonu açık farkla yendi" sayılır.
    """
    k = sonuc.kapanis
    enf = enflasyon.reindex(k.index).ffill().bfill()
    satirlar = []
    for hafta, ad in [(26, "6 ay"), (52, "12 ay")]:
        reel = []
        for isl in sonuc.islemler:
            i = k.index.get_loc(isl.giris_tarihi)
            if i + hafta >= len(k.index):
                continue
            t2 = k.index[i + hafta]
            fiyat = k.at[t2, isl.kod]
            if pd.isna(fiyat):
                continue
            nominal = fiyat / isl.giris - 1
            enf_d = enf.at[t2] / enf.at[isl.giris_tarihi] - 1
            reel.append((1 + nominal) / (1 + enf_d) - 1)
        if not reel:
            continue
        reel = pd.Series(reel)
        satirlar.append({
            "Ufuk": ad, "Alım sayısı": len(reel),
            "Enflasyonu yenen": float((reel > 0).mean()),
            f"Açık farkla yenen (reel > %{ezme_esigi*100:.0f})": float((reel > ezme_esigi).mean()),
            "Ortalama reel getiri": float(reel.mean()), "Medyan reel getiri": float(reel.median()),
        })
    return pd.DataFrame(satirlar)


def yillik_getiri(seri: pd.Series) -> float:
    seri = seri.dropna()
    yil = (seri.index[-1] - seri.index[0]).days / 365.25
    return (seri.iloc[-1] / seri.iloc[0]) ** (1 / yil) - 1 if yil > 0 else float("nan")


def en_buyuk_dusus(seri: pd.Series) -> float:
    seri = seri.dropna()
    return float((seri / seri.cummax() - 1).min())


def ozet(sonuc: Sonuc, karsilastirma: dict[str, pd.Series], strateji: str = "Momentum kuralı") -> pd.DataFrame:
    getiriler = [i.getiri for i in sonuc.islemler if i.getiri is not None]
    tutma = [(i.cikis_tarihi - i.giris_tarihi).days / 7 for i in sonuc.islemler]
    satirlar = [{
        "Strateji": strateji,
        "Yıllık getiri": yillik_getiri(sonuc.ozsermaye),
        "Toplam getiri": sonuc.ozsermaye.iloc[-1] / sonuc.ozsermaye.iloc[0] - 1,
        "En büyük düşüş": en_buyuk_dusus(sonuc.ozsermaye),
        "İşlem sayısı": len(getiriler),
        "Kazanan oranı": float(np.mean([g > 0 for g in getiriler])) if getiriler else float("nan"),
        "Ort. tutma (hafta)": float(np.mean(tutma)) if tutma else float("nan"),
    }]
    for ad, seri in karsilastirma.items():
        seri = seri.reindex(sonuc.ozsermaye.index).ffill().dropna()
        if len(seri) < 2:
            continue
        if (seri.index[0] - sonuc.ozsermaye.index[0]).days > 30:
            # Kıyas serisi daha kısa: adil olsun diye stratejiyi de aynı dönem için göster
            ad = f"{ad} ({seri.index[0]:%Y-%m} sonrası)"
            oz = sonuc.ozsermaye.loc[seri.index[0]:]
            satirlar.append({"Strateji": f"{strateji} ({seri.index[0]:%Y-%m} sonrası)",
                             "Yıllık getiri": yillik_getiri(oz), "Toplam getiri": oz.iloc[-1] / oz.iloc[0] - 1,
                             "En büyük düşüş": en_buyuk_dusus(oz)})
        satirlar.append({
            "Strateji": ad, "Yıllık getiri": yillik_getiri(seri),
            "Toplam getiri": seri.iloc[-1] / seri.iloc[0] - 1, "En büyük düşüş": en_buyuk_dusus(seri),
        })
    return pd.DataFrame(satirlar)


# ----------------------------------------------------------------- çalıştırma
def _haftalik(gunluk: pd.DataFrame) -> pd.DataFrame:
    from src.teknik import haftaliga_cevir

    return haftaliga_cevir(gunluk)


def _gunluk_kapanis_haftalik(seri: pd.Series) -> pd.Series:
    return seri.resample("W-FRI").last().dropna()


def veri_hazirla(kural: dict):
    """Evren (BIST 100 bileşenleri), haftalık fiyatlar, endeks, altın ve fon serileri."""
    import sys

    import borsapy as bp

    from src import veri

    periyot = kural.get("periyot", "10y")
    evren = []
    try:
        evren = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XU100")).components]
    except Exception as e:
        print(f"[uyari] evren alınamadı: {e}", file=sys.stderr)
    global BUGUNKU_XU100
    try:
        BUGUNKU_XU100 = {c["symbol"] for c in bp.Index("XU100").components}
    except Exception as e:
        print(f"[uyari] BIST 100 bileşenleri: {e}", file=sys.stderr)
    if not evren and BUGUNKU_XU100:
        evren = sorted(BUGUNKU_XU100)
    if not evren:
        from src.tarama import takip_listesi
        evren = takip_listesi()

    fiyatlar = {}
    for kod in evren:
        try:
            g = veri.fiyat_gecmisi(kod, periyot)
            if len(g) > 200:
                fiyatlar[kod] = _haftalik(g)
        except Exception as e:
            print(f"[uyari] {kod} fiyat: {e}", file=sys.stderr)

    endeks = _haftalik(veri.endeks_gecmisi("XU100", periyot))["Close"]

    karsilastirma = {"BIST 100": endeks}
    try:
        # FX.history "10y" desteklemiyor (1 aya düşüyor); başlangıç tarihi endeksten verilir
        altin = bp.FX("gram-altin").history(start=endeks.index[0].strftime("%Y-%m-%d"))
        altin.index = pd.to_datetime(altin.index).tz_localize(None)
        karsilastirma["Gram altın"] = _gunluk_kapanis_haftalik(altin["Close"])
    except Exception as e:
        print(f"[uyari] altın: {e}", file=sys.stderr)

    nakit_getiri = None
    if kural.get("nakit_fon_kodu"):
        from src import katilim_fonu
        kod, fon = katilim_fonu.seri(kural["nakit_fon_kodu"], endeks.index[0].strftime("%Y-%m-%d"))
        if fon is not None:
            fon_h = _gunluk_kapanis_haftalik(fon)
            karsilastirma[f"Katılım fonu ({kod})"] = fon_h
            # Fonun geçmişi başlamadan önceki haftalarda nakit getiri kazanmaz (0)
            nakit_getiri = fon_h.reindex(endeks.index).ffill().pct_change().fillna(0.0)
            kural["_fon_kullanilan"] = f"{kod} ({fon.index[0]:%m.%Y}'den beri)"
    enflasyon = None
    try:
        tufe = bp.Inflation().tufe(start=endeks.index[0].strftime("%Y-%m-%d"))
        tufe.index = pd.to_datetime(tufe.index).tz_localize(None)
        aylik = tufe["MonthlyInflation"].sort_index() / 100
        endeks_tufe = (1 + aylik).cumprod()
        enflasyon = endeks_tufe.resample("W-FRI").last().ffill()
        karsilastirma["Enflasyon (TÜFE)"] = enflasyon
    except Exception as e:
        print(f"[uyari] enflasyon: {e}", file=sys.stderr)
    return fiyatlar, endeks, karsilastirma, nakit_getiri, enflasyon


def _yuzde_tablo(t: pd.DataFrame) -> pd.DataFrame:
    t = t.copy()
    for k in t.columns:
        if k in ("Strateji", "Ufuk", "Senaryo"):
            continue
        if k in ("İşlem sayısı", "Ort. tutma (hafta)", "Alım sayısı"):
            t[k] = t[k].map(lambda v: f"{v:.0f}" if pd.notna(v) else "–")
        elif "oranı" in k or "yenen" in k.lower():
            t[k] = t[k].map(lambda v: f"%{v*100:.0f}" if pd.notna(v) else "–")
        else:
            t[k] = t[k].map(lambda v: f"{v:+.0%}" if pd.notna(v) else "–")
    return t


def rapor(sonuc: Sonuc, tablo: pd.DataFrame, kural: dict, evren_sayisi: int,
          ufuk: pd.DataFrame | None = None, senaryolar: pd.DataFrame | None = None,
          orneklem_disi: pd.DataFrame | None = None) -> str:
    t = _yuzde_tablo(tablo)
    ufuk_md = (_yuzde_tablo(ufuk).to_markdown(index=False) if ufuk is not None and len(ufuk)
               else "Enflasyon verisi alınamadı.")
    senaryo_md = (_yuzde_tablo(senaryolar).to_markdown(index=False) if senaryolar is not None and len(senaryolar)
                  else "")
    oos_md = ""
    if orneklem_disi is not None and len(orneklem_disi):
        oos_md = ("## Örneklem dışı kontrol (referans döneminden sonrası)\n\n"
                  "Kurallar yukarıdaki referans dönemine bakılarak değerlendirildi. Aşağıdaki dönem o kararlarda "
                  "kullanılmadı; kuralın yeni veride de işleyip işlemediğini gösterir. Süre kısa olduğu için "
                  "yıllık getiri yanıltıcı olabilir, toplam getiriye bakın.\n\n"
                  + _yuzde_tablo(orneklem_disi).to_markdown(index=False))
    stop = kural.get("stop_yuzde")
    stop_metni = f"Zarar durdurma: alışın %{stop*100:.0f} altı." if stop else "Zarar durdurma yok (kullanıcı kararı)."
    olcut = "enflasyonun" if kural.get("inceleme_olcutu") == "enflasyon" else "endeksin"
    if kural.get("likidite_ilk"):
        evren_metni = (f"Evren: {kural.get('evren_endeks', 'XU100')} ({evren_sayisi} hisse); her alım tarihinde "
                       f"o tarihteki işlem hacmine göre en likit {kural['likidite_ilk']} hisse.")
    else:
        evren_metni = f"Evren: bugünkü {kural.get('evren_endeks', 'XU100')} hisseleri ({evren_sayisi} hisse)."
    giris_metni = ("Sinyal Cuma kapanışında, alım bir sonraki haftanın açılışında"
                   if kural.get("giris") == "sonraki_acilis" else "Alım sinyal haftasının kapanışında")
    giris_metni += f"; alımda %{(kural.get('kayma') or 0)*100:.1f} kayma."

    nedenler = pd.Series([i.neden for i in sonuc.islemler]).value_counts()
    islemler = pd.DataFrame([{
        "Hisse": i.kod, "Alış": i.giris_tarihi.date(), "Satış": i.cikis_tarihi.date(),
        "Getiri": f"{i.getiri:+.0%}", "Neden": i.neden,
    } for i in sorted(sonuc.islemler, key=lambda x: x.giris_tarihi)[-25:]])
    bas, son = sonuc.ozsermaye.index[0].date(), sonuc.ozsermaye.index[-1].date()
    fon_notu = (f"Nakitte bekleyen para katılım para piyasası fonu getirisi kazanır: {kural['_fon_kullanilan']}."
                if kural.get("_fon_kullanilan") else
                "**Nakitte bekleyen para getiri kazanmıyor** (katılım fonu verisi alınamadı), bu yüzden sonuç olduğundan kötü görünebilir."
                if kural.get("nakit_fon_kodu") else
                "**Nakitte bekleyen para getiri kazanmıyor** (katılım fonu kodu girilmedi), bu yüzden sonuç olduğundan kötü görünebilir.")
    return f"""# Geçmiş veri testi – {son}

Referans dönemi: {bas} – {son}. {evren_metni}
Bilgi amaçlıdır, yatırım tavsiyesi değildir. Geçmiş sonuçlar geleceği garanti etmez.

**Önemli notlar:**
1. Bu test **momentum kuralını** (endeksi en çok geçen, trendi yukarı hisseler) ölçer. Haftalık taramadaki
   temel skor (değerleme, kalite, bilanço) **henüz geçmiş veriyle test edilmedi**.
2. Bugünkü bir endeksin hisseleriyle geçmişi test etmek, sonradan yükselip endekse girenleri baştan seçtirir ve
   sonucu şişirir. Bunu azaltmak için her alım tarihinde yalnızca **o tarihteki** işlem hacmine göre en likit
   hisseler aday olur. Borsadan tamamen çıkan (batan) şirketler veride olmadığı için yanlılık tam sıfırlanmaz.
   "Eski yöntem" satırı, bugünkü BIST 100 ile yapılan eski testin ne kadar iyimser olduğunu gösterir.
3. **Momentum kuralı tek başına rastgele seçimden iyi değil** (filtre testi raporu). "Spekülatifler hariç"
   satırları iyi görünse de filtre sonuçlar görüldükten sonra seçildi ve sinyal sayısı az; kanıt sayılmamalı.
   Asıl kontrol, kuralın hiç görmediği 2026 dönemidir (örneklem dışı tablo).

## Ana soru: bulduğumuz hisseler 6 ve 12 ayda enflasyonu yendi mi?

Her alım sinyalinden 26 ve 52 hafta sonraki fiyat, aynı dönemin TÜFE'siyle karşılaştırıldı (satış kurallarından bağımsız).

{ufuk_md}

## Portföy sonucu

{t.to_markdown(index=False)}

## Farklı ayarlarla aynı test

{senaryo_md}

{oos_md}

## Test edilen kurallar

- Her {kural.get('donem_hafta', 4)} haftada bir: son 26 haftada BIST 100'ü en çok geçen ve 40 haftalık ortalamasının üstündeki hisselerden en iyi {kural.get('pozisyon_sayisi', 5)} tanesi (eşit ağırlık).
- BIST 100 40 haftalık ortalamasının altındaysa yeni alım yok{"; ortalamasının altına düşen pozisyonlar satılır" if kural.get("dusus_satisi", True) else " (eldeki pozisyonlar bu yüzden satılmaz)"}.
- {stop_metni} 26. haftada {olcut} gerisindeyse satış; en fazla 52 hafta.
- {giris_metni} Alım ve satışta %{kural.get('komisyon', 0.002)*100:.1f} komisyon.
- {fon_notu}

## Sınırlar

- **Hayatta kalma yanılgısı:** Borsadan tamamen çıkan (batan, birleşen) şirketler veride yok. Bu, sonucu bir miktar iyi gösterebilir.
- **Temel veri ve kurum hedefleri** bu testte yok; yalnızca fiyat kuralları test edildi.
- Temettüler dahil değil (hisse ve BIST 100 için aynı ölçüde eksik).

## Satış nedenleri

{nedenler.rename_axis('Neden').reset_index(name='Adet').to_markdown(index=False)}

## Son 25 işlem

{islemler.to_markdown(index=False) if len(islemler) else 'İşlem yok.'}
"""


TEPE = {"tepe_filtre": {"en_az": 2}}


def tepe_karari(d6: pd.DataFrame, taban: pd.Series, tepe_s: pd.Series) -> str:
    """Tepe filtresi işe yarıyor mu? Ölçüt test öncesinde belirlendi: spekülatifler hariç kurala eklendiğinde
    yıllık getiriden en fazla 1 puan kaybetmemeli, en büyük düşüşü 0,5 puandan fazla kötüleştirmemeli ve sonucun
    farklı olduğu 6 aylık dönemlerin en az yarısında daha iyi olmalı."""
    from src.teknik_filtreler import TEPE_OLCUTLERI

    dg = yillik_getiri(tepe_s) - yillik_getiri(taban)
    dd = en_buyuk_dusus(tepe_s) - en_buyuk_dusus(taban)

    a = pd.to_numeric(d6["Spekülatifler ve tepe hariç"], errors="coerce")
    b = pd.to_numeric(d6["Spekülatifler hariç"], errors="coerce")
    fark = (a - b).dropna()
    fark = fark[fark.abs() >= 0.005]
    iyi, kotu = int((fark > 0).sum()), int((fark < 0).sum())
    ise_yarar = dg >= -0.01 and dd >= -0.005 and iyi >= kotu and iyi + kotu > 0
    olcut = "\n".join(f"- {v}" for v in TEPE_OLCUTLERI.values())
    return (f"\n## Tepeden alım filtresi\n\nBir hisse şu dört ölçütten en az ikisini sağlıyorsa \"tepede\" sayılıp "
            f"alınmadı:\n\n{olcut}\n\n"
            f"Spekülatifler hariç kurala eklendiğinde (2020-2025): yıllık getiri farkı {dg*100:+.1f} puan, "
            f"en büyük düşüş farkı {dd*100:+.1f} puan; sonucun farklı olduğu {iyi + kotu} altı aylık dönemin "
            f"{iyi}'inde daha iyi. **Sonuç: {'işe yarıyor' if ise_yarar else 'işe yaramıyor'}** (ölçüt test öncesinde "
            f"belirlendi: getiriden en fazla 1 puan kayıp, düşüşte en fazla 0,5 puan kötüleşme, farklı dönemlerin "
            f"en az yarısında daha iyi). Canlı kurala eklemek ayrı bir karardır.\n")


def main() -> int:
    from datetime import date
    from pathlib import Path

    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    fiyatlar, endeks, karsilastirma, nakit, enflasyon = veri_hazirla(kural)
    sonuc = simule_et(fiyatlar, endeks, kural, nakit_getiri=nakit, enflasyon=enflasyon)
    tablo = ozet(sonuc, karsilastirma)
    ufuk = ufuk_analizi(sonuc, enflasyon, kural.get("ezme_esigi", 0.10)) if enflasyon is not None else None

    senaryo_satirlari = []
    for ad, degisiklik in kural.get("senaryolar", {}).items():
        k2 = {**kural, **(degisiklik or {})}
        kume = BUGUNKU_XU100 if k2.get("sadece_bugunku_xu100") and BUGUNKU_XU100 else None
        s2 = simule_et(fiyatlar, endeks, k2, nakit_getiri=nakit, enflasyon=enflasyon, evren_kumesi=kume)
        satir = ozet(s2, {}).iloc[0].to_dict()
        satir["Strateji"] = ad
        if enflasyon is not None:
            u = ufuk_analizi(s2, enflasyon, k2.get("ezme_esigi", 0.10))
            for _, r in u.iterrows():
                satir[f"Enflasyonu yenen ({r['Ufuk']})"] = r["Enflasyonu yenen"]
        senaryo_satirlari.append(satir)
    # Seçim çevresinde koruma: önceden bilinen seçimlerden 30 gün önce çık, 30 gün sonra dön
    from src import siyasi_takvim
    pencereler = siyasi_takvim.koruma_pencereleri(30, 30)
    altin_r = karsilastirma["Gram altın"].reindex(endeks.index).ffill().pct_change() if "Gram altın" in karsilastirma else None
    spek = {"spek_filtre": {"max_getiri_26h": 1.0, "max_oynaklik": 0.70}}
    for ad, ek, kor in [("Spekülatifler hariç + seçim çevresinde nakit (±30 gün)", {**spek, "koruma_pencereleri": pencereler}, None),
                        ("Spekülatifler hariç + seçim çevresinde altın (±30 gün)", {**spek, "koruma_pencereleri": pencereler}, altin_r)]:
        k2 = {**kural, **ek}
        s2 = simule_et(fiyatlar, endeks, k2, nakit_getiri=nakit, enflasyon=enflasyon, korunma_getiri=kor)
        satir = ozet(s2, {}).iloc[0].to_dict()
        satir["Strateji"] = ad
        if enflasyon is not None:
            for _, r in ufuk_analizi(s2, enflasyon, k2.get("ezme_esigi", 0.10)).iterrows():
                satir[f"Enflasyonu yenen ({r['Ufuk']})"] = r["Enflasyonu yenen"]
        senaryo_satirlari.append(satir)
    senaryolar = pd.DataFrame(senaryo_satirlari) if senaryo_satirlari else None

    # Olayların etkisi: BIST 100, gram altın ve stratejinin (spekülatifler hariç) seyri
    s_spek = simule_et(fiyatlar, endeks, {**kural, **spek}, nakit_getiri=nakit, enflasyon=enflasyon)
    s_tepe = simule_et(fiyatlar, endeks, {**kural, **spek, **TEPE}, nakit_getiri=nakit, enflasyon=enflasyon)
    seriler = {"BIST 100": endeks, "Strateji": s_spek.ozsermaye}
    if "Gram altın" in karsilastirma:
        seriler["Gram altın"] = karsilastirma["Gram altın"]
    olay_tablosu = siyasi_takvim.etki_tablosu(seriler, bitis=pd.Timestamp(kural["islem_bitis"]) if kural.get("islem_bitis") else None)

    # Örneklem dışı kontrol: kurallar 2020-2025 ile seçildi; sonraki dönem (2026) ayrıca, kuralı değiştirmeden
    oos = None
    if kural.get("islem_bitis"):
        oos_bas = (pd.Timestamp(kural["islem_bitis"]) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        satirlar = []
        for ad, degisiklik in [("Sizin kurallar (stopsuz)", {}),
                               ("Spekülatifler hariç", {"spek_filtre": {"max_getiri_26h": 1.0, "max_oynaklik": 0.70}}),
                               ("Spekülatifler ve tepe hariç", {**spek, **TEPE})]:
            k3 = {**kural, **degisiklik, "islem_baslangic": oos_bas, "islem_bitis": None}
            s3 = simule_et(fiyatlar, endeks, k3, nakit_getiri=nakit, enflasyon=enflasyon)
            if ad == "Spekülatifler hariç":
                s3_spek = s3
            if len(s3.ozsermaye) > 2:
                satir = ozet(s3, {}).iloc[0].to_dict()
                satir["Strateji"] = ad
                satirlar.append(satir)
        if satirlar:
            s3k = ozet(s3_spek, karsilastirma, strateji="Spekülatifler hariç").iloc[1:]
            oos = pd.concat([pd.DataFrame(satirlar), s3k], ignore_index=True)
    metin = rapor(sonuc, tablo, kural, len(fiyatlar), ufuk, senaryolar, oos)
    if len(olay_tablosu):
        t = olay_tablosu.copy()
        for c in t.columns:
            if "→" in c:
                t[c] = t[c].map(lambda v: f"%{v*100:+.0f}" if v is not None and pd.notna(v) else "–")
        metin += ("\n## Seçim ve kriz dönemleri\n\n"
                  "Olaydan 1 ay önce → olay günü ve olaydan sonraki 1 ve 3 ay. \"Strateji\": spekülatifler hariç momentum. "
                  "Krizler önceden bilinemez; seçimler bilinir, bu yüzden yalnızca seçimler için \"önceden çık\" "
                  "senaryosu yukarıdaki tabloda test edildi.\n\n" + t.to_markdown(index=False) + "\n")
    # Her 6 aylık dönem ayrı: kural tutarlı mı, yoksa birkaç iyi dönemin ortalaması mı?
    try:
        from src.dagilim_testi import donemler
        seriler6 = {"Sizin kurallar": sonuc.ozsermaye, "Spekülatifler hariç": s_spek.ozsermaye,
                    "Spekülatifler ve tepe hariç": s_tepe.ozsermaye, "BIST 100": endeks}
        for ad, ser in karsilastirma.items():
            if ad.startswith("Katılım fonu") or ad == "Gram altın":
                seriler6[ad] = ser
        d6 = donemler(seriler6, enflasyon, sonuc.ozsermaye.index[0], sonuc.ozsermaye.index[-1])
        yenen = {ad: int(((d6[ad] > d6["TÜFE"]) & d6[ad].notna() & d6["TÜFE"].notna()).sum())
                 for ad in ("Sizin kurallar", "Spekülatifler hariç", "Spekülatifler ve tepe hariç", "BIST 100")
                 if "TÜFE" in d6}
        tepe_md = tepe_karari(d6, s_spek.ozsermaye, s_tepe.ozsermaye)
        for c in d6.columns:
            if c != "Dönem":
                d6[c] = d6[c].map(lambda v: f"%{v*100:+.0f}" if v is not None and pd.notna(v) else "–")
        metin += ("\n## Her 6 aylık dönem (2020-2025)\n\n" + d6.to_markdown(index=False) + "\n\n"
                  + "; ".join(f"{ad}: {n}/{len(d6)} dönemde enflasyonu yendi" for ad, n in yenen.items()) + ".\n"
                  + tepe_md)
    except Exception as e:
        print(f"[uyari] 6 aylık dönem tablosu: {e}", file=sys.stderr)
    cikti = Path(__file__).resolve().parent.parent / "raporlar" / f"geri_test_{date.today().isoformat()}.md"
    cikti.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
