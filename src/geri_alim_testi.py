"""Ön kayıt geri_alim (Mustafa 15.12.2026 'Geri alım testini ekle').

KAP arama API'sinden 2013-2025 pay geri alım bildirimleri toplanır (data/geri_alim_kap.csv), her hissenin 180 gün
aradan sonraki ilk bildirimi olaydır. Olaydan sonraki 26 hafta (ana) ve 52 hafta (bilgi) toplam getirisi, aynı hafta
rastgele ve sektör eşli rastgele hisselerle ve TÜFE ile kıyaslanır. Ölçütler config/on_kayit.yaml'da. Yalnız rapor.

    python -m src.geri_alim_testi   -> raporlar/geri_alim_ozet_<tarih>.txt
"""
from __future__ import annotations

import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "data" / "geri_alim_kap.csv"
URL = "https://www.kap.org.tr/tr/api/disclosure/members/byCriteria"
BAS_GUN, BIT_GUN = date(2013, 1, 1), date(2025, 12, 31)
PENCERE_GUN, SINIR = 3, 2000
ARA_GUN = 180
H_ANA, H_BILGI = 26, 52
ANA = (pd.Timestamp("2016-01-01"), pd.Timestamp("2025-06-30"))
ANA52_BIT = pd.Timestamp("2024-12-31")
BILGI = (pd.Timestamp("2013-01-01"), pd.Timestamp("2015-12-31"))
VERI_BIT = pd.Timestamp("2025-12-31")
RASTGELE = 500
DISLA = ("borçlanma", "tahvil", "bono", "kira sertifika", "fon")
DALGA = ((2016, 7), (2018, 8), (2020, 3))


def _kucuk(m) -> str:
    return (m or "").replace("İ", "i").replace("I", "ı").lower()


def geri_alim_mi(subject, summary) -> bool:
    m = _kucuk(subject) + " | " + _kucuk(summary)
    return "geri al" in m and not any(d in m for d in DISLA)


def kayitlari_ayikla(liste: list[dict]) -> list[dict]:
    out = []
    for x in liste:
        if not geri_alim_mi(x.get("subject"), x.get("summary")):
            continue
        kodlar = [k.strip() for k in str(x.get("stockCodes") or "").replace(";", ",").split(",") if k.strip()]
        for k in kodlar:
            out.append({"kod": k, "tarih": x.get("publishDate"), "no": x.get("disclosureIndex"),
                        "konu": x.get("subject"), "ozet": (x.get("summary") or "")[:200]})
    return out


def _istek(c, a: date, b: date, deneme_sayisi: int = 4) -> list[dict] | None:
    govde = {"fromDate": a.isoformat(), "toDate": b.isoformat(), "mkkMemberOidList": []}
    for deneme in range(deneme_sayisi):
        try:
            r = c.post(URL, json=govde, timeout=60, headers={
                "Content-Type": "application/json", "Accept": "application/json",
                "Origin": "https://www.kap.org.tr", "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"})
            if r.status_code == 200:
                d = r.json()
                return d if isinstance(d, list) else []
        except Exception:
            pass
        time.sleep(3 * (deneme + 1))
    return None


PENCERE_DOSYA = KOK / "data" / "geri_alim_kap_pencereler.csv"   # alınan pencereler: yeniden koşu yalnız eksikleri ister


def _pencereler() -> list[tuple[date, date]]:
    out, a = [], BAS_GUN
    while a <= BIT_GUN:
        out.append((a, min(a + timedelta(days=PENCERE_GUN - 1), BIT_GUN)))
        a += timedelta(days=PENCERE_GUN)
    return out


def topla(gecis: int = 4) -> tuple[pd.DataFrame, dict]:
    """Eksik pencereleri toplar; önceki koşuların kaydı (DOSYA + PENCERE_DOSYA) varsa üstüne ekler.
    Başarısız pencereler artan beklemeyle `gecis` tur yeniden denenir."""
    from borsapy._providers.kap import get_kap_provider
    c = get_kap_provider()._client
    tamam = set()
    if PENCERE_DOSYA.exists():
        tamam = set(pd.read_csv(PENCERE_DOSYA)["bas"].astype(str))
    eski = pd.read_csv(DOSYA) if DOSYA.exists() and tamam else pd.DataFrame(columns=["kod", "tarih", "no", "konu", "ozet"])
    kayit, say = [], {"pencere": 0, "basarisiz": 0, "bolunen": 0}
    yigin = [p for p in _pencereler() if p[0].isoformat() not in tamam]
    say["onceden"] = len(tamam)
    for tur in range(gecis):
        kalan = []
        while yigin:
            a, b = yigin.pop(0)
            liste = _istek(c, a, b, 2 if tur == 0 else 4)
            time.sleep(0.7 + 2.0 * tur)
            if liste is None:
                kalan.append((a, b))
                continue
            if len(liste) >= SINIR and b > a:
                say["bolunen"] += 1
                orta = a + (b - a) // 2
                yigin[:0] = [(a, orta), (orta + timedelta(days=1), b)]
                continue
            kayit += kayitlari_ayikla(liste)
            tamam.add(a.isoformat())
            if len(tamam) % 100 == 0:
                _kaydet(eski, kayit, tamam)
        if not kalan:
            break
        yigin = kalan
        time.sleep(30)
    tum = len(_pencereler())
    eksik = [p for p in _pencereler() if p[0].isoformat() not in tamam]
    say["pencere"], say["basarisiz"] = tum, len(eksik)
    return _kaydet(eski, kayit, tamam), say


def _kaydet(eski: pd.DataFrame, kayit: list[dict], tamam: set) -> pd.DataFrame:
    df = pd.concat([eski, pd.DataFrame(kayit, columns=["kod", "tarih", "no", "konu", "ozet"])], ignore_index=True)
    df = df.drop_duplicates(["kod", "no"])
    DOSYA.parent.mkdir(exist_ok=True)
    df.to_csv(DOSYA, index=False)
    pd.DataFrame({"bas": sorted(tamam)}).to_csv(PENCERE_DOSYA, index=False)
    return df


def olaylar(df: pd.DataFrame, ara: int = ARA_GUN) -> pd.DataFrame:
    d = df.copy()
    d["zaman"] = pd.to_datetime(d["tarih"], format="%d.%m.%Y %H:%M:%S", errors="coerce")
    d = d.dropna(subset=["zaman"]).sort_values(["kod", "zaman"])
    onceki = d.groupby("kod")["zaman"].shift(1)
    yeni = onceki.isna() | ((d["zaman"] - onceki) > pd.Timedelta(days=ara))
    return d[yeni].reset_index(drop=True)


def giris_indeksi(idx: pd.DatetimeIndex, zaman: pd.Timestamp) -> int | None:
    i = int(idx.searchsorted(pd.Timestamp(zaman.date()), side="right"))
    return i if i < len(idx) else None


def ileri_getiri(R: pd.DataFrame, h: int) -> pd.DataFrame:
    C = np.log1p(R.clip(lower=-0.99)).cumsum()
    return np.expm1(C.shift(-h) - C)


def _y(v, isaret=True):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"%{v*100:+.1f}" if isaret else f"%{v*100:.0f}"


def sinif(kosul: bool, yzd: float | None) -> str:
    if not kosul or yzd is None or yzd < 0.90:
        return "ELENDİ"
    return "CANLIYA ADAY" if yzd >= 0.95 else "İZLEMEDE"


def kiyas(ol: pd.DataFrame, F: pd.DataFrame, evren_maske: pd.DataFrame, harita: dict, rng) -> tuple[float, float, float, float]:
    """Dönüş: (olay ortalaması, rastgele yüzdelik, sektör eşli yüzdelik, rastgele ortanca)."""
    Fv = F.to_numpy()
    kol = {k: j for j, k in enumerate(F.columns)}
    gercek = float(np.mean([Fv[i, kol[k]] for i, k in zip(ol["i"], ol["kod"])]))
    havuz, sek = [], []
    for i, k in zip(ol["i"], ol["kod"]):
        ev = np.where(evren_maske.iloc[i].to_numpy() & ~np.isnan(Fv[i]))[0]
        ev = ev[ev != kol[k]]
        havuz.append(ev)
        sk = harita.get(k)
        es = np.array([j for j in ev if sk is not None and harita.get(F.columns[j]) == sk], dtype=int)
        sek.append(es if len(es) else ev)
    r1, r2 = [], []
    for _ in range(RASTGELE):
        r1.append(np.mean([Fv[i, h[rng.integers(len(h))]] for i, h in zip(ol["i"], havuz) if len(h)]))
        r2.append(np.mean([Fv[i, h[rng.integers(len(h))]] for i, h in zip(ol["i"], sek) if len(h)]))
    return gercek, float(np.mean(np.array(r1) < gercek)), float(np.mean(np.array(r2) < gercek)), float(np.median(r1))


def main() -> int:
    import borsapy as bp

    from src import adil_test as at
    from src import dogruluk as dg
    from src import model_testi as mt
    from src import sinyal_testi as st
    from src import toplam_getiri as tg
    from src import veri_kopyasi as vk
    from src import vergi
    from src.temel_skor import kurallari_oku

    if not dg.kayitli_mi("geri_alim"):
        print("[hata] geri_alim için ön kayıt yok", file=sys.stderr)
        return 1
    gun = date.today().isoformat()
    (KOK / "raporlar").mkdir(exist_ok=True)
    DOSYA.parent.mkdir(exist_ok=True)
    ozet: list[str] = []

    ham, say = topla()
    oran_basarisiz = say["basarisiz"] / say["pencere"] if say["pencere"] else 1.0
    ol = olaylar(ham)

    kural = kurallari_oku()["geri_test"]

    def _fiyat_indir():
        ev = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
        f, e, enf, kat, bil = tg.uzun_veri_toplam(ev, "2008-01-01")
        return {"evren": ev, "fiyatlar": f, "endeks": e, "enflasyon": enf, "katki": kat, "bilgi": bil,
                "cikislar": dict(st.CIKISLAR)}

    def _yok():
        raise RuntimeError("sektör haritası kopyası yok")

    paket, _ = vk.al("model_fiyat", _fiyat_indir)
    faiz, fon_kod, fon, _a = vk.al("model_diger", lambda: mt._faiz_fon_altin(bp, kural))[0]
    try:
        harita = vk.al("model_mali", _yok)[0][2] or {}
    except Exception:
        harita = {}
    st.CIKISLAR.update(paket["cikislar"])
    endeks = paket["endeks"]
    idx = endeks.index[endeks.index <= VERI_BIT]
    fiyatlar = {k: v[v.index <= VERI_BIT] for k, v in paket["fiyatlar"].items() if len(v)}
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx)
    katki = paket["katki"].reindex(index=idx, columns=kapanis.columns).fillna(0.0)
    tufe = paket["enflasyon"].reindex(idx, method="ffill")
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    getiri = kapanis.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(-0.6, 1.5)
    R = at.tutma_getirisi(tg.toplam_getiri(getiri, katki), dict(st.CIKISLAR), fon_r)
    maske = kapanis.notna()

    ol["i"] = [giris_indeksi(idx, z) for z in ol["zaman"]]
    ol = ol.dropna(subset=["i"])
    ol["i"] = ol["i"].astype(int)
    ol["giris"] = idx[ol["i"].to_numpy()]
    fiyatli = ol[[k in maske.columns and bool(maske.iloc[i][k]) for i, k in zip(ol["i"], ol["kod"])]]
    dusen = len(ol) - len(fiyatli)

    F26, F52 = ileri_getiri(R, H_ANA), ileri_getiri(R, H_BILGI)
    T26 = (tufe.shift(-H_ANA) / tufe - 1)
    T52 = (tufe.shift(-H_BILGI) / tufe - 1)
    a26 = fiyatli[(fiyatli["giris"] >= ANA[0]) & (fiyatli["giris"] <= ANA[1])]
    a26 = a26[[pd.notna(F26.iat[i, F26.columns.get_loc(k)]) for i, k in zip(a26["i"], a26["kod"])]]
    a52 = a26[a26["giris"] <= ANA52_BIT]
    a52 = a52[[pd.notna(F52.iat[i, F52.columns.get_loc(k)]) for i, k in zip(a52["i"], a52["kod"])]]
    b26 = fiyatli[(fiyatli["giris"] >= BILGI[0]) & (fiyatli["giris"] <= BILGI[1])]
    b26 = b26[[pd.notna(F26.iat[i, F26.columns.get_loc(k)]) for i, k in zip(b26["i"], b26["kod"])]]

    veri = (f"Veri: KAP arama API'si 2013–2025, pencere {say['pencere']} (önceki koşulardan {say['onceden']}), alınamayan {say['basarisiz']} (%{oran_basarisiz*100:.1f}), "
            f"bölünen {say['bolunen']}; bildirim {len(ham)}, olay {len(ol)}, fiyatı olmayan {dusen}; fiyat sabit kopya, temettü dahil.")
    if oran_basarisiz > 0.05:
        ozet += [f"Geri alım testi: VERİ HATASI (başarısız KAP penceresi %{oran_basarisiz*100:.1f}), sonuç yok.", veri]
        return _yaz(ozet, gun, vk)
    if len(a26) < 30:
        ozet += [f"Geri alım testi: VERİ YETERSİZ (ana dönemde {len(a26)} olay), sınıf yok.", veri]
        return _yaz(ozet, gun, vk)

    rng = np.random.default_rng(2026)
    g26, p1, p2, med26 = kiyas(a26, F26, maske, harita, rng)
    g52, q1, q2, med52 = kiyas(a52, F52, maske, harita, rng) if len(a52) >= 30 else (None, None, None, None)
    t26 = float(np.nanmean(T26.iloc[a26["i"]].to_numpy()))
    t52 = float(np.nanmean(T52.iloc[a52["i"]].to_numpy())) if len(a52) else None
    kosul = g26 > t26 and g52 is not None and t52 is not None and g52 > t52
    karar = sinif(kosul, min(p1, p2))
    dalga = a26[[(z.year, z.month) in DALGA for z in a26["zaman"]]]
    dalgasiz = a26.drop(dalga.index)
    gd, pd1, _pd2, _ = kiyas(dalgasiz, F26, maske, harita, rng) if len(dalgasiz) >= 30 else (None, None, None, None)
    gb, pb1, _pb2, _ = kiyas(b26, F26, maske, harita, rng) if len(b26) >= 10 else (None, None, None, None)
    sektorlu = float(np.mean([harita.get(k) is not None for k in a26["kod"]])) if harita else 0.0
    yillar = a26["giris"].dt.year.value_counts().sort_index()
    ozet += [
        f"Geri alım (ön kayıt geri_alim): {karar}; 26 hafta (≈6 ay) olay ortalaması {_y(g26)} vs TÜFE {_y(t26)}, "
        f"rastgele yüzdelik {_y(p1, False)}, sektör eşli {_y(p2, False)} ({len(a26)} olay, 2016–2025/6).",
        f"52 hafta (≈12 ay, bilgi): olay ortalaması {_y(g52)} vs TÜFE {_y(t52)}, rastgele {_y(q1, False)}, "
        f"sektör eşli {_y(q2, False)} ({len(a52)} olay). Rastgele ortanca 26h {_y(med26)}, 52h {_y(med52)}.",
        f"SPK genel izin dalgaları (07/2016, 08/2018, 03/2020) olayların {len(dalga)}'i; hariç 26h ortalama {_y(gd)}, rastgele {_y(pd1, False)}.",
        f"Bilgi 2013–2015 (hayatta kalma yanlılığı): 26h ortalama {_y(gb)}, rastgele {_y(pb1, False)} ({len(b26)} olay).",
        f"Olay sayısı yıllara göre: {', '.join(f'{y}:{n}' for y, n in yillar.items())}; sektörü bilinen %{sektorlu*100:.0f}.",
        veri,
    ]
    return _yaz(ozet, gun, vk)


def _yaz(ozet: list[str], gun: str, vk) -> int:
    ozet = ozet + [vk.satir(), "Canlıya onaysız geçmez. Yatırım tavsiyesi değildir."]
    (KOK / "raporlar" / f"geri_alim_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
