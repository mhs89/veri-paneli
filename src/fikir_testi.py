"""Yeni fikirlerin geçmiş testi (8 Ara 2026, kullanıcı isteği). Kurallar sonuca bakılmadan önce sabitlendi.

 1. Evren: aynı kural (spekülatifler hariç momentum) BIST 30, BIST 100 ve Yıldız Pazar hisseleriyle ayrı ayrı;
    ayrıca üç endeksin kendisi.
 2. Döviz geliri / ihracatçılar: şirket bazında yurt dışı satış payı geçmişi elde yok; vekil olarak ihracatı yüksek
    sektör endeksleri (metal ana, metal eşya-makine, kimya-petrol-plastik, tekstil) eşit ağırlık.
 3. Temettü: son 12 ayda dağıtılan temettünün fiyata oranı en yüksek 10 likit hisse (6 ayda bir).
 3b. Geri alım: son 6 ayda KAP'ta pay geri alımı bildiren likit hisseler (en fazla 10, momentumu en yüksekler).
 4. Düşük oynaklık: son 26 haftada oynaklığı en düşük 10 likit hisse (6 ayda bir).
 5. Reel faiz rejimi: politika faizi − yıllık TÜFE < 0 ise %100 hisse; > 0 ve 3 ayda yükselmişse %30 hisse + %70 fon;
    diğer durumda %60 hisse + %40 fon (haftalık karar, ertesi hafta uygulanır).
 6. Yabancı payı değişimi: ücretsiz geçmiş veri yok, test edilemedi.
 7. Sektör rotasyonu: 6 ayda bir, son 26 haftada en çok yükselen 3 sektör endeksi eşit ağırlık.
 8. Sabit dağılım: %60 hisse (BIST 100), %20 gram altın, %20 katılım fonu; yılda bir (Ocak) yeniden dengeleme.

Ölçüt (önceden): 6 aylık dönemlerin en az %60'ında enflasyonu reel %5+ farkla, takvim yıllarının en az %60'ında reel
%10+ farkla yenmeli; yıllık getiride BIST 100'ü geçmeli; 2026'da BIST 100'ün gerisinde kalmamalı. Hisse seçen
fikirler ayrıca rastgele seçilmiş 10 hisselik portföylerin en az %90'ından iyi olmalı (çoklu deneme koruması).

    python -m src.fikir_testi -> raporlar/fikir_testi_<tarih>.md
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
REFERANS = (pd.Timestamp("2020-01-01"), pd.Timestamp("2025-12-31"))
MALIYET = 0.004            # yeniden dengelemede değişen payın gidiş-dönüş maliyeti
IHRACATCI = {"XMANA": "Metal ana", "XMESY": "Metal eşya, makine", "XKMYA": "Kimya, petrol, plastik", "XTEKS": "Tekstil"}
ESIK_6AY, ESIK_12AY, ORAN = 0.05, 0.10, 0.60
EKSIK: list[str] = []


# ----------------------------------------------------------------- portföy yardımcıları
def dengeleme_tarihleri(idx: pd.DatetimeIndex, bas: pd.Timestamp) -> list[pd.Timestamp]:
    """Her Ocak ve Temmuz'un ilk haftası."""
    t = idx[idx >= bas]
    ay = pd.Series(t.month, index=t)
    yil = pd.Series(t.year, index=t)
    ilk = ~(pd.Series(list(zip(yil, ay)), index=t).duplicated())
    return [d for d in t[ilk.values] if d.month in (1, 7)]


def agirlik_tablosu(idx: pd.DatetimeIndex, secimler: dict[pd.Timestamp, list[str]], kolonlar) -> pd.DataFrame:
    w = pd.DataFrame(np.nan, index=idx, columns=list(kolonlar))
    for t, kodlar in secimler.items():
        w.loc[t] = 0.0
        if kodlar:
            w.loc[t, kodlar] = 1.0 / len(kodlar)
    return w.ffill().fillna(0.0)


def deger(w: pd.DataFrame, getiri: pd.DataFrame, nakit: pd.Series | None = None) -> pd.Series:
    """Haftalık. w: o hafta sonunda karar verilen ağırlık, ertesi hafta uygulanır. Boş kalan pay nakitte (fon)."""
    w = w.shift(1).reindex(getiri.index).fillna(0.0)
    g = getiri.reindex(columns=w.columns).fillna(0.0)
    r = (w * g).sum(axis=1)
    if nakit is not None:
        r = r + (1 - w.sum(axis=1)).clip(lower=0) * nakit.reindex(getiri.index).fillna(0.0)
    r = r - w.diff().abs().sum(axis=1).fillna(0.0) * MALIYET / 2
    return (1 + r).cumprod()


def likit(kapanis: pd.DataFrame, hacim: pd.DataFrame, t: pd.Timestamp, n: int = 100) -> list[str]:
    tutar = (kapanis * hacim).rolling(26, min_periods=13).mean().loc[t].dropna()
    return list(tutar.nlargest(n).index)


# ----------------------------------------------------------------- seçim kuralları
def sec_dusuk_oynaklik(kapanis, hacim, t, n=10):
    evren = likit(kapanis, hacim, t)
    oyn = kapanis[evren].pct_change(fill_method=None).loc[:t].tail(26).std()
    return list(oyn.dropna().nsmallest(n).index)


def sec_temettu(kapanis, hacim, t, temettu: dict[str, pd.Series], n=10):
    evren = likit(kapanis, hacim, t)
    verim = {}
    for k in evren:
        d = temettu.get(k)
        if d is None or not len(d):
            continue
        son12 = d[(d.index <= t) & (d.index > t - pd.Timedelta(days=365))].sum()
        f = kapanis.at[t, k]
        if son12 > 0 and pd.notna(f) and f > 0:
            verim[k] = son12 / f
    return sorted(verim, key=verim.get, reverse=True)[:n]


def sec_geri_alim(kapanis, hacim, t, geri_alim: dict[str, list], endeks: pd.Series, n=10):
    evren = likit(kapanis, hacim, t)
    olan = [k for k in evren if any(t - pd.Timedelta(days=182) < pd.Timestamp(x) <= t for x in geri_alim.get(k, []))]
    gg = (kapanis[olan].pct_change(26, fill_method=None).loc[t] - endeks.pct_change(26).loc[t]) if olan else pd.Series(dtype=float)
    return list(gg.dropna().sort_values(ascending=False).index[:n])


def sec_rastgele(kapanis, hacim, t, rng, n=10):
    evren = likit(kapanis, hacim, t)
    return list(rng.choice(evren, size=min(n, len(evren)), replace=False)) if evren else []


def reel_faiz_agirligi(idx, faiz: pd.Series | None, tufe_yillik: pd.Series | None) -> pd.DataFrame:
    w = pd.DataFrame({"hisse": 0.6, "fon": 0.4}, index=idx)
    if faiz is None or tufe_yillik is None:
        return w
    f = faiz.copy()
    if f.median() > 1:
        f = f / 100
    f = f[~f.index.duplicated(keep="last")].reindex(idx, method="ffill")
    tu = tufe_yillik[~tufe_yillik.index.duplicated(keep="last")]
    tu = tu.reindex(idx, method="ffill").shift(4)          # TÜFE ay sonundan ~3 hafta sonra açıklanır
    reel = f - tu
    eksi = reel < 0
    sikilasiyor = (reel > 0) & (reel > reel.shift(13))
    w.loc[eksi, ["hisse", "fon"]] = [1.0, 0.0]
    w.loc[sikilasiyor, ["hisse", "fon"]] = [0.3, 0.7]
    return w


def sabit_dagilim(idx, bas) -> pd.DataFrame:
    """%60/%20/%20, yalnızca her Ocak'ın ilk haftasında hedefe döner; arada ağırlıklar fiyatla kayar."""
    return pd.DataFrame({"hisse": 0.6, "altin": 0.2, "fon": 0.2}, index=idx)


def deger_yillik_dengeleme(getiri: pd.DataFrame, hedef: dict[str, float]) -> pd.Series:
    v, pay, sonuc, son_yil = 1.0, dict(hedef), [], None
    for t, r in getiri.iterrows():
        if son_yil is not None and t.year != son_yil:
            degisim = sum(abs(pay[k] - hedef[k] * v) for k in hedef) / max(v, 1e-12)
            pay = {k: hedef[k] * v * (1 - degisim * MALIYET / 2) for k in hedef}
        son_yil = t.year
        pay = {k: pay[k] * (1 + (r.get(k) if pd.notna(r.get(k)) else 0.0)) for k in pay}
        v = sum(pay.values())
        sonuc.append(v)
    return pd.Series(sonuc, index=getiri.index)


# ----------------------------------------------------------------- değerlendirme
def degerlendir(ad: str, s: pd.Series, bist: pd.Series, tufe: pd.Series | None, bas, bit,
                yuzdelik: float | None = None) -> dict:
    s = s[(s.index >= bas) & (s.index <= bit)].dropna()
    b = bist[(bist.index >= bas) & (bist.index <= bit)].dropna()
    if len(s) < 10:
        return {"Fikir": ad}
    yil = (s.index[-1] - s.index[0]).days / 365.25
    ys = (s.iloc[-1] / s.iloc[0]) ** (1 / yil) - 1
    yb = (b.iloc[-1] / b.iloc[0]) ** (1 / yil) - 1 if len(b) > 2 else None
    r6, r12 = [], []
    if tufe is not None:
        tu = tufe.reindex(s.index, method="ffill")
        t = pd.Timestamp(bas.year, 1 if bas.month <= 6 else 7, 1)
        while t + pd.DateOffset(months=6) <= bit + pd.Timedelta(days=1):
            t2 = t + pd.DateOffset(months=6)
            a, c = s[s.index < t], s[s.index < t2]
            ta, tc = tu[tu.index < t], tu[tu.index < t2]
            if len(a) and len(c) and len(ta.dropna()) and len(tc.dropna()):
                r6.append((c.iloc[-1] / a.iloc[-1]) / (tc.dropna().iloc[-1] / ta.dropna().iloc[-1]) - 1)
            t = t2
        for y in range(bas.year, bit.year + 1):
            a, c = s[s.index < pd.Timestamp(y, 1, 1)], s[s.index < pd.Timestamp(y + 1, 1, 1)]
            ta, tc = tu[tu.index < pd.Timestamp(y, 1, 1)].dropna(), tu[tu.index < pd.Timestamp(y + 1, 1, 1)].dropna()
            if len(a) and len(c) and len(ta) and len(tc) and c.index[-1] >= pd.Timestamp(y, 12, 15):
                r12.append((c.iloc[-1] / a.iloc[-1]) / (tc.iloc[-1] / ta.iloc[-1]) - 1)
    o6 = float(np.mean([x >= ESIK_6AY for x in r6])) if r6 else None
    o12 = float(np.mean([x >= ESIK_12AY for x in r12])) if r12 else None
    return {"Fikir": ad, "Yıllık getiri": ys, "BIST 100 yıllık": yb,
            "En büyük düşüş": float((s / s.cummax() - 1).min()),
            "6 ayda enflasyonu %5+ yendiği dönem": o6, "12 ayda enflasyonu %10+ yendiği yıl": o12,
            "Rastgele portföylere göre yüzdelik": yuzdelik}


def gecti_mi(r_ref: dict, r_oos: dict, kilitli: bool = False) -> str:
    if r_ref.get("Yıllık getiri") is None:
        return "veri yok"
    kos = [(r_ref.get("6 ayda enflasyonu %5+ yendiği dönem") or 0) >= ORAN,
           (r_ref.get("12 ayda enflasyonu %10+ yendiği yıl") or 0) >= ORAN,
           r_ref["Yıllık getiri"] > (r_ref.get("BIST 100 yıllık") or 0)]
    if r_ref.get("Rastgele portföylere göre yüzdelik") is not None:
        kos.append(r_ref["Rastgele portföylere göre yüzdelik"] >= 0.90)
    oos_ok = (r_oos.get("Yıllık getiri") is None or r_oos.get("BIST 100 yıllık") is None
              or r_oos["Yıllık getiri"] >= r_oos["BIST 100 yıllık"])
    if all(kos) and kilitli:
        return "geliştirme döneminde geçti (kilitli dönem açılmadı)"
    if all(kos) and oos_ok:
        return "GEÇTİ"
    if all(kos):
        return "2020-2025'te geçti, 2026'da tutmadı"
    return "geçmedi"


# ----------------------------------------------------------------- veri
def _endeks_haftalik(kod: str) -> pd.Series | None:
    from src import veri
    from src.geri_test import _haftalik
    hata = None
    for periyot in ("10y", "max", "5y", "3y", "2y"):     # sektör endekslerinde uzun dönem her zaman gelmiyor
        try:
            s = _haftalik(veri.endeks_gecmisi(kod, periyot))["Close"].dropna()
            if len(s) > 50:
                if periyot != "10y":
                    print(f"[bilgi] {kod}: {periyot} ile alındı, {s.index[0]:%m.%Y}'den beri", file=sys.stderr)
                return s
        except Exception as e:
            hata = e
    print(f"[uyari] {kod}: {hata}", file=sys.stderr)
    return None


def _temettuler(kodlar) -> dict[str, pd.Series]:
    import borsapy as bp
    from concurrent.futures import ThreadPoolExecutor

    def tek(k):
        try:
            d = bp.Ticker(k).dividends
            if d is None or d.empty or "Amount" not in d:
                return k, None
            s = pd.to_numeric(d["Amount"], errors="coerce").dropna()
            s.index = pd.to_datetime(s.index).tz_localize(None)
            return k, s[~s.index.duplicated()].sort_index()
        except Exception:
            return k, None
    with ThreadPoolExecutor(max_workers=8) as h:
        return {k: s for k, s in h.map(tek, kodlar) if s is not None}


def main() -> int:
    from src import dagilim_testi as dt
    from src import evren as ev
    from src.geri_test import simule_et, veri_hazirla
    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    fiyatlar, endeks, karsilastirma, nakit, enflasyon = veri_hazirla(kural)
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()})
    hacim = pd.DataFrame({k: v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(columns=kapanis.columns)
    getiri = kapanis.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(-0.6, 1.5)
    idx = endeks.index
    nakit_r = nakit if nakit is not None else pd.Series(0.0, index=idx)
    tarihler = dengeleme_tarihleri(idx, REFERANS[0] - pd.Timedelta(days=7))
    seriler: dict[str, pd.Series] = {}
    yuzdelik: dict[str, float] = {}

    # 1. Evren karşılaştırması
    spek = {"spek_filtre": {"max_getiri_26h": 1.0, "max_oynaklik": 0.70}}
    for kod, ad in (("XU030", "BIST 30"), ("XU100", "BIST 100"), ("XYLDZ", "Yıldız Pazar")):
        uyeler = ev.endeks_uyeleri(kod)
        print(f"[bilgi] {ad} bugünkü üye: {len(uyeler)}, fiyatı olan: {len(uyeler & set(fiyatlar))}", file=sys.stderr)
        if uyeler:
            s = simule_et(fiyatlar, endeks, {**kural, **spek, "islem_bitis": None}, nakit_getiri=nakit,
                          enflasyon=enflasyon, evren_kumesi=uyeler)
            seriler[f"1. Momentum (spek. hariç), evren {ad}"] = s.ozsermaye
        e = _endeks_haftalik(kod)
        if e is not None and kod != "XU100":
            seriler[f"1. Endeksin kendisi: {ad}"] = e

    # 2. İhracatçı sektörler (vekil)
    sek = {k: _endeks_haftalik(k) for k in ev.SEKTOR_ENDEKSLERI}
    sek = {k: v for k, v in sek.items() if v is not None and len(v.dropna()) > 100}
    sek_df = pd.DataFrame(sek).reindex(idx).ffill()
    sek_g = sek_df.pct_change(fill_method=None)
    ihr = [k for k in IHRACATCI if k in sek_df]
    print(f"[bilgi] sektör endeksi verisi: {len(sek)}/{len(ev.SEKTOR_ENDEKSLERI)}", file=sys.stderr)
    if len(ihr) < 2:
        EKSIK.append(f"**2. İhracatçılar:** sektör endekslerinin geçmişi alınamadı ({len(ihr)}/{len(IHRACATCI)}).")
    if len(sek) < 8:
        EKSIK.append(f"**7. Sektör rotasyonu:** yalnızca {len(sek)} sektör endeksinin geçmişi alınabildi; test edilmedi.")
    if len(ihr) >= 2:
        seriler["2. İhracatçı sektörler (vekil)"] = deger(agirlik_tablosu(idx, {t: ihr for t in tarihler}, sek_df.columns), sek_g)

    # 3. Temettü, 3b. geri alım, 4. düşük oynaklık, rastgele kıyas
    adaylar = sorted({k for t in tarihler for k in likit(kapanis, hacim, t)})
    temettu = _temettuler(adaylar)
    print(f"[bilgi] temettü geçmişi bulunan: {len(temettu)}/{len(adaylar)}", file=sys.stderr)
    seriler["3. Temettü verimi en yüksek 10"] = deger(agirlik_tablosu(
        idx, {t: sec_temettu(kapanis, hacim, t, temettu) for t in tarihler}, kapanis.columns), getiri, nakit_r)
    try:
        from src.filtre_testi import geri_alim_tarihleri
        ga = geri_alim_tarihleri(adaylar)
        print(f"[bilgi] geri alım bildirimi olan: {sum(1 for v in ga.values() if v)}", file=sys.stderr)
        secim_ga = {t: sec_geri_alim(kapanis, hacim, t, ga, endeks) for t in tarihler}
        ort = float(np.mean([len(v) for t, v in secim_ga.items() if t <= REFERANS[1]] or [0]))
        print(f"[bilgi] geri alım: dönem başına ortalama {ort:.1f} hisse", file=sys.stderr)
        if ort >= 3:
            seriler["3b. Pay geri alımı yapanlar"] = deger(agirlik_tablosu(idx, secim_ga, kapanis.columns), getiri, nakit_r)
        else:
            EKSIK.append(f"**3b. Geri alım:** KAP geçmişinden dönem başına ortalama {ort:.1f} hisse bulunabildi "
                         "(KAP sorguları çoğunlukla yanıt vermedi ve son 300 bildirimle sınırlı); güvenilir test için yetersiz.")
    except Exception as e:
        print(f"[uyari] geri alım: {e}", file=sys.stderr)
    seriler["4. Düşük oynaklık 10"] = deger(agirlik_tablosu(
        idx, {t: sec_dusuk_oynaklik(kapanis, hacim, t) for t in tarihler}, kapanis.columns), getiri, nakit_r)
    rng = np.random.default_rng(42)
    rastgele = []
    for _ in range(300):
        v = deger(agirlik_tablosu(idx, {t: sec_rastgele(kapanis, hacim, t, rng) for t in tarihler}, kapanis.columns),
                  getiri, nakit_r)
        v = v[(v.index >= REFERANS[0]) & (v.index <= REFERANS[1])]
        rastgele.append(v.iloc[-1] / v.iloc[0])
    rastgele = np.array(rastgele)

    # 5, 8: varlık dağılımı (haftalık BIST 100, altın, fon)
    ser, faiz, tufe_y, tufe_e, *_ = dt.veri_topla("2019-01-01")
    fiyat = pd.DataFrame(ser).ffill()
    vg = fiyat.where(fiyat > 0).pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    vg = vg[vg.index >= REFERANS[0] - pd.Timedelta(days=7)]
    seriler["5. Reel faiz rejimi (hisse / fon)"] = deger(reel_faiz_agirligi(vg.index, faiz, tufe_y), vg)
    seriler["8. Sabit %60 hisse, %20 altın, %20 fon (yıllık dengeleme)"] = deger_yillik_dengeleme(
        vg, {"hisse": 0.6, "altin": 0.2, "fon": 0.2})

    # 7. Sektör rotasyonu
    rot = {}
    for t in (tarihler if len(sek) >= 8 else []):
        m = sek_df.pct_change(26, fill_method=None).loc[t].dropna()
        rot[t] = list(m.nlargest(3).index)
    if len(sek) >= 8:
        seriler["7. Sektör rotasyonu (en güçlü 3 sektör)"] = deger(agirlik_tablosu(idx, rot, sek_df.columns), sek_g)

    seriler["Kıyas: BIST 100 endeksi"] = endeks
    tufe = enflasyon
    bist = endeks
    from src import dogruluk as dg

    acik = dg.kilit_acik_mi("fikir_testi")
    if acik:
        dg.kilit_acilisi_kaydet("fikir_testi")
    son_gun = idx[-1] if acik else min(idx[-1], REFERANS[1])
    dsr_satir = []
    for ad, s in seriler.items():
        if ad.startswith("Kıyas") or ad.startswith("1. Endeksin"):
            continue
        fazla = dg.fazla_getiri(s, tufe, *REFERANS)
        dg.deneme_kaydet("fikir_testi", ad, "6 ay", fazla)
        dsr_satir.append(fazla)
    n_deneme, v_sr = dg.deneme_sayisi(), dg.sharpe_varyansi("6 ay")
    dsr_md = "\n".join(dg.dsr_md(ad, dg.deflated_sharpe(f, n_deneme, v_sr))
                       for ad, f in zip([a for a in seriler if not (a.startswith("Kıyas") or a.startswith("1. Endeksin"))],
                                        dsr_satir))
    satir_ref, satir_oos = [], []
    for ad, s in seriler.items():
        y = None
        if ad[:2] in ("3.", "3b", "4."):
            v = s[(s.index >= REFERANS[0]) & (s.index <= REFERANS[1])]
            if len(v) > 2:
                y = float((rastgele < v.iloc[-1] / v.iloc[0]).mean())
                yuzdelik[ad] = y
        r = degerlendir(ad, s, bist, tufe, *REFERANS, yuzdelik=y)
        o = degerlendir(ad, s, bist, tufe, REFERANS[1] + pd.Timedelta(days=1), idx[-1]) if acik else {}
        r["Sonuç"] = "kıyas" if ad.startswith("Kıyas") else gecti_mi(r, o, kilitli=not acik)
        satir_ref.append(r)
        satir_oos.append({"Fikir": ad, "2026 getiri": (lambda q: q.iloc[-1] / q.iloc[0] - 1 if len(q) > 2 else None)(
            s[s.index > REFERANS[1]].dropna())})
    bist26 = bist[bist.index > REFERANS[1]]
    ref = pd.DataFrame(satir_ref)
    oos = pd.DataFrame(satir_oos)
    oos["BIST 100 (2026)"] = float(bist26.iloc[-1] / bist26.iloc[0] - 1) if len(bist26) > 2 else None
    donem = dt.donemler({k: v for k, v in seriler.items() if not k.startswith("Kıyas")} | {"BIST 100": bist}, tufe, REFERANS[0], son_gun)

    def yuzde(t: pd.DataFrame) -> pd.DataFrame:
        t = t.copy()
        for c in t.columns:
            if c in ("Fikir", "Dönem", "Sonuç"):
                continue
            t[c] = t[c].map(lambda v: f"%{v*100:+.0f}" if v is not None and pd.notna(v) else "–")
        return t
    for c in ("6 ayda enflasyonu %5+ yendiği dönem", "12 ayda enflasyonu %10+ yendiği yıl", "Rastgele portföylere göre yüzdelik"):
        if c in ref:
            ref[c] = ref[c].map(lambda v: f"%{v*100:.0f}" if v is not None and pd.notna(v) else "–")
    gecen = [r["Fikir"] for r in satir_ref if r.get("Sonuç") == "GEÇTİ"]
    dt_kisa = donem
    metin = f"""# Yeni fikirlerin testi ({date.today():%d.%m.%Y})

Kurallar sonuca bakılmadan önce sabitlendi (ayrıntı `src/fikir_testi.py` başında). Referans 2020-2025, 2026 ayrı kontrol.
Temettü hariç fiyat getirisi; boşta kalan para katılım fonunda. Bilgi amaçlıdır, yatırım tavsiyesi değildir.

**Ölçüt:** 6 aylık dönemlerin en az %60'ında enflasyonu reel %5+ farkla ve takvim yıllarının en az %60'ında reel
%10+ farkla yenmek, yıllık getiride BIST 100'ü geçmek, 2026'da BIST 100'ün gerisinde kalmamak. Hisse seçen fikirler
(3, 3b, 4) ayrıca rastgele 10 hisselik 300 portföyün en az %90'ından iyi olmalı.

**Sonuç:** {", ".join(gecen) if gecen else "hiçbir fikir ölçütü geçmedi"}.

## 2020-2025

{yuzde(ref.drop(columns=[c for c in ref.columns if c.startswith("6 ayda") or c.startswith("12 ayda") or c.startswith("Rastgele")])).merge(ref[["Fikir"] + [c for c in ref.columns if c.startswith("6 ayda") or c.startswith("12 ayda") or c.startswith("Rastgele")]], on="Fikir").to_markdown(index=False)}

## Kilitli dönem (2026)

{dg.kilit_md("fikir_testi", acik)}

{yuzde(oos).to_markdown(index=False) if acik else ""}

## Her 6 aylık dönem

{yuzde(dt_kisa).to_markdown(index=False)}

## Çoklu deneme riski

Bu raporda {len(seriler) - 1} seri, bugüne kadar bu projede toplam yaklaşık {n_deneme} kural ve varyant denendi
(config/on_kayit.yaml + data/deneme_kaydi.csv). Bu kadar denemede
bazılarının şans eseri iyi görünmesi beklenir: tamamen rastgele seçilmiş 300 portföyün en iyi %10'u 2020-2025'te
yıllık %{((np.quantile(rastgele, 0.9)) ** (1 / 6) - 1) * 100:.0f} ve üstü getirdi (ortanca %{((np.median(rastgele)) ** (1 / 6) - 1) * 100:.0f}).
Bu yüzden bir fikri canlıya almak için hem bu ölçütü hem kilitli dönem kontrolünü geçmesi şart; tek bir iyi sonuç yetmez.

### Deflated Sharpe (6 aylık, enflasyon üstü getiri, 2020-2025)

{dsr_md}

Gerçek olma olasılığı %95'in altındaysa sonuç denenen kural sayısı düşünüldüğünde şanstan ayırt edilemiyor.

## Test edilemeyenler ve sınırlar

{chr(10).join("- " + x for x in EKSIK)}

- **6. Yabancı payı değişimi:** ücretsiz geçmiş veri yok; test edilemedi.
- **2. İhracatçılar:** şirket bazında yurt dışı satış payı geçmişi yok; sektör endeksleri vekil olarak kullanıldı.
- **1. Evren:** endeks üyeleri bugünkü listedir (geçmişte çıkanlar yok, hayatta kalma yanılgısı lehine çalışır).
- **3. Temettü:** hisse başı temettü bedelsiz artırımlara göre düzeltilmemiş olabilir; verim yaklaşık.
- Canlı kurallar değişmedi. Bir fikri canlıya almak ayrı bir karardır.
"""
    (KOK / "raporlar" / f"fikir_testi_{date.today().isoformat()}.md").write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
