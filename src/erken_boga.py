"""Erken boğa B2 (ön kayıt: config/on_kayit.yaml, erken_boga_b2, 13.12.2026).

B1'in (model_testi, dagilim_ek) kayıtlı asıl hali: üç koşuldan en az ikisi. (b) yabancı net hisse alımı
pozitife döndü: EVDS ödemeler dengesi aylık seri (gizli depo data/evds_makro.csv), ay sonu + 45 gün gecikme.
model_testi.main içinden ERKEN_BOGA=1 ile çağrılır (aynı veri ve taban). Çıktı: raporlar/erken_boga_ozet_<tarih>.txt.
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at
from src import model_testi as mt

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "erken_boga_b2"
YAYIN_GUN = 45
MIN_SINYAL = 6


def akis_serisi(yol: Path | None = None) -> pd.Series:
    """Aylık yabancı net hisse alımı (milyon USD), indeks ay sonu."""
    df = pd.read_csv(yol or KOK / "data" / "evds_makro.csv", parse_dates=["Tarih"])
    s = pd.to_numeric(df.set_index("Tarih")["odemeler_hisse_akis"], errors="coerce").dropna().sort_index()
    return s


def akis_dondu(akis: pd.Series, t: pd.Timestamp, gun: int = YAYIN_GUN) -> bool:
    """t günü bilinen son 3 ayın toplamı > 0 ve ondan önceki 3 ayın toplamı <= 0."""
    bilinen = akis[akis.index + pd.Timedelta(days=gun) <= t]
    if len(bilinen) < 6:
        return False
    son, onceki = bilinen.iloc[-3:].sum(), bilinen.iloc[-6:-3].sum()
    return bool(son > 0 and onceki <= 0)


def b2_kademesi(idx, reel: pd.Series, fk_ort: pd.Series, akis: pd.Series, karar: list):
    """(haftalık kademe, açılma sayısı, sinyal serisi, koşul sayaçları)."""
    a = (reel - reel.shift(13)) < 0
    sinyal, kad, k, acilma, onceki = {}, {}, 0, 0, False
    say = {"a": 0, "b": 0, "c": 0}
    for t in karar:
        gecmis = fk_ort[fk_ort.index <= t].dropna()
        c = False
        if len(gecmis) > mt.FK_MIN_GECMIS:
            c = bool((gecmis.iloc[:-1] < gecmis.iloc[-1]).mean() <= mt.FK_UCUZ)
        ka, kb = bool(a.get(t, False)), akis_dondu(akis, t)
        say["a"] += ka
        say["b"] += kb
        say["c"] += c
        s = (ka + kb + c) >= 2
        k = min(k + 1, mt.BOGA_KADEME) if s else 0
        acilma += int(s and not onceki)
        onceki = s
        sinyal[t], kad[t] = s, k
    ks = pd.Series(kad).reindex(idx).ffill().fillna(0.0)
    return ks, acilma, pd.Series(sinyal), say


def haftalik_uyum(akis: pd.Series) -> str:
    """Veri kontrolü: haftalık seriden aylık toplam ile ödemeler dengesi aylık seri, 2020-10'dan, işaret uyumu."""
    try:
        e = pd.read_csv(KOK / "data" / "evds_ek.csv", parse_dates=["Tarih"]).set_index("Tarih")["yabanci_hisse_net"]
        e = pd.to_numeric(e, errors="coerce").dropna()
        e = e[e.index >= "2020-10-01"].resample("ME").sum()
        ortak = e.index.intersection(akis.index)
        if len(ortak) < 12:
            return f"Veri kontrolü: haftalık-aylık ortak ay {len(ortak)}, karşılaştırılamadı."
        uy = float((np.sign(e[ortak]) == np.sign(akis[ortak])).mean())
        kor = float(e[ortak].corr(akis[ortak]))
        return f"Veri kontrolü: haftalık yabancı akışı (aylığa toplanmış) ile ödemeler dengesi, {len(ortak)} ay: işaret uyumu %{uy*100:.0f}, korelasyon {kor:.2f}."
    except Exception as ex:
        return f"Veri kontrolü: haftalık seri okunamadı ({type(ex).__name__})."


def siniflandir(kos: list[bool], yzd: float | None, acilma: int) -> str:
    if not all(kos) or yzd is None or yzd < 0.90:
        return "ELENDİ"
    if yzd >= 0.95:
        return "CANLIYA ADAY" if acilma >= MIN_SINYAL else "İZLEMEDE (aday çıtası tuttu ama sinyal az)"
    return "İZLEMEDE"


def calistir(idx, vg: pd.DataFrame, faiz, K: dict, ev100: dict, tarihler: list, tufe: pd.Series, kiyas, rng,
             bp, veri_notu: str) -> int:
    from src.birlesik_test import DAGILIM, reel_faiz, rejim
    from src import dogruluk as dg

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] erken_boga_b2 için ön kayıt yok", file=sys.stderr)
        return 1
    ozet = []
    if "altin" not in vg:
        ozet.append("Gram altın verisi alınamadı; B2 sınanamadı. Sonuç yok.")
        return _yaz(ozet)
    try:
        akis = akis_serisi()
    except Exception as ex:
        ozet.append(f"Yabancı akışı verisi okunamadı ({type(ex).__name__}); B2 sınanamadı. Sonuç yok.")
        return _yaz(ozet)
    try:
        t_ay = bp.Inflation().tufe(start=mt.VERI_BAS)
        t_ay.index = pd.to_datetime(t_ay.index).tz_localize(None)
        reel = reel_faiz(faiz, pd.to_numeric(t_ay.sort_index()["YearlyInflation"], errors="coerce") / 100, idx)
    except Exception as ex:
        ozet.append(f"Reel faiz hesaplanamadı ({type(ex).__name__}); B2 sınanamadı. Sonuç yok.")
        return _yaz(ozet)

    SB, SBIT, TB, BIT = mt.SECIM_BAS, mt.SECIM_BIT, mt.SINAV_BAS, mt.BIT
    vgd = vg[["hisse", "altin", "fon"]]
    taban = {t: DAGILIM[rejim(reel.get(t))] for t in at.dengeleme_tarihleri(idx, SB, BIT)}
    fk_ort = pd.Series({t: K[t].loc[[k for k in ev100[t] if k in K[t].index], "fk"].where(lambda s: s > 0).median()
                        for t in tarihler if "fk" in K[t]})
    kademe, acilma, sinyal, say = b2_kademesi(idx, reel, fk_ort, akis, tarihler)

    def dag(kad=None):
        return at.varlik_dagilimi(vgd, mt.dag_hedefleri(idx, taban, kademe=kad))

    s_taban, s = dag(), dag(kademe)
    ys, yt = at.yillik(s, SB, SBIT), at.yillik(s, TB, BIT)
    bs_, bt_ = at.yillik(s_taban, SB, SBIT), at.yillik(s_taban, TB, BIT)
    o, o_tb = at.olc(s, tufe, TB, BIT), at.olc(s_taban, tufe, TB, BIT)
    kb_d, kk_d, kf_d = kiyas(TB, BIT)
    hk = at.hedef_karari(o, kb_d, kk_d, kf_d, None)
    n = len(kademe)
    yr = [at.yillik(dag(mt.kaydir_seri(kademe, int(k))), TB, BIT)
          for k in rng.integers(mt.DAG_MIN_KAYMA, n - mt.DAG_MIN_KAYMA, at.RASTGELE_ADET)]
    yr = np.array([v for v in yr if v is not None])
    yzd = float((yr < yt).mean()) if len(yr) and yt is not None else None
    kos = [ys is not None and bs_ is not None and ys > bs_, yt is not None and bt_ is not None and yt > bt_, hk[0]]
    sinif = siniflandir(kos, yzd, acilma)
    acik_s = [t for t, v in sinyal.items() if v]
    _y = mt._y
    s10, t10 = at.yillik(s, pd.Timestamp("2016-01-01"), BIT), at.yillik(s_taban, pd.Timestamp("2016-01-01"), BIT)
    ozet += [
        f"Erken boğa B2 (3 koşulun 2'si, yabancı akışlı): {sinif}. Ölçütler (seçim>taban / sınav>taban / hedef 1-3): "
        f"{'/'.join('✓' if k else '✗' for k in kos)}; rastgele yüzdelik {_y(yzd, False) if yzd is not None else '–'}.",
        f"Yıllık getiri: seçim 2010-07–2020 {_y(ys)} (taban {_y(bs_)}), sınav 2021-2025 {_y(yt)} (taban {_y(bt_)}), "
        f"son 10 yıl 2016-2025 {_y(s10)} (taban {_y(t10)}).",
        f"Sınav en büyük düşüş {_y(o['dusus'])} (taban {_y(o_tb['dusus'])}); 12 ayda reel %10+ {_y(o['acik_fark'], False)} "
        f"(taban {_y(o_tb['acik_fark'], False)}).",
        f"Sinyal {acilma} kez açıldı, {len(acik_s)}/{len(sinyal)} çeyrek açık (seçim {sum(1 for t in acik_s if t <= SBIT)}, "
        f"sınav {sum(1 for t in acik_s if t >= TB)}); koşul doğru olduğu çeyrek: (a) reel faiz düştü {say['a']}, "
        f"(b) yabancı akışı pozitife döndü {say['b']}, (c) F/K ucuz {say['c']}.",
        "Açık çeyrekler: " + (", ".join(f"{t.year}-{t.month:02d}" for t in acik_s) or "yok"),
        haftalik_uyum(akis),
        f"Veri: yabancı akışı EVDS ödemeler dengesi aylık {akis.index.min():%Y-%m}–{akis.index.max():%Y-%m} "
        f"({len(akis)} ay, ay sonu + {YAYIN_GUN} gün gecikme); CDS yok. {veri_notu}",
        "B1 (a ve c birlikte) 12.12.2026'da geçmemişti; B2 kayıtlı asıl tanımdır, tek varyant, sonuçtan sonra ayar yok.",
        "Yatırım tavsiyesi değildir.",
    ]
    return _yaz(ozet)


def _yaz(ozet: list[str]) -> int:
    (KOK / "raporlar").mkdir(exist_ok=True)
    (KOK / "raporlar" / f"erken_boga_ozet_{date.today().isoformat()}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0
