"""Hisse sayfasındaki "Şirket ne iş yapıyor" kutusu (yalnız bilgi; puan, takip listesi, sepet, dağılım değişmez).

Mustafa 15.12.2026: "Hem kutuyu ekle". İçerik: KAP faaliyet konusu (kısa), tek çeyrek satış ve brüt kâr yönü
(geçen yılın aynı çeyreğine göre, TMS 29 döneminde aynı TL birimiyle), brüt marj ve trendi, aracı kurum takibi,
varsa şirketin kendi açıkladığı yatırım ve beklenti notu (config/sirket_notlari.yaml, kaynak tarihli, elle doğrulanır).
Satışı geçen yılın aynı çeyreğiyle kıyaslıyoruz: çeyrekten çeyreğe kıyas mevsimselliği ve tek seferlik büyük
projeleri ayıramıyor (LINK 2025 3. çeyrekte düşük marjlı 744 mn TL satış yaptı; 2026'da satış düşerken brüt kâr arttı).
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import yaml

from src import tms29
from src.sirket_raporu import donem_coz

KOK = Path(__file__).resolve().parents[1]
NOT_DOSYASI = KOK / "config" / "sirket_notlari.yaml"
AZAMI_FAALIYET = 220


def faaliyet_kisa(metin: str | None, azami: int = AZAMI_FAALIYET) -> str | None:
    """KAP faaliyet konusunu tek satıra indirir: boşluklar sadeleşir, uzunsa cümle ya da kelime sınırında kesilir."""
    if not metin or not str(metin).strip():
        return None
    t = re.sub(r"\s+", " ", str(metin)).strip()
    if len(t) <= azami:
        return t
    kes = t[:azami]
    nokta = kes.rfind(". ")
    if nokta >= azami // 2:
        return kes[: nokta + 1]
    return kes[: kes.rfind(" ")].rstrip(",;:") + "…"


def _onceki_yil(d: str) -> str | None:
    q = donem_coz(d)
    return f"{q[0] - 1}Q{q[1]}" if q else None


def _reel_degisim(simdi: float | None, once: float | None, d: str, endeks: dict | None = None) -> tuple[float | None, bool]:
    """(değişim, enflasyondan arındırıldı mı). Önceki yılın tutarı TÜFE ile bu dönemin TL'sine taşınır;
    TÜFE yoksa nominal. Önceki tutar 0 ya da eksiyse oran anlamsız: None."""
    if simdi is None or once is None or pd.isna(simdi) or pd.isna(once) or once <= 0:
        return None, False
    q, q0 = donem_coz(d), donem_coz(_onceki_yil(d) or "")
    c = tms29.carpan(q, q0, endeks) if q and q0 else None
    return (simdi / (once * c) - 1, True) if c else (simdi / once - 1, False)


def gelir_ozeti(gs: pd.DataFrame, endeks: dict | None = None) -> dict | None:
    """temel_ozet.gelir_serileri çıktısından satış ve brüt kâr yönü, brüt marj. Satış yoksa (banka) None."""
    if gs is None or gs.empty or "satis" not in gs or gs["satis"].dropna().empty:
        return None
    s = gs["satis"].dropna()
    d = s.index[-1]
    once = _onceki_yil(d)
    satis, satis0 = s.iloc[-1], (gs["satis"].get(once) if once in gs.index else None)
    brut = gs["brut_kar"].get(d) if "brut_kar" in gs else None
    brut0 = gs["brut_kar"].get(once) if "brut_kar" in gs and once in gs.index else None
    o = {"donem": d, "satis": satis, "satis_0": satis0, "brut": brut, "brut_0": brut0,
         "son4": [(i, v) for i, v in s.tail(4).items()]}
    o["satis_yoy"], o["reel"] = _reel_degisim(satis, satis0, d, endeks)
    o["brut_yoy"], _ = _reel_degisim(brut, brut0, d, endeks)
    sy = gs["satis_yillik"].get(d) if "satis_yillik" in gs else None
    sy0 = gs["satis_yillik"].get(once) if "satis_yillik" in gs and once in gs.index else None
    o["satis_12a_yoy"], _ = _reel_degisim(sy, sy0, d, endeks)

    def marj(b, st):
        return b / st if b is not None and st and not pd.isna(b) and st > 0 else None
    by = gs["brut_kar_yillik"].get(d) if "brut_kar_yillik" in gs else None
    by0 = gs["brut_kar_yillik"].get(once) if "brut_kar_yillik" in gs and once in gs.index else None
    o["marj_ceyrek"], o["marj_12a"], o["marj_12a_0"] = marj(brut, satis), marj(by, sy), marj(by0, sy0)
    return o


def notlar(dosya: Path = NOT_DOSYASI) -> dict:
    try:
        return yaml.safe_load(dosya.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}


def _mn(v: float) -> str:
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:,.2f} mlr".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{v / 1e6:,.0f} mn".replace(",", ".")


def _yuzde(v: float) -> str:
    return f"%{v * 100:+.0f}".replace("%-", "−%").replace("%+", "+%")


def _yon(v: float | None) -> str:
    if v is None:
        return "–"
    return "büyüyor" if v > 0.05 else ("küçülüyor" if v < -0.05 else "yatay")


def kurum_satiri(metrik: dict | None) -> str:
    m = metrik or {}
    dag = m.get("kurum_dagilim")
    n = None
    if dag:
        try:
            n = sum(int(x) for x in str(dag).split("/"))
        except ValueError:
            n = None
    if not n and not m.get("hedef_ort"):
        return "Takip eden aracı kurum bulunamadı (hedef fiyat ve tavsiye yok)."
    parca = [f"{n} kurum takip ediyor (AL/TUT/SAT {dag})" if n else "Aracı kurum hedefi var"]
    if m.get("hedef_ort"):
        h = f"hedef ortalaması {m['hedef_ort']:.2f} TL".replace(".", ",")
        if m.get("hedef_potansiyel") is not None:
            h += f" ({_yuzde(m['hedef_potansiyel'])})"
        parca.append(h)
    return ", ".join(parca) + "."


def satirlar(kod: str, faaliyet: str | None, gs: pd.DataFrame | None, metrik: dict | None,
             endeks: dict | None = None, sirket_notlari: dict | None = None) -> dict:
    """Kutu içeriği: {'baslik_eki': kısa özet, 'satirlar': [(ad, metin)], 'not': alt yazı}."""
    out: list[tuple[str, str]] = []
    kisa = faaliyet_kisa(faaliyet)
    out.append(("Ne yapıyor", kisa or "KAP faaliyet konusu alınamadı."))
    g = gelir_ozeti(gs, endeks) if gs is not None else None
    ek = []
    if g:
        reel = "enflasyondan arındırılmış" if g["reel"] else "nominal"
        m = f"son çeyrek ({g['donem']}) {_mn(g['satis'])} TL"
        if g["satis_yoy"] is not None:
            m += f", geçen yılın aynı çeyreğine göre {_yuzde(g['satis_yoy'])} ({reel})"
        if g["satis_12a_yoy"] is not None:
            m += f"; son 12 ay {_yuzde(g['satis_12a_yoy'])}"
        out.append(("Satışlar", (f"{_yon(g['satis_yoy'])}; " if g["satis_yoy"] is not None else "") + m + "."))
        out.append(("Son 4 çeyrek satış", " · ".join(f"{d[2:]} {_mn(v)}" for d, v in g["son4"]) + " TL"))
        if g["brut"] is not None and not pd.isna(g["brut"]):
            m = f"son çeyrek {_mn(g['brut'])} TL"
            if g["brut_yoy"] is not None:
                m += f", geçen yılın aynı çeyreğine göre {_yuzde(g['brut_yoy'])}"
            out.append(("Brüt kâr", (f"{_yon(g['brut_yoy'])}; " if g["brut_yoy"] is not None else "") + m + "."))
        if g["marj_ceyrek"] is not None:
            m = f"son çeyrek %{g['marj_ceyrek'] * 100:.0f}"
            if g["marj_12a"] is not None:
                m += f", son 12 ay %{g['marj_12a'] * 100:.0f}"
                if g["marj_12a_0"] is not None:
                    fark = (g["marj_12a"] - g["marj_12a_0"]) * 100
                    m += (f" (bir yıl önce %{g['marj_12a_0'] * 100:.0f}, "
                          f"{'yükseliyor' if fark > 2 else ('düşüyor' if fark < -2 else 'yatay')})")
            out.append(("Brüt marj", m + "."))
            ek.append(f"brüt marj %{(g['marj_12a'] or g['marj_ceyrek']) * 100:.0f}")
        if g["satis_yoy"] is not None:
            ek.insert(0, f"satış {_yuzde(g['satis_yoy'])}")
    else:
        out.append(("Satışlar", "Banka ve finans şirketlerinde satış ve brüt marj yerine faiz/prim geliri raporlanır; "
                                "Temel sekmesine bakın."))
    out.append(("Aracı kurum", kurum_satiri(metrik)))
    n = (sirket_notlari if sirket_notlari is not None else notlar()).get(kod) or {}
    if n.get("yatirim"):
        out.append(("Şirketin açıklaması", f"{n['yatirim']} (Kaynak: {n.get('kaynak', 'KAP')})"))
    return {"baslik_eki": " · ".join(ek), "satirlar": out,
            "not": "Yalnız bilgi; puana, takip listesine ve sepete girmez. Kaynak: KAP faaliyet konusu, mali tablolar "
                   "(yıl başından birikimli rakamlar tek çeyreğe çevrilir)."}
