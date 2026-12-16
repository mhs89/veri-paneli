"""Beklenti takvimi (16.12.2026, Mustafa: "beklenti takvimini de oluşturman gerekir").

Özet'te yalnız bilgi: sıradaki PPK tarihleri, TCMB Piyasa Katılımcıları Anketi (PKA) beklentileri ve bunlardan çıkan
beklenen reel faizin dengeleme günlerindeki yolu. Dağılım kuralı değişmez.

Tanım dağılım kuralıyla aynı (src/birlesik_test.reel_faiz, birlesik_strateji._reel_faiz):
    reel faiz = o günkü politika faizi − o gün bilinen son yıllık TÜFE (bir önceki ayın).
Beklenen reel faiz = beklenen politika faizi − o ay için beklenen yıllık TÜFE. Ara aylar anket noktaları arasında
doğrusal ara değerlemeyle bulunur (varsayım; yıllık enflasyon baz etkisiyle düz inmez).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
PPK_DOSYA = KOK / "config" / "ppk_takvimi.yaml"
YAKIN_PUAN = 0.005   # eşiğe 0,5 puandan yakınsa "sınırda" yazılır


def ppk_takvimi(yol: Path = PPK_DOSYA) -> dict:
    import yaml

    with open(yol, encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    d["kararlar"] = sorted(date.fromisoformat(str(t)) for t in d.get("kararlar") or [])
    if d.get("aciklanan_son"):
        d["aciklanan_son"] = date.fromisoformat(str(d["aciklanan_son"]))
    return d


def _ay_sonu(yil: int, ay: int) -> pd.Timestamp:
    yil, ay = yil + (ay - 1) // 12, (ay - 1) % 12 + 1
    return pd.Timestamp(yil, ay, 1) + pd.offsets.MonthEnd(0)


def anket_evds(df: pd.DataFrame | None) -> dict | None:
    """EVDS PKA tablosunun (evds.beklenti_takvim_seriler) son satırı -> anket sözlüğü (oranlar yüzde)."""
    if df is None or df.empty:
        return None
    d = df.dropna(how="all")
    if d.empty:
        return None
    s = d.iloc[-1]
    v = lambda k: (float(s[k]) if k in s and pd.notna(s[k]) else None)
    t = pd.Timestamp(d.index[-1])
    return {"anket": f"{t.year}-{t.month:02d}",
            "tufe": {"yil_sonu": v("tufe_yil_sonu"), "12_ay": v("tufe_12a"), "gelecek_yil_sonu": v("tufe_gyil_sonu"),
                     "24_ay": v("tufe_24a")},
            "faiz": {"ilk_toplanti": v("faiz_ilk"), "ikinci_toplanti": v("faiz_ikinci"),
                     "ucuncu_toplanti": v("faiz_ucuncu"), "yil_sonu": v("faiz_yil_sonu"), "12_ay": v("faiz_12a"),
                     "gelecek_yil_sonu": v("faiz_gyil_sonu"), "24_ay": v("faiz_24a")},
            "kaynak": "EVDS (TCMB Piyasa Katılımcıları Anketi)"}


def toplanti_beklentileri(anket: dict, kararlar: list[date], bugun: date) -> list[dict]:
    """Anketteki ilk/ikinci/üçüncü toplantı beklentisini PPK tarihlerine eşler. İlk toplantı = anket ayında ya da
    sonrasındaki ilk PPK. Geçmiş toplantılar dönüşte yer almaz (kararı belli)."""
    y, a = (int(x) for x in anket["anket"].split("-"))
    sonra = [t for t in kararlar if t >= date(y, a, 1)]
    fz = anket.get("faiz") or {}
    out = []
    for t, k in zip(sonra, ("ilk_toplanti", "ikinci_toplanti", "ucuncu_toplanti")):
        if t > bugun:
            out.append({"tarih": t, "beklenti": fz.get(k)})
    return out


def _seri(noktalar: list[tuple[pd.Timestamp, float | None]]) -> pd.Series:
    s = pd.Series({pd.Timestamp(t): v for t, v in noktalar if v is not None}, dtype=float)
    return s[~s.index.duplicated(keep="last")].sort_index()


def _ara(s: pd.Series, t: pd.Timestamp) -> float | None:
    """t anındaki doğrusal ara değer; t son noktadan sonraysa None (tahmin yok)."""
    if s.empty or t > s.index[-1]:
        return None
    if t <= s.index[0]:
        return float(s.iloc[0])
    birlesik = s.reindex(s.index.union([t])).interpolate(method="time")
    return float(birlesik.loc[t])


def beklenen_yol(anket: dict, faiz_simdi: float | None, tufe_son: tuple[pd.Timestamp, float] | None,
                 kararlar: list[date], bugun: date, adet: int = 4) -> list[dict]:
    """Sıradaki dengeleme günlerinde (1 Ocak / 1 Temmuz) beklenen politika faizi, o gün bilinecek yıllık TÜFE
    (bir önceki ay) ve beklenen reel faiz. Oranlar ondalık (0,36). Anket ufku (24 ay) dışında kalan gün dönmez."""
    y, a = (int(x) for x in anket["anket"].split("-"))
    fz, tf = anket.get("faiz") or {}, anket.get("tufe") or {}
    yuz = lambda x: None if x is None else x / 100
    faiz_n = [(pd.Timestamp(bugun), faiz_simdi)]
    faiz_n += [(pd.Timestamp(d["tarih"]), yuz(d["beklenti"])) for d in toplanti_beklentileri(anket, kararlar, bugun)]
    faiz_n += [(_ay_sonu(y, 12), yuz(fz.get("yil_sonu"))), (_ay_sonu(y, a + 12), yuz(fz.get("12_ay"))),
               (_ay_sonu(y + 1, 12), yuz(fz.get("gelecek_yil_sonu"))), (_ay_sonu(y, a + 24), yuz(fz.get("24_ay")))]
    faiz_n = [(t, v) for t, v in faiz_n if t >= pd.Timestamp(bugun)]
    tufe_n = [(pd.Timestamp(tufe_son[0]) + pd.offsets.MonthEnd(0), tufe_son[1])] if tufe_son else []
    tufe_n += [(_ay_sonu(y, 12), yuz(tf.get("yil_sonu"))), (_ay_sonu(y, a + 12), yuz(tf.get("12_ay"))),
               (_ay_sonu(y + 1, 12), yuz(tf.get("gelecek_yil_sonu"))), (_ay_sonu(y, a + 24), yuz(tf.get("24_ay")))]
    fs, ts = _seri(faiz_n), _seri(tufe_n)
    yol = []
    t = date(bugun.year, 7, 1) if bugun.month < 7 else date(bugun.year + 1, 1, 1)
    while len(yol) < adet:
        f = _ara(fs, pd.Timestamp(t))
        tufe_ay = _ay_sonu(t.year, t.month - 1)
        e = _ara(ts, tufe_ay)
        if f is None or e is None:
            break
        yol.append({"tarih": t, "faiz": f, "tufe": e, "tufe_ay": tufe_ay.date(), "reel": f - e})
        t = date(t.year, 7, 1) if t.month == 1 else date(t.year + 1, 1, 1)
    return yol


def esik_gecisi(yol: list[dict], reel_simdi: float | None) -> dict | None:
    """Beklenen yolda dağılım bandının ilk değiştiği dengeleme günü; değişmiyorsa None."""
    from src.birlesik_test import rejim

    simdi = rejim(reel_simdi)
    for n in yol:
        if rejim(n["reel"]) != simdi:
            return {"tarih": n["tarih"], "eski": simdi, "yeni": rejim(n["reel"]), "reel": n["reel"]}
    return None


def sinirda(yol: list[dict]) -> list[dict]:
    """Beklenen reel faizi bir eşiğe (%0 ya da %5) 0,5 puandan yakın olan dengeleme günleri."""
    from src.birlesik_test import ESIK_EKSI, ESIK_YUKSEK

    return [n for n in yol if min(abs(n["reel"] - ESIK_YUKSEK), abs(n["reel"] - ESIK_EKSI)) < YAKIN_PUAN]


AY_AD = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
BANT = {"yuksek": "%5 ve üstü", "normal": "%0 ile %5 arası", "eksi": "eksi"}


def _y(v: float | None, b: int = 1) -> str:
    return "—" if v is None else f"%{v * 100:.{b}f}".replace(".", ",")


def _puan(v: float) -> str:
    return f"{abs(v) * 100:.1f}".replace(".", ",")


def metin(anket: dict | None, ft: tuple | None, ppk: dict, bugun: date) -> list[str]:
    """Özet'teki açılır bölümün satırları (markdown). ft = birlesik_strateji.faiz_ve_tufe() sonucu."""
    from src.birlesik_test import DAGILIM, rejim

    sat: list[str] = []
    kararlar = ppk.get("kararlar") or []
    gelecek = [t for t in kararlar if t > bugun]
    tb = {d["tarih"]: d["beklenti"] for d in toplanti_beklentileri(anket, kararlar, bugun)} if anket else {}
    if gelecek:
        sat.append("**Sıradaki PPK kararları:** " + ", ".join(
            f"{t:%d.%m.%Y}" + (f" (anket beklentisi %{tb[t]:.2f})".replace(".", ",") if tb.get(t) is not None else "")
            for t in gelecek))
    son = ppk.get("aciklanan_son")
    if son and son < date(bugun.year + 1, 12, 31):
        sat.append(f"TCMB {son:%d.%m.%Y} sonrasındaki toplantı tarihlerini henüz açıklamadı.")
    if not anket:
        sat.append("TCMB Piyasa Katılımcıları Anketi okunamadı; beklenen reel faiz hesaplanamadı.")
        return sat
    y, a = (int(x) for x in anket["anket"].split("-"))
    tf, fz = anket.get("tufe") or {}, anket.get("faiz") or {}
    p = lambda v: "—" if v is None else f"%{v:.2f}".replace(".", ",")
    sat.append(f"**Anket ({AY_AD[a - 1]} {y}):** yıllık TÜFE beklentisi yıl sonu {p(tf.get('yil_sonu'))}, "
               f"12 ay sonra {p(tf.get('12_ay'))}, 24 ay sonra {p(tf.get('24_ay'))}; politika faizi yıl sonu "
               f"{p(fz.get('yil_sonu'))}, 12 ay sonra {p(fz.get('12_ay'))}, 24 ay sonra {p(fz.get('24_ay'))}.")
    if ft is None:
        sat.append("Bugünkü politika faizi ya da TÜFE alınamadı; beklenen reel faiz yolu hesaplanamadı.")
        return sat
    faiz, (tufe_ay, tufe) = ft
    reel = faiz - tufe
    yol = beklenen_yol(anket, faiz, (tufe_ay, tufe), kararlar, bugun)
    if yol:
        sat.append("**Dengeleme günlerinde beklenen reel faiz:**")
        for n in yol:
            hisse = DAGILIM[rejim(n["reel"])]["hisse"]
            sat.append(f"- {AY_AD[n['tarih'].month - 1]} {n['tarih'].year}: faiz {_y(n['faiz'])} − "
                       f"{AY_AD[n['tufe_ay'].month - 1]} TÜFE {_y(n['tufe'])} = **{_y(n['reel'])}** "
                       f"({BANT[rejim(n['reel'])]}, hisse {_y(hisse, 0)})")
        g = esik_gecisi(yol, reel)
        if g:
            sat.append(f"Beklentiler tutarsa bant ilk kez **{AY_AD[g['tarih'].month - 1]} {g['tarih'].year}** "
                       f"dengelemesinde değişir: {BANT[g['eski']]} → {BANT[g['yeni']]} (hisse "
                       f"{_y(DAGILIM[g['eski']]['hisse'], 0)} → {_y(DAGILIM[g['yeni']]['hisse'], 0)}).")
        else:
            sat.append("Beklentiler tutarsa anketin ufku içinde bant değişmiyor.")
        yakin = sinirda(yol)
        if yakin:
            sat.append("Eşiğe 0,5 puandan yakın: " + ", ".join(
                f"{AY_AD[n['tarih'].month - 1]} {n['tarih'].year} ({_y(n['reel'])})" for n in yakin)
                + ". Beklentilerden küçük bir sapma geçişi bir dönem öne ya da geriye alabilir.")
    on_bakis = fz.get("12_ay") is not None and tf.get("12_ay") is not None
    sat.append(f"Tanım dağılım kuralıyla aynı: politika faizi − bilinen son yıllık TÜFE. Bugün {_y(faiz, 2)} − "
               f"{AY_AD[tufe_ay.month - 1]} TÜFE {_y(tufe, 2)} = {_y(reel)}."
               + (f" \"Politika faizi − 12 ay sonrası enflasyon beklentisi\" ayrı bir ölçü (bugün "
                  f"{_y(faiz - tf['12_ay'] / 100)}); kural onunla test edilmedi." if on_bakis else ""))
    return sat
