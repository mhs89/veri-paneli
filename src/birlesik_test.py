"""Birleşik strateji testi (8 Ara 2026, kullanıcı onayı). Kurallar sonuca bakılmadan önce sabitlendi; tek seferlik test.

Dağılım (her Ocak ve Temmuz'un ilk haftasında, yılda iki kez dengeleme; arada ağırlıklar fiyatla kayar):
  reel faiz = TCMB politika faizi − yıllık TÜFE (TÜFE ~1 ay gecikmeyle bilinir)
  reel faiz < 0            : %70 hisse, %15 altın, %15 katılım fonu
  0 ≤ reel faiz < 5 puan   : %60 hisse, %20 altın, %20 katılım fonu (temel dağılım)
  reel faiz ≥ 5 puan       : %40 hisse, %20 altın, %40 katılım fonu
Hisse tarafı: bugünkü BIST 100 üyeleri, spekülatifler hariç (6 ayda +%100 veya yıllık oynaklık > %70).
  Puan = üç sıranın ortalaması: 26 haftalık göreceli güç (momentum), son 12 ay temettü verimi, esas faaliyet kârı payı
  (o gün açıklanmış son bilanço). Eksik veri orta sıra (0,5) sayılır.
  10 hisse eşit ağırlık: en yüksek puanlı 6 hisse BIST 30'dan, 4 hisse BIST 30 dışındaki BIST 100'den.
Katılım fonu: TEFAS verisi olan dönemde gerçek fon; öncesinde politika faizinin %85'i yaklaşık getiri olarak alınır
(yalnızca ölçü; para faize girmez).

Ölçüt (önceden): 6 aylık dönemlerin ≥%60'ında enflasyonu reel %5+, takvim yıllarının ≥%60'ında reel %10+ yenmek;
en büyük düşüş BIST 100'den en az 5 puan az; yıllık getiri basit %60/20/20'den yüksek; aynı dağılımla rastgele 10 hisse
seçen 300 portföyün en az %90'ından iyi; 2026'da BIST 100 ve basit %60/20/20'nin gerisinde kalmamak.

    python -m src.birlesik_test -> raporlar/birlesik_test_<tarih>.md
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
REFERANS = (pd.Timestamp("2020-01-01"), pd.Timestamp("2025-12-31"))
MALIYET = 0.004              # değişen payın gidiş-dönüş maliyeti
FON_VEKIL_ORAN = 0.85
DAGILIM = {"eksi": {"hisse": 0.70, "altin": 0.15, "fon": 0.15},
           "normal": {"hisse": 0.60, "altin": 0.20, "fon": 0.20},
           "yuksek": {"hisse": 0.40, "altin": 0.20, "fon": 0.40}}
SABIT = DAGILIM["normal"]


# ----------------------------------------------------------------- kurallar
def reel_faiz(faiz: pd.Series | None, tufe_yillik: pd.Series | None, idx: pd.DatetimeIndex) -> pd.Series:
    if faiz is None or tufe_yillik is None:
        return pd.Series(np.nan, index=idx)
    f = faiz[~faiz.index.duplicated(keep="last")].sort_index()
    if f.median() > 1:
        f = f / 100
    t = tufe_yillik[~tufe_yillik.index.duplicated(keep="last")].sort_index()
    f = f.reindex(idx, method="ffill")
    t = t.reindex(idx, method="ffill").shift(4)
    return f - t


ESIK_EKSI, ESIK_YUKSEK = 0.0, 0.05   # reel faiz sınırları: < 0 eksi, >= %5 yüksek


def rejim(r: float | None) -> str:
    if r is None or pd.isna(r):
        return "normal"
    return "eksi" if r < ESIK_EKSI else ("yuksek" if r >= ESIK_YUKSEK else "normal")


def puanla(adaylar: list[str], momentum: pd.Series, temettu: pd.Series, esas: pd.Series) -> pd.Series:
    df = pd.DataFrame({"m": momentum.reindex(adaylar), "t": temettu.reindex(adaylar), "e": esas.reindex(adaylar)})
    sira = df.rank(pct=True).fillna(0.5)
    return sira.mean(axis=1)


def hisse_sec(puan: pd.Series, bist30: set[str], n30: int = 6, n_diger: int = 4) -> list[str]:
    p = puan.sort_values(ascending=False)
    a = [k for k in p.index if k in bist30][:n30]
    b = [k for k in p.index if k not in bist30][:n_diger]
    secim = a + b
    if len(secim) < n30 + n_diger:                         # bir tarafta yeterli aday yoksa diğerinden tamamla
        secim += [k for k in p.index if k not in secim][: n30 + n_diger - len(secim)]
    return secim


def simule(getiri: pd.DataFrame, hedefler: dict[pd.Timestamp, dict[str, float]]) -> pd.Series:
    """Haftalık. Dengeleme günü kapanışında hedef ağırlıklar kurulur, ertesi haftadan itibaren fiyatla kayar."""
    v, pay, sonuc = 1.0, {}, []
    for t, r in getiri.iterrows():
        pay = {k: x * (1 + (r[k] if k in r and pd.notna(r[k]) else 0.0)) for k, x in pay.items()}
        v = sum(pay.values()) if pay else v
        if t in hedefler:
            h = hedefler[t]
            yeni = {k: w * v for k, w in h.items() if w > 0}
            degisim = sum(abs(yeni.get(k, 0) - pay.get(k, 0)) for k in set(yeni) | set(pay)) / max(v, 1e-12)
            v *= 1 - degisim * MALIYET / 2
            pay = {k: w * v for k, w in h.items() if w > 0}
        sonuc.append(v)
    return pd.Series(sonuc, index=getiri.index)


def kapili_hedefler(hedefler: dict[pd.Timestamp, dict[str, float]], kapi_acik: pd.Series,
                    idx: pd.DatetimeIndex) -> dict[pd.Timestamp, dict[str, float]]:
    """Kapı varyantı (10.12.2026 ön kayıt; config/kurallar.yaml piyasa_rejimi.dagilima_uygula):
    dengeleme günü piyasa kapısı kapalıysa (BIST 100 40 haftalık basit ortalamanın altında) hisse payı katılım
    fonunda bekler; bir sonraki dengelemeye kadar kapının açıldığı ilk hafta o dengelemenin hedefi kurulur.
    Kapı sonradan kapanırsa eldeki hisseler satılmaz (mevcutlar tutulur)."""
    tarihler = sorted(hedefler)
    sonuc: dict[pd.Timestamp, dict[str, float]] = {}
    for i, t in enumerate(tarihler):
        h = hedefler[t]
        if bool(kapi_acik.get(t, True)):
            sonuc[t] = h
            continue
        hisse = sum(w for k, w in h.items() if k not in ("altin", "fon"))
        sonuc[t] = {"altin": h.get("altin", 0.0), "fon": h.get("fon", 0.0) + hisse}
        bit = tarihler[i + 1] if i + 1 < len(tarihler) else None
        sonra = [d for d in idx if d > t and (bit is None or d < bit) and bool(kapi_acik.get(d, False))]
        if sonra:
            sonuc[sonra[0]] = h
    return sonuc


def kapi_karari(kapisiz: dict, kapili: dict) -> tuple[bool, list[tuple[str, bool]]]:
    """Ön kayıtlı karar (10.12.2026): kapı dağılıma ancak 2020-2025'te hiçbir ana ölçütte kapısızdan kötü değilse bağlanır."""
    def d(o, k):
        return o.get(k) if o.get(k) is not None and pd.notna(o.get(k)) else -np.inf
    kos = [
        ("Yıllık getiri kapısızdan düşük değil", d(kapili, "Yıllık getiri") >= d(kapisiz, "Yıllık getiri")),
        ("6 ayda enflasyonu %5+ yendiği dönem oranı kapısızdan düşük değil",
         d(kapili, "6 ayda enflasyonu %5+ yendiği dönem") >= d(kapisiz, "6 ayda enflasyonu %5+ yendiği dönem")),
        ("12 ayda enflasyonu %10+ yendiği yıl oranı kapısızdan düşük değil",
         d(kapili, "12 ayda enflasyonu %10+ yendiği yıl") >= d(kapisiz, "12 ayda enflasyonu %10+ yendiği yıl")),
    ]
    return all(v for _, v in kos), kos


# ----------------------------------------------------------------- değerlendirme
def olc(s: pd.Series, tufe: pd.Series | None, bas: pd.Timestamp, bit: pd.Timestamp) -> dict:
    from src.fikir_testi import degerlendir
    b = pd.Series(1.0, index=s.index)
    r = degerlendir("x", s, b, tufe, bas, bit)
    return {k: r.get(k) for k in ("Yıllık getiri", "En büyük düşüş", "6 ayda enflasyonu %5+ yendiği dönem",
                                   "12 ayda enflasyonu %10+ yendiği yıl")}


def olcutler(st: dict, bist: dict, sabit: dict, yuzdelik: float, st26: float, bist26: float, sabit26: float) -> list[tuple[str, bool]]:
    return [
        ("6 aylık dönemlerin en az %60'ında enflasyonu reel %5+ yendi", (st["6 ayda enflasyonu %5+ yendiği dönem"] or 0) >= 0.6),
        ("Takvim yıllarının en az %60'ında enflasyonu reel %10+ yendi", (st["12 ayda enflasyonu %10+ yendiği yıl"] or 0) >= 0.6),
        ("En büyük düşüş BIST 100'den en az 5 puan az", st["En büyük düşüş"] - bist["En büyük düşüş"] >= 0.05),
        ("Yıllık getiri basit %60/20/20'den yüksek", st["Yıllık getiri"] > sabit["Yıllık getiri"]),
        ("Rastgele hisse seçen 300 portföyün en az %90'ından iyi", yuzdelik >= 0.90),
        ("2026'da BIST 100 ve basit %60/20/20'nin gerisinde kalmadı", st26 >= max(bist26, sabit26)),
    ]


# ----------------------------------------------------------------- ana akış
def main() -> int:
    from src import tms29

    tms29.yukle()  # TMS 29 dönemi çeyreklik rakamları için TÜFE (ağ yoksa düzeltmesiz)
    from src import dagilim_testi as dt
    from src import evren as ev
    from src import temel_test as tt
    from src.fikir_testi import _temettuler, dengeleme_tarihleri
    from src.geri_test import veri_hazirla
    from src.teknik_filtreler import spekulatif
    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    fiyatlar, endeks, karsilastirma, _, enflasyon = veri_hazirla({**kural, "evren_endeks": "XU100"})
    bist100 = ev.endeks_uyeleri("XU100") or set(fiyatlar)
    bist30 = ev.endeks_uyeleri("XU030")
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items() if k in bist100})
    idx = endeks.index
    kapanis = kapanis.reindex(idx)

    ser, faiz, tufe_y, _, *_ = dt.veri_topla("2019-01-01", vergi_sonrasi=False)   # vergi aşağıda uygulanır
    varlik = pd.DataFrame(ser).reindex(idx, method="ffill")
    g = pd.concat([kapanis.pct_change(fill_method=None).clip(-0.6, 1.5),
                   varlik[["altin"]].pct_change(fill_method=None)], axis=1)
    g["BIST100"] = endeks.pct_change(fill_method=None)
    fon_g = varlik["fon"].where(varlik["fon"] > 0).pct_change(fill_method=None)
    gercek_fon_bas = varlik["fon"][varlik["fon"].pct_change().abs() > 0].index.min() if "fon" in varlik else None
    f = faiz[~faiz.index.duplicated(keep="last")].sort_index() if faiz is not None else None
    vekil = None
    if f is not None:
        f = (f / 100 if f.median() > 1 else f).reindex(idx, method="ffill")
        vekil = (1 + f * FON_VEKIL_ORAN) ** (1 / 52) - 1
    if gercek_fon_bas is not None and pd.notna(gercek_fon_bas):
        g["fon"] = fon_g.where(idx > gercek_fon_bas, vekil if vekil is not None else 0.0)
    else:
        g["fon"] = vekil if vekil is not None else 0.0
    g = g.replace([np.inf, -np.inf], np.nan)
    from src import vergi
    VERGI = vergi.fon_orani()
    g_brut = g.copy()
    g["fon"] = vergi.net_getiri(g["fon"], VERGI)          # fon kazancından stopaj (hisse %0, altın %0)

    tarihler = dengeleme_tarihleri(idx, REFERANS[0] - pd.Timedelta(days=7))
    reel = reel_faiz(faiz, tufe_y, idx)
    spek = spekulatif(kapanis).fillna(False)
    momentum = kapanis.pct_change(26, fill_method=None).sub(endeks.pct_change(26), axis=0)

    # Temettü ve esas faaliyet payı (o tarihte bilinen)
    temettu = _temettuler(sorted(kapanis.columns))
    son = tt.aciklanmis_son_ceyrek(date.today())
    ceyrekler, (y, c) = [], (2018, 1)
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    mali = {}
    for k in kapanis.columns:
        try:
            mali[k] = tt.mali_veri(k, ceyrekler)
        except Exception as e:
            print(f"[uyari] {k} bilanço: {e}", file=sys.stderr)

    hedefler, random_hedefler, sabit_hedef, satirlar = {}, [], {}, []
    rng = np.random.default_rng(7)
    rastgele_secimler = [dict() for _ in range(300)]
    for t in tarihler:
        uygun = [k for k in kapanis.columns if pd.notna(kapanis.at[t, k]) and not bool(spek.at[t, k])
                 and kapanis[k].loc[:t].notna().sum() >= 30]
        yq, cq = tt.aciklanmis_son_ceyrek(t.date())
        esas = pd.Series({k: tt.gostergeler(mali.get(k) or {}, yq, cq, None).get("esas_faaliyet_payi") for k in uygun},
                         dtype=float)
        tem = pd.Series({k: (temettu[k][(temettu[k].index <= t) & (temettu[k].index > t - pd.Timedelta(days=365))].sum()
                             / kapanis.at[t, k]) if k in temettu else np.nan for k in uygun}, dtype=float)
        puan = puanla(uygun, momentum.loc[t], tem, esas)
        secim = hisse_sec(puan, bist30)
        rj = rejim(reel.get(t))
        d = DAGILIM[rj]
        hedef = {"altin": d["altin"], "fon": d["fon"], **{k: d["hisse"] / len(secim) for k in secim}}
        hedefler[t] = hedef
        sabit_hedef[t] = {"BIST100": SABIT["hisse"], "altin": SABIT["altin"], "fon": SABIT["fon"]}
        for i in range(300):
            rs = list(rng.choice(uygun, size=min(10, len(uygun)), replace=False))
            rastgele_secimler[i][t] = {"altin": d["altin"], "fon": d["fon"], **{k: d["hisse"] / len(rs) for k in rs}}
        satirlar.append({"Tarih": f"{t:%d.%m.%Y}", "Reel faiz": reel.get(t), "Dağılım": f"%{d['hisse']*100:.0f} hisse, "
                         f"%{d['altin']*100:.0f} altın, %{d['fon']*100:.0f} fon",
                         "Hisseler": ", ".join(secim),
                         "Esas faaliyet verisi": f"%{esas.notna().mean()*100:.0f}", "Temettü verisi": f"%{tem.notna().mean()*100:.0f}"})

    from src import teknik
    kapi_acik = (endeks > teknik.ortalama_40h(endeks)).where(teknik.ortalama_40h(endeks).notna(), True)
    hedefler_kapi = kapili_hedefler(hedefler, kapi_acik, idx)
    st_kapi = simule(g, hedefler_kapi)
    st = simule(g, hedefler)
    sab = simule(g, sabit_hedef)
    st_brut, sab_brut = simule(g_brut, hedefler), simule(g_brut, sabit_hedef)
    rast = [simule(g, h) for h in rastgele_secimler]
    bist = endeks / endeks.iloc[0]

    def kes(s, a, b=None):
        q = s[(s.index >= a) & ((s.index <= b) if b is not None else True)].dropna()
        return q
    def topl(s, a, b=None):
        q = kes(s, a, b)
        return float(q.iloc[-1] / q.iloc[0] - 1) if len(q) > 2 else np.nan

    tufe = enflasyon
    o_st, o_sab, o_bist = olc(st, tufe, *REFERANS), olc(sab, tufe, *REFERANS), olc(bist, tufe, *REFERANS)
    r_ref = np.array([topl(r, *REFERANS) for r in rast])
    yuzdelik = float((r_ref < topl(st, *REFERANS)).mean())
    o26 = REFERANS[1] + pd.Timedelta(days=1)
    st26, sab26, bist26 = topl(st, o26), topl(sab, o26), topl(bist, o26)
    r26 = np.array([topl(r, o26) for r in rast])
    kos = olcutler(o_st, o_bist, o_sab, yuzdelik, st26, bist26, sab26)
    gecti = all(v for _, v in kos)

    def y(v):
        return f"%{v*100:+.0f}" if v is not None and pd.notna(v) else "–"

    o_kapi = olc(st_kapi, tufe, *REFERANS)
    kapi_gecti, kapi_kos = kapi_karari(o_st, o_kapi)
    kapali_deng = sum(1 for t in tarihler if not bool(kapi_acik.get(t, True)))

    def o(v):
        return f"%{v*100:.0f}" if v is not None and pd.notna(v) else "–"
    tablo = pd.DataFrame([
        {"Strateji": "Birleşik strateji", "Yıllık getiri": y(o_st["Yıllık getiri"]), "En büyük düşüş": y(o_st["En büyük düşüş"]),
         "6 ayda enflasyonu %5+ yendiği dönem": o(o_st["6 ayda enflasyonu %5+ yendiği dönem"]),
         "12 ayda enflasyonu %10+ yendiği yıl": o(o_st["12 ayda enflasyonu %10+ yendiği yıl"]), "2026": y(st26)},
        {"Strateji": "Basit %60 hisse / %20 altın / %20 fon", "Yıllık getiri": y(o_sab["Yıllık getiri"]),
         "En büyük düşüş": y(o_sab["En büyük düşüş"]),
         "6 ayda enflasyonu %5+ yendiği dönem": o(o_sab["6 ayda enflasyonu %5+ yendiği dönem"]),
         "12 ayda enflasyonu %10+ yendiği yıl": o(o_sab["12 ayda enflasyonu %10+ yendiği yıl"]), "2026": y(sab26)},
        {"Strateji": "BIST 100 (al-tut)", "Yıllık getiri": y(o_bist["Yıllık getiri"]), "En büyük düşüş": y(o_bist["En büyük düşüş"]),
         "6 ayda enflasyonu %5+ yendiği dönem": o(o_bist["6 ayda enflasyonu %5+ yendiği dönem"]),
         "12 ayda enflasyonu %10+ yendiği yıl": o(o_bist["12 ayda enflasyonu %10+ yendiği yıl"]), "2026": y(bist26)},
        {"Strateji": "Rastgele 10 hisse, aynı dağılım (300 portföy ortancası)",
         "Yıllık getiri": y((1 + np.nanmedian(r_ref)) ** (1 / 6) - 1), "En büyük düşüş": "–",
         "6 ayda enflasyonu %5+ yendiği dönem": "–", "12 ayda enflasyonu %10+ yendiği yıl": "–", "2026": y(np.nanmedian(r26))},
    ])
    kapi_tablo = pd.DataFrame([
        {"Strateji": ad, "Yıllık getiri": y(o_["Yıllık getiri"]), "En büyük düşüş": y(o_["En büyük düşüş"]),
         "6 ayda enflasyonu %5+ yendiği dönem": o(o_["6 ayda enflasyonu %5+ yendiği dönem"]),
         "12 ayda enflasyonu %10+ yendiği yıl": o(o_["12 ayda enflasyonu %10+ yendiği yıl"])}
        for ad, o_ in (("Birleşik (kapısız, canlıdaki)", o_st), ("Birleşik + piyasa kapısı", o_kapi))])
    kapi_md = "\n".join(f"- {'✅' if v else '❌'} {ad}" for ad, v in kapi_kos)
    vergi_tablo = pd.DataFrame([
        {"Strateji": ad, "Yıllık getiri (vergi öncesi)": y(olc(b, tufe, *REFERANS)["Yıllık getiri"]),
         "Yıllık getiri (vergi sonrası)": y(olc(n, tufe, *REFERANS)["Yıllık getiri"]),
         "2026 (vergi öncesi)": y(topl(b, o26)), "2026 (vergi sonrası)": y(topl(n, o26))}
        for ad, b, n in (("Birleşik strateji", st_brut, st), ("Basit %60/%20/%20", sab_brut, sab))])
    from src import endeks_kiyasi as ek
    ek_seri = ek.endeksler()
    son_gun = idx[-1]
    ek_st_ref = ek.kiyas(st, ek_seri, tufe, *REFERANS)
    ek_sab_ref = ek.kiyas(sab, ek_seri, tufe, *REFERANS)
    ek_st_tum = ek.kiyas(st, ek_seri, tufe, REFERANS[0], son_gun)
    donem = dt.donemler({"Birleşik": st, "Basit %60/20/20": sab, "BIST 100": bist}, tufe, REFERANS[0], idx[-1])
    for cc in donem.columns:
        if cc != "Dönem":
            donem[cc] = donem[cc].map(y)
    sec = pd.DataFrame(satirlar)
    sec["Reel faiz"] = sec["Reel faiz"].map(y)
    kos_md = "\n".join(f"- {'✅' if v else '❌'} {ad}" for ad, v in kos)
    fon_not = (f"gerçek fon verisi {gercek_fon_bas:%m.%Y}'den itibaren; öncesi politika faizinin %{FON_VEKIL_ORAN*100:.0f}'i"
               if gercek_fon_bas is not None and pd.notna(gercek_fon_bas) else "fon verisi yok; politika faizinin %85'i")
    metin = f"""# Birleşik strateji testi ({date.today():%d.%m.%Y})

Kurallar test öncesinde sabitlendi (ayrıntı `src/birlesik_test.py` başında). Tek seferlik test; sonuca göre ayar yapılmadı.
Temettü hariç fiyat getirisi. Katılım fonu: {fon_not}. Getiriler vergi sonrası: fon kazancından %{VERGI*100:.1f}
stopaj; BIST hisse alım-satım kazancı ve gram altında stopaj yok. Bilgi amaçlıdır, yatırım tavsiyesi değildir.

## Sonuç: {'ÖLÇÜTÜ GEÇTİ' if gecti else 'ölçütü geçmedi'}

{kos_md}

Rastgele portföylere göre yüzdelik: %{yuzdelik*100:.0f}.

## 2020-2025 ve 2026

{tablo.to_markdown(index=False)}

## Piyasa kapısı dağılıma bağlansın mı? (10.12.2026 ön kayıt)

Varyant: dengeleme günü BIST 100 40 haftalık basit ortalamanın altındaysa hisse payı katılım fonunda bekler, kapının
açıldığı ilk hafta hedef kurulur; kapı sonradan kapanırsa hisse satılmaz. 2020-2025'te {kapali_deng} / {len(tarihler)}
dengeleme kapı kapalıyken yapıldı. Karar kuralı (önceden): üç ölçütün hiçbirinde kapısızdan kötü değilse bağlanır.

**Sonuç: {'BAĞLANIR (dagilima_uygula: true önerilir)' if kapi_gecti else 'bağlanmaz (dagilima_uygula: false kalır)'}**

{kapi_md}

{kapi_tablo.to_markdown(index=False)}

## İkinci ölçüt: BIST 100, BIST 50 ve BIST 30'a göre (6 ve 12 ay)

Ana hedef enflasyonu açık farkla yenmek; hedef tutmasa bile strateji bu üç endeksten iyi olmalı. Her ayın başında
başlayan 6 ve 12 aylık (örtüşen) pencereler. Ölçüt: pencerelerin en az %60'ında yenmek ve ortalama farkın pozitif
olması. "Hedef tutmadığında": strateji o pencerede enflasyon hedefini kaçırdığında endeksi yine de yendi mi?
Endeksler fiyat endeksidir (temettü hariç). Bu ölçüt yukarıdaki geçti/geçmedi kararına eklenmedi; ayrı raporlanır.

**Birleşik strateji, 2020-2025:** {ek.ozet(ek_st_ref)}

{ek.md(ek_st_ref)}

**Birleşik strateji, 2020-bugün (2026 dahil):** {ek.ozet(ek_st_tum)}

{ek.md(ek_st_tum)}

**Kıyas: basit %60/20/20, 2020-2025:** {ek.ozet(ek_sab_ref)}

{ek.md(ek_sab_ref)}

## Vergi öncesi ve sonrası

{vergi_tablo.to_markdown(index=False)}

## Her 6 aylık dönem

{donem.to_markdown(index=False)}

## Her dengelemede ne seçildi

{sec.to_markdown(index=False)}

## Sınırlar

- Evren bugünkü BIST 100 ve BIST 30 üyeleridir (geçmişte endeksten çıkanlar yok).
- Hisse başı temettü bedelsiz artırımlara göre düzeltilmemiş olabilir; esas faaliyet payı bankalarda yok (orta sıra).
- Bu projede bugüne kadar çok sayıda kural denendi; tek bir iyi sonuç şans olabilir. Canlıya almak ayrı bir karardır.
"""
    (KOK / "raporlar" / f"birlesik_test_{date.today().isoformat()}.md").write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
