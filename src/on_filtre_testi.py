"""Takip listesi ön filtreleri testi (ön kayıt config/on_kayit.yaml 'on_filtre', 15.12.2026, sonuçtan önce).

src/model_testi.py SADECE=ONFILTRE çağırır; veri model_testi'nin sabit kopyasından. Taban B0 canlıya yakın
(reel günlük işlem >= 50 mn TL, piyasa değeri >= 5 mlr TL ya da en likit 100, skor >= 3,5, bıçak ve spekülatif
hariç). Varyantlar tek değişiklik: H25, H15 (hacim eşiği), M (piyasa değeri şartı yok), F3 (faaliyet zararı
filtresi yok), F5 (bıçaklar girebilir), F6 (spekülatifler girebilir). Ölçü takip listesi (eşit ağırlık, çeyreklik).
Rastgele: B0 listesine varyantın eklediği sayı kadar, filtrenin dışarıda bıraktığı havuzdan rastgele / sektör eşli.
Çıktı: raporlar/on_filtre_ozet_<tarih>.txt. Yatırım tavsiyesi değildir.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at

KOK = Path(__file__).resolve().parent.parent
MN = 1e6
PUAN_EVRENI_TL = 15 * MN
TABAN_HACIM_TL = 50 * MN
MIN_PD_TL = 5_000 * MN
ESIK = 3.5
KAYMA = ((50 * MN, 0.0), (25 * MN, 0.006), (10 * MN, 0.012), (0.0, 0.020))   # reel günlük işlem -> ek gidiş-dönüş
VARYANTLAR = ("H25", "H15", "M", "F3", "F5", "F6")
ADAY_ESIK = {"H25": 0.975, "H15": 0.975}   # aynı soruda yarışan iki eşik; diğerleri %95


def reel_carpan(enflasyon: pd.Series, t) -> float:
    """t gününün TL'sini verideki son TÜFE ayının TL'sine çeviren çarpan."""
    e = enflasyon.dropna()
    once = e.loc[:t]
    if once.empty or e.empty:
        return 1.0
    return float(e.iloc[-1] / once.iloc[-1])


def ek_kayma(gunluk_tl: float | None) -> float:
    if gunluk_tl is None or pd.isna(gunluk_tl):
        return KAYMA[-1][1]
    for alt, ek in KAYMA:
        if gunluk_tl >= alt:
            return ek
    return KAYMA[-1][1]


def liste(df: pd.DataFrame, evren: list[str], skor: str = "skor", spek: str | None = "spek",
          bicak: bool = True) -> list[str]:
    """Evren içinde skor >= 3,5, (spek) ve (bıçak) hariç; skora göre sıralı."""
    d = df.loc[[k for k in evren if k in df.index]]
    m = pd.to_numeric(d[skor], errors="coerce") >= ESIK
    if spek:
        m &= ~d[spek].astype(bool)
    if bicak:
        m &= ~d["bicak"].astype(bool)
    return list(pd.to_numeric(d.loc[m, skor]).sort_values(ascending=False, kind="mergesort").index)


def rastgele_ekle(taban: list[str], eklenen: list[str], havuz: list[str], harita: dict,
                  rng: np.random.Generator, sektor_esli: bool) -> list[str]:
    """Tabana, eklenen sayı kadar havuzdan rastgele (sektör eşliyse her eklenen için aynı sektörden, yoksa havuzdan)."""
    kalan = [k for k in havuz if k not in set(taban)]
    n = min(len(eklenen), len(kalan))
    if not n:
        return list(taban)
    if not sektor_esli:
        return list(taban) + list(rng.choice(kalan, size=n, replace=False))
    secilen: list[str] = []
    for e in eklenen[:n]:
        uy = [k for k in kalan if k not in secilen and harita.get(k) == harita.get(e)]
        if not uy:
            uy = [k for k in kalan if k not in secilen]
        if uy:
            secilen.append(str(rng.choice(uy)))
    return list(taban) + secilen


def sepet10(sirali: list[str], likit30: list[str]) -> dict[str, float]:
    l30 = set(likit30)
    a = [x for x in sirali if x in l30][:6]
    b = [x for x in sirali if x not in l30][:4]
    return {x: 0.1 for x in a + b}


def _y(v, isaret=True):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"%{v * 100:+.1f}" if isaret else f"%{v * 100:.0f}"


def calistir(c: dict) -> int:
    """c: model_testi.main yerelleri (a_tar, ev100, kapanis_tam, tutar_ort_tam, enflasyon, tufe, mali, pay,
    harita, fo, verim_tam, kurallar, Rg, fon_r, mali_al, pd_al, kesit_skor, rng, ozet, SINAV_BAS, BIT, LIKIT30)."""
    from src import dogruluk as dg
    from src import veri_kopyasi as vk

    satir: list[str] = []
    a_tar = c["a_tar"]
    if not dg.kayitli_mi("on_filtre"):
        satir.append("Ön filtre testi: ön kayıt yok, koşulmadı.")
        return _yaz(satir, c)
    if len(a_tar) < 8:
        satir.append(f"Ön filtre testi: yetersiz karar günü ({len(a_tar)}), sonuç yok.")
        return _yaz(satir, c)
    kapanis, tutar, enf = c["kapanis_tam"], c["tutar_ort_tam"], c["enflasyon"]
    ev100, harita, rng = c["ev100"], c["harita"], c["rng"]
    son = kapanis.ffill().iloc[-1]

    # Veri kontrolü: son tarihte hacim dağılımı ve LINK
    dolu = tutar.notna().sum(axis=1)
    t_son = dolu[dolu >= min(100, int(dolu.max()))].index.max()
    g_son = tutar.loc[t_son] / 5 * reel_carpan(enf, t_son)
    link = g_son.get("LINK")
    satir.append(f"Veri kontrolü ({t_son.date()}, son TÜFE ayı parası): günlük işlem >= 50 / 25 / 15 mn TL hisse "
                 f"{int((g_son >= 50 * MN).sum())} / {int((g_son >= 25 * MN).sum())} / {int((g_son >= 15 * MN).sum())}; "
                 f"LINK {('%.0f mn TL' % (link / MN)) if link is not None and pd.notna(link) else 'yok'} "
                 "(beklenen ~16-22).")

    gunluk, carp, puan_ev = {}, {}, {}
    for t in a_tar:
        carp[t] = reel_carpan(enf, t)
        g = tutar.loc[t] / 5 * carp[t]
        g = g[kapanis.loc[t].reindex(g.index).notna()]
        gunluk[t] = g
        puan_ev[t] = sorted(set(g.index[g >= PUAN_EVRENI_TL]) | set(ev100[t]))
    eksik = sorted({k for ev in puan_ev.values() for k in ev} - set(c["mali"]))

    def _ek_indir():
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=6) as h:
            m = dict(h.map(c["mali_al"], eksik))
            p = {k: v for k, v in h.map(c["pd_al"], eksik) if v}
        return m, p

    (m_ek, p_ek), _ = vk.al("onfiltre_mali_ek", _ek_indir)
    mali = {**c["mali"], **m_ek}
    pay = {**c["pay"], **p_ek}
    kur = c["kurallar"]
    kur_f3 = {**kur, "on_filtre": {**kur["on_filtre"], "faaliyet_zarari_son_4_ceyrek": True}}

    secim = {v: {} for v in ("B0",) + VARYANTLAR}
    havuz = {v: {} for v in VARYANTLAR}
    ek, b_say, n_ev = {}, {}, {v: [] for v in ("B0", "H25", "H15", "M")}
    for t in a_tar:
        ev = puan_ev[t]
        df = c["kesit_skor"](t, ev, mali, pay, kapanis, c["fo"], c["verim_tam"], harita, kur)
        d3 = c["kesit_skor"](t, ev, mali, pay, kapanis, c["fo"], c["verim_tam"], harita, kur_f3)
        df["skor_f3"], df["spek_f3"] = d3["skor"], d3["spek"]
        g = gunluk[t].reindex(df.index)
        pdr = pd.Series({k: (kapanis.at[t, k] / son[k] * pay[k] * carp[t])
                         if pay.get(k) and pd.notna(kapanis.at[t, k]) and son.get(k) else np.nan for k in df.index})
        e100 = set(ev100[t])

        def evren(h, pd_sarti=True):
            return [k for k in df.index if g.get(k, 0) >= h and (not pd_sarti or k in e100 or pdr.get(k, 0) >= MIN_PD_TL)]

        u0 = evren(TABAN_HACIM_TL)
        evr = {"B0": u0, "H25": evren(25 * MN), "H15": evren(15 * MN), "M": evren(TABAN_HACIM_TL, False)}
        for v in n_ev:
            n_ev[v].append(len(evr[v]))
        b0 = liste(df, u0)
        secim["B0"][t] = b0
        secim["H25"][t] = liste(df, evr["H25"])
        secim["H15"][t] = liste(df, evr["H15"])
        secim["M"][t] = liste(df, evr["M"])
        secim["F3"][t] = liste(df, u0, "skor_f3", "spek_f3")
        secim["F5"][t] = liste(df, u0, bicak=False)
        secim["F6"][t] = liste(df, u0, spek=None)
        s0 = set(u0)
        havuz["H25"][t] = [k for k in evr["H25"] if k not in s0]
        havuz["H15"][t] = [k for k in evr["H15"] if k not in s0]
        havuz["M"][t] = [k for k in evr["M"] if k not in s0]
        havuz["F3"][t] = [k for k in u0 if pd.isna(df.at[k, "skor"]) and pd.notna(df.at[k, "skor_f3"])]
        havuz["F5"][t] = [k for k in u0 if bool(df.at[k, "bicak"])]
        havuz["F6"][t] = [k for k in u0 if bool(df.at[k, "spek"])]
        ek[t] = {k: ek_kayma(g.get(k)) for k in df.index}
        b_say[t] = len(b0)

    Rg, fon_r, tufe, BIT, SINAV = c["Rg"], c["fon_r"], c["tufe"], c["BIT"], c["SINAV_BAS"]
    bas = a_tar[0]

    def calis(s):
        return at.portfoy(Rg, s, fon_r, ek_maliyet=ek)

    def olc(s):
        return at.olc(s, tufe, bas, BIT), at.olc(s, tufe, SINAV, BIT)

    s_b0 = calis(secim["B0"])
    ob, obs = olc(s_b0)
    sp_b0 = at.yillik(calis({t: sepet10(secim["B0"][t], ev100[t][:c["LIKIT30"]]) for t in a_tar}), bas, BIT)
    satir.append(f"Ön filtre testi (ön kayıt on_filtre, {bas.date()}-2025, {len(a_tar)} karar; takip listesi eşit "
                 f"ağırlık, az işlem görene ek kayma). B0: ort. {np.mean(list(b_say.values())):.1f} hisse, evren "
                 f"{np.mean(n_ev['B0']):.0f}; yıllık {_y(ob['yillik'])}, sınav {_y(obs['yillik'])}, en büyük düşüş "
                 f"{_y(ob['dusus'])}; sepet {_y(sp_b0)}.")
    for v in VARYANTLAR:
        eklenen = {t: [k for k in secim[v][t] if k not in set(secim["B0"][t])] for t in a_tar}
        farkli = sum(bool(x) for x in eklenen.values())
        ort_ek = np.mean([len(x) for x in eklenen.values()])
        if not farkli:
            satir.append(f"{v}: ETKİSİZ (hiçbir karar gününde B0'dan farklı liste yok).")
            continue
        s_v = calis(secim[v])
        ov, ovs = olc(s_v)
        sp_v = at.yillik(calis({t: sepet10(secim[v][t], ev100[t][:c["LIKIT30"]]) for t in a_tar}), bas, BIT)

        def ge(a, b, pay_=0.0):
            return a is not None and b is not None and a >= b - pay_ - 1e-12
        s1, s2 = ge(ov["yillik"], ob["yillik"]), ge(ovs["yillik"], obs["yillik"])
        s3 = ge(ov["dusus"], ob["dusus"], 0.02)
        yuz = {}
        for esli in (False, True):
            yr = []
            for _ in range(at.RASTGELE_ADET):
                sc = {t: rastgele_ekle(secim["B0"][t], eklenen[t], havuz[v][t], harita, rng, esli) for t in a_tar}
                y = at.yillik(calis(sc), bas, BIT)
                if y is not None:
                    yr.append(y)
            yuz[esli] = float((np.array(yr) < ov["yillik"]).mean()) if yr and ov["yillik"] is not None else None
        karar_y = min(x for x in yuz.values() if x is not None) if any(x is not None for x in yuz.values()) else None
        esik = ADAY_ESIK.get(v, 0.95)
        if not (s1 and s2 and s3):
            sonuc = "ELENDİ (şart tutmadı)"
        elif karar_y is not None and karar_y >= esik:
            sonuc = "CANLIYA ADAY"
        elif karar_y is not None and karar_y >= 0.90:
            sonuc = "İZLEMEDE"
        else:
            sonuc = "ELENDİ"
        ev_bilgi = f", evren {np.mean(n_ev[v]):.0f}" if v in n_ev else ""
        satir.append(f"{v}: {sonuc}. Eklenen ort. {ort_ek:.1f} hisse ({farkli} karar){ev_bilgi}; yıllık "
                     f"{_y(ov['yillik'])}, sınav {_y(ovs['yillik'])}, düşüş {_y(ov['dusus'])}; şartlar "
                     f"{''.join('✓' if x else '✗' for x in (s1, s2, s3))}; rastgele {_y(yuz[False], False)}, "
                     f"sektör eşli {_y(yuz[True], False)} (eşik %{esik * 100:g}); sepet {_y(sp_v)}.")
    satir.append(f"Eksik mali tablo indirilen {len(eksik)} hisse ({len(m_ek)} alındı). Altman Z ve 20 gün hacim alanı "
                 "geçmişte yok. Varyant denenmez.")
    return _yaz(satir, c)


def _yaz(satir: list[str], c: dict) -> int:
    from src import veri_kopyasi as vk

    ozet = c.get("ozet") or []
    satir += [ozet[0] if ozet else "", vk.satir(), "Yatırım tavsiyesi değildir."]
    (KOK / "raporlar").mkdir(exist_ok=True)
    (KOK / "raporlar" / f"on_filtre_ozet_{date.today().isoformat()}.txt").write_text("\n".join(satir) + "\n",
                                                                                   encoding="utf-8")
    print("\n".join(satir))
    return 0
