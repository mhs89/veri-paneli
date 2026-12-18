"""Adil kıyas testi (ön kayıt: config/on_kayit.yaml, adil_kiyas, 18.12.2026).

Canlı skor (model_testi A) ve M2'nin (agirlik_testi) rastgele kıyasını, test motorundaki üç eksik giderilerek
yeniden ölçer. Kurallar değişmez; yalnız ölçüm değişir. model_testi ile aynı sabit veri kopyası okunur.

Düzeltmeler:
  1. Adil rastgele (A): rastgele portföy stratejinin seçebileceği havuzdan çekilir (likit 100'de skoru hesaplanmış
     hisseler) ve aynı kalıbı korur (o günkü en likit 30'dan ve diğerlerinden stratejiyle aynı adet).
     M2 zaten tüm uygun evreni puanlar (eksik ölçüt orta sıra), havuzu değişmez.
  2. İşlem durması: getiri son bilinen kapanıştan hesaplanır; boşluk sonrası ilk fiyatlı haftaya durma süresindeki
     değişim yazılır (eskiden sıfırdı). Sınır: olağan hafta -%60/+%150 (eskisi gibi), boşluk sonrası -%95/+%300.
  3. Borsadan çıkış duyarlılığı: ayrılış -%30 (ana), 0 ve -%100 (bilgi).

Çıktı: raporlar/adil_kiyas_ozet_<tarih>.txt (kısa). Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at
from src import agirlik_testi as ag
from src import model_testi as mt
from src import temel_skor as ts
from src import temel_test as tt

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "adil_kiyas"
AYRILISLAR = {"-%30 (ana)": -0.30, "0": 0.0, "-%100": -1.0}
OLAGAN_SINIR, BOSLUK_SINIR = (-0.6, 1.5), (-0.95, 3.0)


def eski_getiri(kapanis: pd.DataFrame) -> pd.DataFrame:
    """model_testi / agirlik_testi ile aynı (boşluk sonrası hafta NaN -> sonra 0)."""
    return kapanis.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(*OLAGAN_SINIR)


def bosluklu_getiri(kapanis: pd.DataFrame) -> pd.DataFrame:
    """Son bilinen kapanıştan getiri: işlem durması boyunca 0, ilk fiyatlı haftada durma süresindeki toplam değişim."""
    dolu = kapanis.ffill()
    r = dolu.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    basladi = kapanis.notna().cumsum() > 0
    bosluk_sonrasi = kapanis.notna() & kapanis.shift(1).isna() & basladi.shift(1, fill_value=False)
    olagan = r.clip(*OLAGAN_SINIR)
    genis = r.clip(*BOSLUK_SINIR)
    out = olagan.where(~bosluk_sonrasi, genis)
    return out.where(basladi)


def adil_rastgele(secim: dict, havuz30: dict, havuz_diger: dict, l30: dict, rng: np.random.Generator) -> dict:
    """Stratejiyle aynı tarihlerde, aynı ağırlıkla; en likit 30'dan ve diğerlerinden stratejiyle aynı adet."""
    out = {}
    for t, s in secim.items():
        kodlar = list(s)
        n30 = sum(1 for k in kodlar if k in l30[t])
        nd = len(kodlar) - n30
        w = list(s.values()) if isinstance(s, dict) else [1.0 / max(len(kodlar), 1)] * len(kodlar)
        p30, pd_ = havuz30.get(t) or [], havuz_diger.get(t) or []
        a = list(rng.choice(p30, size=min(n30, len(p30)), replace=False)) if n30 and p30 else []
        b = list(rng.choice(pd_, size=min(nd, len(pd_)), replace=False)) if nd and pd_ else []
        sec = a + b
        out[t] = dict(zip(sec, w[:len(sec)])) if isinstance(s, dict) else sec
    return out


def sinif(y: float | None) -> str:
    if y is None:
        return "–"
    return "aday (>= %95)" if y >= 0.95 else ("izlemede (%90-95)" if y >= 0.90 else "elenir (< %90)")


def _y(v, isaret=True):
    return mt._y(v, isaret)


def main() -> int:
    import borsapy as bp

    from src import dogruluk as dg
    from src import sinyal_testi as st
    from src import tms29, vergi
    from src import toplam_getiri as tg
    from src import veri_kopyasi as vk
    from src.evren import sektor_haritasi
    from src.teknik_filtreler import spekulatif

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] adil_kiyas için ön kayıt yok (config/on_kayit.yaml)", file=sys.stderr)
        return 1
    try:
        tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29: {type(e).__name__}", file=sys.stderr)
    kurallar = ts.kurallari_oku()
    kural = kurallar["geri_test"]

    # ---- veri: model_testi ile aynı sabit kopya (aynı üreticiler; kopya varsa yalnız okunur)
    def _fiyat_indir():
        ev = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
        f, e, enf, kat, bil = tg.uzun_veri_toplam(ev, mt.VERI_BAS)
        return {"evren": ev, "fiyatlar": f, "endeks": e, "enflasyon": enf, "katki": kat, "bilgi": bil,
                "cikislar": dict(st.CIKISLAR)}

    paket, _ = vk.al("model_fiyat", _fiyat_indir)
    st.CIKISLAR.update(paket["cikislar"])
    cikislar = dict(st.CIKISLAR)
    fiyatlar = {k: v for k, v in paket["fiyatlar"].items() if len(v)}
    endeks_tam, enflasyon, katki_tam = paket["endeks"], paket["enflasyon"], paket["katki"]
    idx_tam = endeks_tam.index
    kapanis_tam = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx_tam)
    tutar_tam = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx_tam, columns=kapanis_tam.columns)
    tutar_ort_tam = tutar_tam.rolling(26, min_periods=13).mean()
    katki_tam = katki_tam.reindex(index=idx_tam, columns=kapanis_tam.columns).fillna(0.0)
    verim_tam = katki_tam.rolling(52, min_periods=1).sum()
    fo = mt.fiyat_olculeri(kapanis_tam, endeks_tam)
    spek_tam = spekulatif(kapanis_tam).fillna(False)
    mom_tam = ag.momentum_6_1(kapanis_tam)

    idx = idx_tam[idx_tam <= mt.BIT]
    endeks, kapanis, katki = endeks_tam.loc[idx], kapanis_tam.loc[idx], katki_tam.loc[idx]
    tufe = enflasyon.reindex(idx, method="ffill")
    tutar_ort = tutar_ort_tam.loc[idx]
    faiz, _fon_kod, fon, altin_g = vk.al("model_diger", lambda: mt._faiz_fon_altin(bp, kural))[0]
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    altin = altin_g.reindex(idx, method="ffill") if altin_g is not None else None

    toplam = {"eski": tg.toplam_getiri(eski_getiri(kapanis), katki),
              "yeni": tg.toplam_getiri(bosluklu_getiri(kapanis), katki)}
    bosluk_say = int((kapanis.notna() & kapanis.shift(1).isna() & (kapanis.notna().cumsum() > 1)).sum().sum())

    def R_al(getiri_turu: str, ayrilis: float) -> pd.DataFrame:
        return at.tutma_getirisi(toplam[getiri_turu], cikislar, fon_r, ayrilis=ayrilis)

    R0 = R_al("eski", -0.30)
    w_end = pd.DataFrame(0.0, index=idx, columns=kapanis.columns)
    for t in idx:
        ev = at.likit_evren(tutar_ort, kapanis, t, mt.LIKIT)
        if ev:
            v = tutar_ort.loc[t, ev]
            w_end.loc[t, ev] = (v / v.sum()).values
    bist_tr = tg.endeks_toplam(endeks, katki, w_end.shift(1))
    fon_seri = (1 + fon_r).cumprod()
    vg = pd.DataFrame({"hisse": bist_tr.pct_change(fill_method=None), "fon": fon_r,
                       **({"altin": altin.pct_change(fill_method=None)} if altin is not None else {})}, index=idx)
    karisim_hedef = at.KARISIM if altin is not None else {"hisse": 0.75, "fon": 0.25}

    tarihler = ag.karar_tarihleri(idx, mt.SECIM_BAS, mt.BIT)
    ev100 = {t: at.likit_evren(tutar_ort, kapanis, t, mt.LIKIT) for t in tarihler}
    ev250 = {t: at.likit_evren(tutar_ort, kapanis, t, mt.GENIS) for t in tarihler}
    def _mali_indir():   # model_testi._mali_indir ile aynı (kopya yoksa)
        from concurrent.futures import ThreadPoolExecutor
        gerekli = sorted({k for ev in ev250.values() for k in ev})
        son = tt.aciklanmis_son_ceyrek(date.today())
        ceyrekler, (y, c) = [], mt.MALI_BAS
        while (y, c) <= son:
            ceyrekler.append((y, c))
            y, c = (y, c + 1) if c < 4 else (y + 1, 1)

        def mali_al(k):
            try:
                return k, tt.mali_veri(k, ceyrekler)
            except Exception:
                return k, {}

        def pd_al(k):
            try:
                return k, bp.Ticker(k).info.get("marketCap")
            except Exception:
                return k, None
        with ThreadPoolExecutor(max_workers=6) as h:
            m = dict(h.map(mali_al, gerekli))
            p = {k: v for k, v in h.map(pd_al, gerekli) if v}
        try:
            hr = sektor_haritasi()
        except Exception:
            hr = {}
        return m, p, hr

    mali, pay, harita = vk.al("model_mali", _mali_indir)[0]

    def kiyas(bas, bit):
        ilk = idx[idx.searchsorted(bas - pd.Timedelta(days=7))]
        kar = at.varlik_dagilimi(vg, {t: karisim_hedef for t in [ilk] + at.dengeleme_tarihleri(idx, bas, bit, aylar=(1,))})
        return at.olc(bist_tr, tufe, bas, bit), at.olc(kar, tufe, bas, bit), at.olc(fon_seri, tufe, bas, bit)

    ozet, rng = [], np.random.default_rng(at.TOHUM)

    def olc_satir(ad, s, rs, bas, bit, alt_tanim=None):
        o = at.olc(s, tufe, bas, bit)
        bec = at.beceri(s, rs, bas, bit, esik=0.95)
        yz = bec["yuzdelik"] if bec else None
        hk = None
        if alt_tanim is not None:
            kb, kk, kf = kiyas(bas, bit)
            alt = [(at.olc(s, tufe, a, b), at.olc(bist_tr, tufe, a, b)) for a, b in alt_tanim]
            hk = at.hedef_karari(o, kb, kk, kf, alt)[0]
        ek = "" if hk is None else f", hedef {'tuttu' if hk else 'tutmadı'}"
        ozet.append(f"{ad}: yıllık {_y(o['yillik'])}, en büyük düşüş {_y(o['dusus'])}, rastgele yüzdelik "
                    f"{_y(yz, False)} -> {sinif(yz)}{ek}")
        return yz

    # ---------------- A: canlı skor (model_testi A ile aynı zincir)
    K, kapsam = {}, {}
    for t in tarihler:
        if t < mt.A_BAS - pd.Timedelta(days=7):
            continue
        df = mt.kesit_skor(t, ev250[t], mali, pay, kapanis_tam, fo, verim_tam, harita, kurallar)
        df["sektor"] = [harita.get(k) for k in df.index]
        K[t] = df
        e = [k for k in ev100[t] if k in df.index]
        kapsam[t] = float(1.0 - df.loc[e, "veri_yok"].mean()) if e else 0.0
    a_tar = [t for t in K if kapsam[t] >= mt.KAPSAM_ESIK and t >= mt.A_BAS]
    l30 = {t: set(ev100[t][:mt.LIKIT30]) for t in a_tar}
    a_secim = {t: mt.sepet(K[t].loc[[k for k in ev100[t] if k in K[t].index]], K[t]["skor"], mt.ESIK_CANLI,
                           mt.SEPET_CANLI, ev100[t][:mt.LIKIT30]) for t in a_tar}
    skorlu = {t: [k for k in ev100[t] if k in K[t].index and pd.notna(K[t].at[k, "skor"])] for t in a_tar}
    h30 = {t: [k for k in skorlu[t] if k in l30[t]] for t in a_tar}
    hd = {t: [k for k in skorlu[t] if k not in l30[t]] for t in a_tar}
    cikan_say = {t: sum(1 for k in ev100[t] if k in cikislar) for t in a_tar}
    skorsuz = float(np.mean([1 - len(skorlu[t]) / max(len(ev100[t]), 1) for t in a_tar])) if a_tar else None
    a_bas = a_tar[0] if a_tar else mt.A_BAS
    ozet.append(f"Veri: sabit kopya ({vk.satir()}); {len(fiyatlar)} hisse, borsadan çıkan {len(cikislar)} (2015 sonundan); "
                f"A {len(a_tar)} karar ({a_bas.date()}-2025), likit 100'de skorsuz pay ort. {_y(skorsuz, False)}, "
                f"karar başına likit 100'de sonradan çıkan ort. {np.mean(list(cikan_say.values())):.1f}; işlem boşluğu {bosluk_say}.")
    alt_a = ((a_bas, mt.SECIM_BIT), (mt.SINAV_BAS, mt.BIT))
    ev_a = {t: ev100[t] for t in a_tar}

    def a_kos(R, adil: bool, ad: str, alt=None):
        s = at.portfoy(R, a_secim, fon_r)
        if adil:
            rs = [at.portfoy(R, adil_rastgele(a_secim, h30, hd, l30, rng), fon_r) for _ in range(at.RASTGELE_ADET)]
        else:
            rs = [at.portfoy(R, at.rastgele_secimler(ev_a, a_secim, rng), fon_r) for _ in range(at.RASTGELE_ADET)]
        return olc_satir(ad, s, rs, a_bas, mt.BIT, alt)

    sonuc = {}
    if len(a_tar) >= 8:
        sonuc["A0"] = a_kos(R0, False, "A eski motor (kontrol, model_testi ile aynı olmalı)")
        sonuc["A1"] = a_kos(R0, True, "A yalnız adil rastgele")
        for i, (ad, ay) in enumerate(AYRILISLAR.items()):
            sonuc[f"A2_{i}"] = a_kos(R_al("yeni", ay), True, f"A ADİL (rastgele + boşluk), ayrılış {ad}",
                                     alt_a if i == 0 else None)
    else:
        ozet.append(f"A: yetersiz karar günü ({len(a_tar)})")

    # ---------------- M2 (agirlik_testi ile aynı kural ve takvim)
    m_tar = ag.karar_tarihleri(idx, ag.BAS, ag.BIT)
    m_ev = {t: at.likit_evren(tutar_ort, kapanis, t, ag.LIKIT) for t in m_tar}
    son_t = idx_tam[-1]
    kar = ag.kar_yonu_serisi(mali, m_tar + [son_t]).reindex(columns=kapanis_tam.columns)
    olc_df = {"temettu": verim_tam, "momentum": mom_tam, "kar_yonu": kar}
    m2 = ag.KARISIMLAR["M2. Kâr yönü + momentum (son 10 yıl ağırlıkları)"]
    m_secim = ag.secimler(m2, m_tar, m_ev, olc_df, spek_tam)
    ev_r = {t: ag.uygun_evren(m_ev[t], spek_tam.loc[t]) for t in m_tar}
    alt_m = [(a, b) for _, a, b in ag.ALT_DONEMLER]

    def m_kos(R, ad, alt=None):
        s = at.portfoy(R, m_secim, fon_r)
        rs = [at.portfoy(R, at.rastgele_secimler(ev_r, m_secim, rng), fon_r) for _ in range(at.RASTGELE_ADET)]
        return olc_satir(ad, s, rs, ag.BAS, ag.BIT, alt)

    sonuc["M0"] = m_kos(R0, "M2 eski motor (kontrol)")
    for i, (ad, ay) in enumerate(AYRILISLAR.items()):
        sonuc[f"M2_{i}"] = m_kos(R_al("yeni", ay), f"M2 ADİL (boşluk), ayrılış {ad}", alt_m if i == 0 else None)

    ozet.append("Ana sonuç: 'ADİL ... ayrılış -%30 (ana)' satırları. Sınıf kuralı aynı (%95 aday, %90-95 izlemede, "
                "altı elenir). Canlı kural değişmez. Geçmiş piyasa değeri düzeltmesi bu testte yok (ayrı iş).")
    ozet.append("Yatırım tavsiyesi değildir.")
    (KOK / "raporlar").mkdir(exist_ok=True)
    (KOK / "raporlar" / f"adil_kiyas_ozet_{date.today().isoformat()}.txt").write_text("\n".join(ozet) + "\n",
                                                                                      encoding="utf-8")
    print("\n".join(ozet))
    return 0


if __name__ == "__main__":
    sys.exit(main())
