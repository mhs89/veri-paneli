"""Faktör ağırlık testi (12 Ara 2026, kullanıcı isteği: Duet'te bulunan ağırlıkları kendi verimizde sına).

Uzun dönem faktör testi (JKP Türkiye verisi, uzun_donem_testi) iki ağırlık karışımı önerdi:
  M1 (2016-2021 kuralı): temettü verimi 0,4056 + kâr yönü 0,4056 + momentum 0,1888
  M2 (kullanıcı isteği, son 10 yıl): kâr yönü 0,7849 + momentum 0,2151
Bu test ikisini kendi BIST hisse verimizle, adil_test'in önceden kayıtlı ortak ölçütüyle sınar
(config/on_kayit.yaml, agirlik_testi, 12.12.2026; sabitler sonuçlara bakılmadan yazıldı).

ÖLÇÜTLER (karar günü bilinen veriyle)
  Temettü verimi: son 52 haftanın temettü katkısı toplamı (adil_test ile aynı).
  Momentum: 26 hafta önceden 4 hafta öncesine getiri (JKP ret_6_1 karşılığı; son ay atlanır).
  Kâr yönü: iki ölçütün yüzdelik sıra ortalaması
    (a) kâr sürprizi: son açıklanmış çeyreğin net kârı − bir yıl önceki aynı çeyrek (ikisi de son çeyrek sonu
        TL'sinde, src/tms29), son 8 çeyreğin aynı farklarının standart sapmasına bölünür (en az 4 fark);
    (b) çeyreklik özsermaye kârlılığı değişimi: çeyrek net kârı / dönem sonu özkaynak − bir yıl önceki aynısı.
  Puan: her ölçütün evren içindeki yüzdelik sırası × ağırlık (eksik ölçüt orta sıra 0,5).

KURAL: en likit 100 hisse (spekülatifler hariç) içinde en yüksek puanlı 10, eşit ağırlık; Ocak, Nisan, Temmuz,
Ekim'in 15'inden sonraki ilk Cuma karar (her çeyrek açıklandıktan sonra), işlem bir hafta sonra. Getiri, maliyet,
borsadan çıkan, nakit ve kıyaslar adil_test ile aynı. Karar dönemi 2019-01 - 2025-12; alt dönemler 2019-2021 ve
2022-2025; 2026 kullanılmaz.

    python -m src.agirlik_testi -> raporlar/agirlik_testi_<tarih>.md (+ data/takip/aday_liste_<tarih>.csv)
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "agirlik_testi"
BAS = pd.Timestamp("2019-01-01")
BIT = pd.Timestamp("2025-12-31")
ALT_DONEMLER = (("2019 - 2021", pd.Timestamp("2019-01-01"), pd.Timestamp("2021-12-31")),
                ("2022 - 2025", pd.Timestamp("2022-01-01"), BIT))
MALI_BAS = (2016, 3)            # arşivdeki en eski çeyrek
N_HISSE = 10
LIKIT = 100
KARAR_AYLARI = (1, 4, 7, 10)
KARAR_GUNU = 15
SUE_PENCERE, SUE_EN_AZ = 8, 4
KARISIMLAR = {
    "M1. Temettü + kâr yönü + momentum (2016-2021 ağırlıkları)": {"temettu": 0.4056, "kar_yonu": 0.4056, "momentum": 0.1888},
    "M2. Kâr yönü + momentum (son 10 yıl ağırlıkları)": {"kar_yonu": 0.7849, "momentum": 0.2151},
}
BILGI = {
    "Yalnız kâr yönü": {"kar_yonu": 1.0},
    "Yalnız temettü verimi": {"temettu": 1.0},
}
LISTE_BIST100, LISTE_DIS, DIS_LIKIT = 15, 10, 250
ESKI_LISTE = KOK / "data" / "takip" / "liste_2026-12-08.csv"
OLCUT_ADI = {"temettu": "Temettü", "kar_yonu": "Kâr yönü", "momentum": "Momentum"}


# ----------------------------------------------------------------- takvim ve ölçütler
def karar_tarihleri(idx: pd.DatetimeIndex, bas: pd.Timestamp, bit: pd.Timestamp,
                    aylar=KARAR_AYLARI, gun: int = KARAR_GUNU) -> list[pd.Timestamp]:
    """Belirtilen ayların `gun`ünden sonraki ilk hafta (idx haftalık Cuma), [bas - 7 gün, bit] içinde."""
    t = idx[(idx >= bas - pd.Timedelta(days=7)) & (idx <= bit)]
    out, gorulen = [], set()
    for d in t:
        if d.month in aylar and d.day >= gun and (d.year, d.month) not in gorulen:
            gorulen.add((d.year, d.month))
            out.append(d)
    return out


def momentum_6_1(kapanis: pd.DataFrame) -> pd.DataFrame:
    """26 hafta önceden 4 hafta öncesine getiri (son ay atlanır)."""
    return kapanis.shift(4) / kapanis.shift(26) - 1


def _tek_ceyrek_hedefte(v: dict, kalem: str, q: tuple[int, int], hedef: tuple[int, int]) -> float | None:
    from src import temel_test as tt
    from src import tms29

    a = tms29.tek_ceyrek(tt._seri(v, kalem), *q, cekim=tt.ESKI_ARSIV_CEKIM)
    if a is None or pd.isna(a):
        return None
    k = tms29.carpan(hedef, q) if q != hedef else 1.0
    return float(a * (k if k else 1.0))


def kar_olcutleri(v: dict, y: int, c: int) -> tuple[float | None, float | None]:
    """(kâr sürprizi, çeyreklik özsermaye kârlılığı değişimi) — (y, c) çeyreği açıklanmışken."""
    from src import temel_test as tt
    from src import tms29

    hedef = (y, c)
    farklar = []
    q = hedef
    for _ in range(SUE_PENCERE):
        q0 = tms29.onceki(*q, 4)
        a, b = _tek_ceyrek_hedefte(v, "net", q, hedef), _tek_ceyrek_hedefte(v, "net", q0, hedef)
        farklar.append(None if a is None or b is None else a - b)
        q = tms29.onceki(*q, 1)
    sue = None
    gecerli = [f for f in farklar if f is not None]
    if farklar[0] is not None and len(gecerli) >= SUE_EN_AZ:
        sd = float(np.std(gecerli, ddof=1))
        sue = farklar[0] / sd if sd > 0 else None

    def roe(q):
        n = tms29.tek_ceyrek(tt._seri(v, "net"), *q, cekim=tt.ESKI_ARSIV_CEKIM)
        oz = tt._deger(v, "ozkaynak", *q)
        return n / oz if n is not None and oz is not None and oz > 0 and not pd.isna(n) else None
    r, r0 = roe(hedef), roe(tms29.onceki(y, c, 4))
    droe = r - r0 if r is not None and r0 is not None else None
    return sue, droe


def kar_yonu_serisi(mali: dict[str, dict], tarihler: list[pd.Timestamp]) -> pd.DataFrame:
    """Tarih × hisse: kâr yönü ham değeri (iki ölçütün o tarihteki yüzdelik sıra ortalaması, evren = verisi olanlar).
    Sıra puan aşamasında evren içinde yeniden alınır."""
    from src import temel_test as tt

    satirlar = {}
    onbellek: dict[tuple, tuple] = {}
    for t in tarihler:
        yc = tt.aciklanmis_son_ceyrek(t.date())
        sue, droe = {}, {}
        for k, v in mali.items():
            if (k, yc) not in onbellek:
                try:
                    onbellek[(k, yc)] = kar_olcutleri(v, *yc)
                except Exception:
                    onbellek[(k, yc)] = (None, None)
            a, b = onbellek[(k, yc)]
            sue[k], droe[k] = a, b
        df = pd.DataFrame({"sue": pd.Series(sue, dtype=float), "droe": pd.Series(droe, dtype=float)})
        satirlar[t] = df.rank(pct=True).mean(axis=1)    # ikisi de eksikse NaN
    return pd.DataFrame(satirlar).T


def puanla(olcutler: dict[str, pd.Series], agirlik: dict[str, float], evren: list[str]) -> pd.Series:
    """Her ölçütün evren içindeki yüzdelik sırası × ağırlık; eksik orta sıra (0,5)."""
    toplam = pd.Series(0.0, index=evren)
    for ad, w in agirlik.items():
        s = olcutler[ad].reindex(evren)
        toplam += w * s.rank(pct=True).fillna(0.5)
    return toplam / sum(agirlik.values())


def sec(puan: pd.Series, n: int = N_HISSE) -> list[str]:
    return list(puan.sort_values(ascending=False, kind="mergesort").index[:n])


def uygun_evren(evren: list[str], spek: pd.Series) -> list[str]:
    return [k for k in evren if not bool(spek.get(k, False))]


def secimler(agirlik: dict, tarihler, evrenler: dict, olc: dict[str, pd.DataFrame], spek: pd.DataFrame) -> dict:
    out = {}
    for t in tarihler:
        ev = uygun_evren(evrenler[t], spek.loc[t])
        out[t] = sec(puanla({a: olc[a].loc[t] for a in agirlik}, agirlik, ev)) if ev else []
    return out


def secim_karari(sonuclar: dict[str, tuple[str, float | None]]) -> str | None:
    """Ön kayıt: geçenlerden yıllık getirisi yüksek olan; hiçbiri geçmezse None."""
    gecen = {ad: y for ad, (s, y) in sonuclar.items() if s == "GEÇTİ" and y is not None}
    return max(gecen, key=gecen.get) if gecen else None


# ----------------------------------------------------------------- takip listesi
def liste_kur(puan: pd.Series, bist100: set[str], dis_evren: list[str]) -> tuple[list[str], list[str]]:
    p = puan.sort_values(ascending=False, kind="mergesort")
    a = [k for k in p.index if k in bist100][:LISTE_BIST100]
    b = [k for k in p.index if k in set(dis_evren) and k not in bist100][:LISTE_DIS]
    return a, b


def neden(kod: str, siralar: dict[str, pd.Series], agirlik: dict) -> str:
    parca = []
    for ad in agirlik:
        r = siralar[ad].get(kod)
        parca.append(f"{OLCUT_ADI[ad]} {'–' if r is None or pd.isna(r) else f'%{r*100:.0f}'}")
    return ", ".join(parca)


def liste_tablosu(eski: pd.DataFrame, yeni_100: list[str], yeni_dis: list[str], siralar: dict, agirlik: dict,
                  puan: pd.Series) -> str:
    """Eski ve yeni liste yan yana: her hisse için durum ve ölçüt sıraları (evren içi yüzdelik, yüksek iyi)."""
    eski_kod = set(eski["kod"]) if len(eski) else set()
    yeni = yeni_100 + yeni_dis
    satirlar = []
    for bolum_ad, kodlar in (("BIST 100", yeni_100), ("BIST 100 dışı", yeni_dis)):
        for k in kodlar:
            satirlar.append({"Bölüm": bolum_ad, "Hisse": k, "Durum": "kalıyor" if k in eski_kod else "YENİ",
                             "Yeni puan": f"{puan.get(k, np.nan):.2f}", "Neden (sıra)": neden(k, siralar, agirlik)})
    for _, r in eski.iterrows():
        if r["kod"] not in yeni:
            p = puan.get(r["kod"])
            satirlar.append({"Bölüm": r.get("bolum", ""), "Hisse": r["kod"], "Durum": "ÇIKIYOR",
                             "Yeni puan": "–" if p is None or pd.isna(p) else f"{p:.2f}",
                             "Neden (sıra)": neden(r["kod"], siralar, agirlik) + f" (eski skor {r.get('skor', '–')})"})
    return at.tablo(satirlar)


# ----------------------------------------------------------------- ana akış
def main() -> int:
    import borsapy as bp

    from src import dogruluk as dg
    from src import katilim_fonu, tms29, vergi
    from src import sinyal_testi as st
    from src import temel_test as tt
    from src import toplam_getiri as tg
    from src.teknik_filtreler import spekulatif
    from src.temel_skor import kurallari_oku

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] agirlik_testi için ön kayıt yok (config/on_kayit.yaml)", file=sys.stderr)
        return 1
    try:
        tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29: {type(e).__name__}", file=sys.stderr)
    kural = kurallari_oku()["geri_test"]
    from src import veri_kopyasi as vk

    def _fiyat_indir():
        evren = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
        return tg.uzun_veri_toplam(evren, "2016-01-01")
    (fiyatlar, endeks_tam, enflasyon, katki_tam, bilgi), _ = vk.al("agirlik_fiyat", _fiyat_indir)
    fiyatlar = {k: v for k, v in fiyatlar.items() if len(v)}
    idx_tam = endeks_tam.index
    kapanis_tam = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx_tam)
    tutar_tam = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx_tam, columns=kapanis_tam.columns)
    tutar_ort_tam = tutar_tam.rolling(26, min_periods=13).mean()
    katki_tam = katki_tam.reindex(index=idx_tam, columns=kapanis_tam.columns).fillna(0.0)
    verim_tam = katki_tam.rolling(52, min_periods=1).sum()
    mom_tam = momentum_6_1(kapanis_tam)
    spek_tam = spekulatif(kapanis_tam).fillna(False)

    # Test bölümü 2025 sonunda kesilir (2026 kilitli)
    idx = idx_tam[idx_tam <= BIT]
    endeks = endeks_tam.loc[idx]
    kapanis = kapanis_tam.loc[idx]
    getiri = kapanis.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(-0.6, 1.5)
    katki = katki_tam.loc[idx]
    toplam = tg.toplam_getiri(getiri, katki)
    tufe = enflasyon.reindex(idx, method="ffill")
    tutar_ort = tutar_ort_tam.loc[idx]

    def _diger_indir():
        faiz = None
        try:
            f = bp.TCMB().history("policy", period="max")
            sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
            faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna()
            faiz.index = pd.to_datetime(faiz.index).tz_localize(None)
            faiz = faiz.sort_index()
        except Exception as e:
            print(f"[uyari] politika faizi: {e}", file=sys.stderr)
        fon_kod, fon = katilim_fonu.seri(kural.get("nakit_fon_kodu") or "otomatik", "2016-01-01")
        altin = None
        try:
            altin = at._gunluk_haftalik(bp.FX("gram-altin").history(start="2016-01-01")["Close"])
        except Exception as e:
            print(f"[uyari] gram altın: {e}", file=sys.stderr)
        return faiz, fon_kod, fon, altin
    (faiz, fon_kod, fon, altin), _ = vk.al("agirlik_diger", _diger_indir)
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    altin = altin.reindex(idx, method="ffill") if altin is not None else None

    R = at.tutma_getirisi(toplam, dict(st.CIKISLAR), fon_r)
    w_end = pd.DataFrame(0.0, index=idx, columns=kapanis.columns)
    for t in idx:
        ev = at.likit_evren(tutar_ort, kapanis, t, LIKIT)
        if ev:
            v = tutar_ort.loc[t, ev]
            w_end.loc[t, ev] = (v / v.sum()).values
    bist_tr = tg.endeks_toplam(endeks, katki, w_end.shift(1))
    fon_seri = (1 + fon_r).cumprod()
    vg = pd.DataFrame({"hisse": bist_tr.pct_change(fill_method=None), "fon": fon_r,
                       **({"altin": altin.pct_change(fill_method=None)} if altin is not None else {})}, index=idx)
    karisim_hedef = at.KARISIM if altin is not None else {"hisse": 0.75, "fon": 0.25}
    ocak = at.dengeleme_tarihleri(idx, BAS, BIT, aylar=(1,))
    karisim = at.varlik_dagilimi(vg, {t: karisim_hedef for t in [idx[idx.searchsorted(BAS - pd.Timedelta(days=7))]] + ocak})
    kiyaslar = {"BIST 100 (toplam getiri, tahmini)": bist_tr, "BIST 100 (fiyat)": endeks,
                "%60 hisse / %20 altın / %20 fon": karisim, "Katılım fonu (vergi sonrası)": fon_seri}

    def kiyas_olc(bas, bit):
        return {k: at.olc(v, tufe, bas, bit) for k, v in kiyaslar.items()}

    # Karar tarihleri, evrenler, mali veri
    tarihler = karar_tarihleri(idx, BAS, BIT)
    evrenler = {t: at.likit_evren(tutar_ort, kapanis, t, LIKIT) for t in tarihler}
    son_t = idx_tam[-1]
    bist100 = set()
    try:
        bist100 = {c["symbol"] for c in bp.Index("XU100").components}
    except Exception as e:
        print(f"[uyari] BIST 100 üyeleri: {e}", file=sys.stderr)
    dis_evren = at.likit_evren(tutar_ort_tam, kapanis_tam, son_t, DIS_LIKIT)
    gerekli = sorted({k for ev in evrenler.values() for k in ev} | bist100 | set(dis_evren))
    son = tt.aciklanmis_son_ceyrek(date.today())
    ceyrekler, (y, c) = [], MALI_BAS
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    mali = {}
    for k in gerekli:
        try:
            mali[k] = tt.mali_veri(k, ceyrekler)
        except Exception as e:
            print(f"[uyari] {k} mali veri: {type(e).__name__}", file=sys.stderr)
    kar = kar_yonu_serisi(mali, tarihler + [son_t]).reindex(columns=kapanis_tam.columns)
    olc_df = {"temettu": verim_tam, "momentum": mom_tam, "kar_yonu": kar}
    kar_kapsam = float(np.mean([kar.loc[t, evrenler[t]].notna().mean() for t in tarihler])) if tarihler else 0.0

    # Sınanan karışımlar + bilgi satırları + bugünkü birleşik puan (C)
    rng = np.random.default_rng(at.TOHUM)
    n_deneme, v_sr = dg.deneme_sayisi() + len(KARISIMLAR), dg.sharpe_varyansi("6 ay")
    alt_bist = [at.olc(bist_tr, tufe, a, b) for _, a, b in ALT_DONEMLER]
    k_ana = kiyas_olc(BAS, BIT)
    bolumler, ozet, sonuclar = [], [], {}
    for ad, agirlik in KARISIMLAR.items():
        secim = secimler(agirlik, tarihler, evrenler, olc_df, spek_tam)
        s = at.portfoy(R, secim, fon_r)
        ev_r = {t: uygun_evren(evrenler[t], spek_tam.loc[t]) for t in tarihler}
        rastgele = [at.portfoy(R, at.rastgele_secimler(ev_r, secim, rng), fon_r) for _ in range(at.RASTGELE_ADET)]
        o_s = at.olc(s, tufe, BAS, BIT)
        alt = [(at.olc(s, tufe, a, b), ab) for (_, a, b), ab in zip(ALT_DONEMLER, alt_bist)]
        hk = at.hedef_karari(o_s, k_ana["BIST 100 (toplam getiri, tahmini)"], k_ana["%60 hisse / %20 altın / %20 fon"],
                             k_ana["Katılım fonu (vergi sonrası)"], alt)
        bec = at.beceri(s, rastgele, BAS, BIT)
        fazla = dg.fazla_getiri(s, tufe, BAS, BIT, ay=6)
        dg.deneme_kaydet(TEST_ADI, ad, "6 ay", fazla)
        sonuc = at.karar(hk[0], bec)
        sonuclar[ad] = (sonuc, o_s["yillik"])
        altlar = at.tablo([{"Alt dönem": n, "Strateji": at._y(a["yillik"]), "BIST 100 toplam": at._y(b["yillik"])}
                           for (n, _, _), (a, b) in zip(ALT_DONEMLER, alt)])
        bolumler.append(at.bolum(ad, "Ağırlıklar: " + ", ".join(f"{OLCUT_ADI[k]} %{v*100:.1f}" for k, v in agirlik.items())
                                 + "; en likit 100, spekülatifler hariç, ilk 10, yılda dört dengeleme.", BAS, BIT,
                                 {ad: o_s, **k_ana}, hk, bec, dg.dsr_md(ad, dg.deflated_sharpe(fazla, n_deneme, v_sr)))
                        + "\n\n" + altlar)
        ozet.append({"Karışım": ad, "Sonuç": sonuc, "Yıllık": at._y(o_s["yillik"]), "Yıllık reel": at._y(o_s["reel"]),
                     "Rastgele yüzdelik": at._y(bec["yuzdelik"], False) if bec else "–",
                     "2019-21": at._y(alt[0][0]["yillik"]), "2022-25": at._y(alt[1][0]["yillik"])})

    bilgi_satir = []
    esas = pd.DataFrame(index=idx)
    try:
        esas = st.uygulama_verisi(fiyatlar, idx, LIKIT, enflasyon=enflasyon)["esas"]
    except Exception as e:
        print(f"[uyari] esas faaliyet verisi: {type(e).__name__}: {e}", file=sys.stderr)
    esas = esas.reindex(index=idx, columns=kapanis.columns)
    mom26 = kapanis.pct_change(26, fill_method=None).sub(endeks.pct_change(26), axis=0)
    bilgi_kurallar = {ad: secimler(w, tarihler, evrenler, olc_df, spek_tam) for ad, w in BILGI.items()}
    bilgi_kurallar["C. Bugünkü birleşik puan (aynı takvimle)"] = {
        t: at.sec_birlesik(mom26.loc[t], verim_tam.loc[t], esas.loc[t], evrenler[t], spek_tam.loc[t],
                           set(evrenler[t][:30])) for t in tarihler}
    for ad, secim in bilgi_kurallar.items():
        o = at.olc(at.portfoy(R, secim, fon_r), tufe, BAS, BIT)
        bilgi_satir.append({"Seri": ad, "Yıllık": at._y(o["yillik"]), "Yıllık reel": at._y(o["reel"]),
                            "12 ayda reel %10+": at._y(o["acik_fark"], False), "En büyük düşüş": at._y(o["dusus"])})
    for ad, o in k_ana.items():
        bilgi_satir.append({"Seri": ad, "Yıllık": at._y(o["yillik"]), "Yıllık reel": at._y(o["reel"]),
                            "12 ayda reel %10+": at._y(o["acik_fark"], False), "En büyük düşüş": at._y(o["dusus"])})

    # Takip listesi (ön kayıt: yalnız geçen karışımla)
    secilen = secim_karari(sonuclar)
    eski = pd.read_csv(ESKI_LISTE) if ESKI_LISTE.exists() else pd.DataFrame(columns=["kod", "bolum", "skor"])
    if secilen:
        agirlik = KARISIMLAR[secilen]
        aday = sorted((bist100 | set(dis_evren)) - {k for k in kapanis_tam.columns if bool(spek_tam.loc[son_t].get(k, False))})
        aday = [k for k in aday if k in kapanis_tam.columns]
        olc_son = {a: olc_df[a].loc[son_t] for a in agirlik}
        puan = puanla(olc_son, agirlik, aday)
        siralar = {a: olc_son[a].reindex(aday).rank(pct=True) for a in agirlik}
        y100, ydis = liste_kur(puan, bist100, dis_evren)
        liste_md = (f"Testi geçen karışım: **{secilen}**. Veri günü {son_t:%d.%m.%Y}. Sıra = aday evren içindeki "
                    f"yüzdelik (yüksek iyi). Canlı liste kullanıcı onayı olmadan değişmez.\n\n"
                    + liste_tablosu(eski, y100, ydis, siralar, agirlik, puan))
        cikti = KOK / "data" / "takip" / f"aday_liste_{date.today().isoformat()}.csv"
        cikti.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([{"kod": k, "bolum": b, "puan": round(float(puan[k]), 4),
                       **{OLCUT_ADI[a]: (None if pd.isna(siralar[a].get(k)) else round(float(siralar[a][k]), 3)) for a in agirlik}}
                      for b, ks in (("BIST 100", y100), ("BIST 100 dışı", ydis)) for k in ks]).to_csv(cikti, index=False)
    else:
        liste_md = ("Hiçbir karışım ön kayıtlı ölçütü geçmedi. Ön kayıt gereği takip listesi ve canlı skor "
                    "**değişmedi**; yeni liste kurulmadı.")

    metin = f"""# Faktör ağırlık testi ({date.today():%d.%m.%Y})

Uzun dönem faktör testinin önerdiği iki ağırlık karışımı kendi BIST hisse verimizle sınandı. Kurallar ve ölçütler
sonuçlardan önce kaydedildi (config/on_kayit.yaml, agirlik_testi, 12.12.2026; ayrıntı `src/agirlik_testi.py` başında).
Dönem {BAS:%m.%Y} - {BIT:%m.%Y}; 2026 kullanılmadı. Getiriler temettü dahil. Bilgi amaçlıdır, yatırım tavsiyesi değildir.

## Özet

{at.tablo(ozet)}

Takip listesi için seçilen: **{secilen or 'yok (liste değişmez)'}**.

## Karışımlar

{chr(10).join(b + chr(10) + chr(10) for b in bolumler)}
## Bilgi: aynı takvimle diğer seriler (karar ölçütü değil)

{at.tablo(bilgi_satir)}

## Takip listesi: eski ve yeni yan yana

{liste_md}

## Veri ve sınırlar

- **Dönem kısa:** kâr sürprizi 8 çeyreklik geçmiş istiyor ve mali arşiv 2016Q3'ten başlıyor; bu yüzden hisse düzeyinde
  "son 10 yıl"ın ancak 2019-2025 kısmı sınanabildi (yılda 4 dengeleme, {len(tarihler)} karar).
- **Kâr yönü kapsamı:** karar günlerinde evrendeki hisselerin ortalama %{kar_kapsam*100:.0f}'inde kâr yönü hesaplanabildi;
  eksik olanlar orta sıra (0,5) aldı.
- **M2 örneklem içi:** M2 ağırlıkları 2016-2025 JKP verisiyle bulundu; JKP tüm Türk hisselerini kapsadığı için bu dönem
  M2 için bağımsız değil. M1 için 2022-2025 bağımsızdır. Asıl bağımsız kanıt 10.12.2026 sonrası ileri izlemedir.
- **Hayatta kalma:** borsadan çıkanlar dahil (2015 sonundan beri bülten arşivi), ayrılışta %30 kayıp.
- **Fon:** {('gerçek fon ' + str(fon_kod) + ' verisi ve öncesi') if fon is not None else 'gerçek fon verisi yok;'} politika faizinin %85'i, stopaj sonrası.
- Deflated Sharpe bilgi içindir; deneme sayısı {n_deneme}.

Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
    ek = f"_{os.environ['KOSU_ADI']}" if os.environ.get("KOSU_ADI") else ""
    yol = KOK / "raporlar" / f"agirlik_testi{ek}_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    kisa = [f"Ağırlık testi ({date.today()}{', banka nominal' if os.environ.get('BANKA_NOMINAL') == '1' else ''}):"]
    kisa += [f"{r['Karışım']}: {r['Sonuç']}; yıllık {r['Yıllık']}, rastgele yüzdelik {r['Rastgele yüzdelik']}" for r in ozet]
    kisa += [f"Bilgi {r['Seri']}: yıllık {r['Yıllık']}, düşüş {r['En büyük düşüş']}" for r in bilgi_satir]
    kisa += [vk.satir(), "Yatırım tavsiyesi değildir."]
    (KOK / "raporlar" / f"agirlik_testi{ek}_ozet_{date.today().isoformat()}.txt").write_text("\n".join(kisa) + "\n",
                                                                                           encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
