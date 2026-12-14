"""Etiket denetimi (Mustafa 13.12.2026: "Etiketlerimizde yanlış olmasın"; ALBRK örneği).

Örnek hisselerde uygulamanın verdiği etiketler, uygulamanın kodundan bağımsız bir hesapla yeniden bulunur:
- fiyat ölçüleri yfinance'tan (uygulama borsapy/TradingView kullanır),
- reel kâr ve bilanço sürprizi birikimli net kârdan elle (bankalar ve TMS 29 dışı dönemler; TMS 29'lu sanayi
  şirketlerinde birim çevirisi gerektiği için yalnız bilgi),
- kurallar "Etiketler ne demek?" metnindeki tanımlardan.
Eşiğe çok yakın değerler (kaynak farkı) "sınırda" sayılır, hata sayılmaz. Uyuşmazlık varsa çıkış kodu 1.
Ayrıca uygulamanın kullandığı çeyreğin kaynaktaki en yeni çeyrek olup olmadığı denetlenir.

    python -m src.etiket_denetimi   -> raporlar/etiket_denetimi_ozet_<tarih>.txt
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
ORNEK = ["ALBRK", "GARAN", "AKBNK", "THYAO", "ASELS", "BIMAS", "MAVI", "TUPRS", "SASA", "EREGL", "KCHOL", "TRGYO",
         "KONTR", "PGSUS", "FROTO"]
PAY = 0.03   # eşiğe bu kadar yakın fiyat ölçüleri "sınırda"


def bagimsiz_fiyat(k: pd.Series, e: pd.Series) -> dict:
    df = pd.concat([k, e], axis=1, keys=["k", "e"]).dropna()
    k, e = df["k"], df["e"]

    def gor(gun, bitis=0):
        if len(k) <= gun + bitis:
            return None
        a, b = -1 - bitis - gun, -1 - bitis
        return float((k.iloc[b] / k.iloc[a]) / (e.iloc[b] / e.iloc[a]) - 1)
    r = k.pct_change().tail(63)
    ort = float(k.tail(200).mean()) if len(k) >= 200 else None
    return {"gg6": gor(126), "gg12": gor(252), "gg24": gor(504), "gg36": gor(756), "gg_once": gor(504, 504),
            "oynaklik": float(k.pct_change().tail(252).std() * np.sqrt(252)),
            "sinir_gun63": int((r.abs() >= 0.095).sum()), "ort200_ustu": bool(k.iloc[-1] > ort) if ort else None,
            "ort200_fark": float(k.iloc[-1] / ort - 1) if ort else None}


def _cum(v: dict, q) -> float | None:
    x = (v.get("net") or {}).get(f"{q[0]}Q{q[1]}")
    return None if x is None or pd.isna(x) else float(x)


def tek_ceyrek(v, y, c):
    a = _cum(v, (y, c))
    if c == 1 or a is None:
        return a
    b = _cum(v, (y, c - 1))
    return None if b is None else a - b


def ttm(v, y, c):
    a = _cum(v, (y, c))
    if c == 4 or a is None:
        return a
    b, d = _cum(v, (y - 1, 4)), _cum(v, (y - 1, c))
    return None if b is None or d is None else a + b - d


def _onceki(y, c, n):
    for _ in range(n):
        y, c = (y, c - 1) if c > 1 else (y - 1, 4)
    return y, c


def surpriz(v, y, c) -> bool | None:
    son, gecen = tek_ceyrek(v, y, c), tek_ceyrek(v, *_onceki(y, c, 4))
    o4 = [tek_ceyrek(v, *_onceki(y, c, k)) for k in range(1, 5)]
    if son is None or gecen is None or None in o4:
        return None
    ort = float(np.mean(o4))
    return bool(son > 0 and (son >= 1.5 * gecen if gecen > 0 else True) and (son >= 1.3 * ort if ort > 0 else True))


def reel_kar(v, y, c, tufe: pd.Series | None) -> float | None:
    a, b = ttm(v, y, c), ttm(v, *_onceki(y, c, 4))
    if a is None or b is None or b <= 0 or tufe is None:
        return None
    if a <= 0:
        return -1.0
    son = pd.Timestamp(y, c * 3, 1) + pd.offsets.MonthEnd(0)
    t1, t0 = tufe.asof(son), tufe.asof(son - pd.DateOffset(years=1))
    return float(a / (b * t1 / t0) - 1) if t1 and t0 else None


def beklenen(f: dict, kar: float | None, sp: bool | None, sira: int | None) -> tuple[str, set[str]]:
    """'Etiketler ne demek?' tanımlarından ana ad ve yan etiketler."""
    yan = set()
    if sira is not None:
        if sira <= 30:
            if (f["gg_once"] or -9) >= 0.40 and f["gg24"] is not None and f["gg24"] <= 0:
                yan.add("Dinlenmiş büyük")
            elif (f["gg36"] or -9) >= 0.40 and (f["gg12"] or -9) >= 0:
                yan.add("Kaymağı yenmiş")
        elif sira > 100 and (f["oynaklik"] >= 0.70 or (f["gg6"] or -9) >= 1.0 or f["sinir_gun63"] >= 8):
            yan.add("Spekülatif / sert hareketli")
    if sp:
        yan.add("Bilanço sürprizi")
    if "Spekülatif / sert hareketli" in yan:
        return "Spekülatif / sert hareketli", yan
    if f["gg6"] is None or f["ort200_ustu"] is None or kar is None or kar == 0:
        return "Veri eksik", yan
    durum = "güçlü" if f["gg6"] > 0 and f["ort200_ustu"] else ("zayıf" if f["gg6"] < 0 and not f["ort200_ustu"] else "karışık")
    if kar < 0:
        return ("Düşen bıçak" if durum == "zayıf" else "Fiyat kârın önünde"), yan
    return ("Potansiyelli" if durum == "güçlü" else "Sabır isteyen"), yan


def sinirda(f: dict, kar: float | None) -> bool:
    return any(x is not None and abs(x) < PAY for x in (f.get("gg6"), f.get("ort200_fark"), kar))


TANI = {"ALBRK", "GARAN", "AKBNK"}   # en yeni çeyrek kaynakta yoksa doğrudan istek atılıp sonucu yazılır


def kaynak_tanisi(kod: str, q) -> str:
    """En yeni çeyrek arşive girmediyse İş Yatırım'a doğrudan sorar: her grup için satır sayısı / dönem sütunları
    ya da hata. Kalıcı bir şey yazmaz."""
    try:
        from borsapy._providers.isyatirim import get_isyatirim_provider
        p = get_isyatirim_provider()
    except Exception as e:
        return f"sağlayıcı yok ({type(e).__name__})"
    sonuc = []
    for grup in ("UFRS_K", "UFRS", "XI_29"):
        for donem in ([(q[0], q[1] * 3)], [(q[0], q[1] * 3), (q[0], q[1] * 3 - 3)]):
            try:
                df = p._fetch_financial_table(symbol=kod, table_name="GELIR_TABLOSU", financial_group=grup,
                                              periods=donem)
                sut = [str(c) for c in getattr(df, "columns", [])][:4]
                sonuc.append(f"{grup}/{len(donem)} dönem: {0 if df is None else len(df)} satır {sut}")
            except Exception as e:
                sonuc.append(f"{grup}/{len(donem)} dönem: {type(e).__name__}: {str(e)[:80]}")
    return "; ".join(sonuc)


def main() -> int:
    import yfinance as yf

    from src import etiketler as et
    from src import evren, tms29, veri

    tms29.yukle()
    bugun = date.today()
    try:
        sira_tum = et.piyasa_degeri_sirasi(evren.evren_verisi())
    except Exception as e:
        print(f"[uyari] evren: {e}", file=sys.stderr)
        sira_tum = {}
    tufe = None
    yol = KOK / "data" / "evds_makro.csv"
    if yol.exists():
        m = pd.read_csv(yol, parse_dates=["Tarih"]).set_index("Tarih").sort_index()
        tufe = pd.to_numeric(m.get("tufe"), errors="coerce").dropna() if "tufe" in m else None
    ey = yf.download("XU100.IS", period="5y", auto_adjust=False, progress=False)["Close"].squeeze()
    e_app = veri.endeks_gecmisi("XU100", "5y")["Close"]
    hata, sinir, satir, atla = [], [], [], []
    for kod in ORNEK:
        sira = sira_tum.get(kod)
        o = et.hisse_olcumleri(kod, e_app)
        if o is None:
            atla.append(f"{kod} (uygulama verisi yok)")
            continue
        uyg = et.tum_etiketler(dict(o), sira, None, o.get("surpriz"))
        uyg_ana, uyg_yan = uyg[0], set(uyg[1:]) - {"Değer tuzağı"}
        q = et.SON_CEYREK.get(kod)
        from src import temel_test as tt
        v = tt.mali_veri(kod, [tt.onceki(*et.son_biten_ceyrek(bugun), k) for k in range(9, -1, -1)])
        en_yeni = next((x for x in [et.son_biten_ceyrek(bugun), tt.onceki(*et.son_biten_ceyrek(bugun), 1)]
                        if _cum(v, x) is not None), None)
        if q is not None and en_yeni is not None and q != en_yeni:
            hata.append(f"{kod}: eski çeyrek ({q[0]}Q{q[1]}, kaynakta {en_yeni[0]}Q{en_yeni[1]} var)")
        son_b = et.son_biten_ceyrek(bugun)
        if _cum(v, son_b) is None and kod in TANI:
            satir.append(f"Tanı {kod} {son_b[0]}Q{son_b[1]}: {kaynak_tanisi(kod, son_b)}")
        k = yf.download(f"{kod}.IS", period="5y", auto_adjust=False, progress=False)["Close"].squeeze()
        if k is None or len(k) < 260:
            atla.append(f"{kod} (yfinance fiyatı yok)")
            continue
        f = bagimsiz_fiyat(k, ey)
        banka = v.get("_grup") in ("UFRS", "UFRS_K")
        if q and (banka or not tms29.tms29_mu(*q)):
            kar_b, sp_b = reel_kar(v, *q, tufe), surpriz(v, *q)
        else:
            kar_b, sp_b = o.get("reel_kar"), o.get("surpriz")   # TMS 29: birim çevirisi uygulamanınki
        b_ana, b_yan = beklenen(f, kar_b, sp_b, sira)
        if kar_b is not None and o.get("reel_kar") is not None and np.sign(kar_b) != np.sign(o["reel_kar"]) \
                and abs(kar_b) >= PAY:
            hata.append(f"{kod}: reel kâr işareti farklı (uygulama {o['reel_kar']:+.0%}, bağımsız {kar_b:+.0%})")
        fark = (uyg_ana != b_ana) or (uyg_yan != b_yan - {b_ana})
        not_ = (f"{kod}: uygulama {', '.join(uyg)} | bağımsız {', '.join([b_ana] + sorted(b_yan - {b_ana}))}"
                f" (çeyrek {f'{q[0]}Q{q[1]}' if q else '?'}, 6 ay endekse göre {f['gg6']:+.0%}, reel kâr "
                f"{'–' if kar_b is None else f'{kar_b:+.0%}'})")
        if fark:
            (sinir if sinirda(f, kar_b) else hata).append(not_)
        if kod == "ALBRK":
            satir.append("ALBRK: " + not_.split(": ", 1)[1])
    gecti = not hata
    ozet = [f"Etiket denetimi ({bugun}): {'GEÇTİ' if gecti else 'HATA'}; {len(ORNEK) - len(atla)} hisse bağımsız "
            f"hesapla kıyaslandı, uyuşmazlık {len(hata)}, eşiğe yakın fark {len(sinir)}.",
            *satir, *[f"HATA {h}" for h in hata], *[f"Sınırda {s}" for s in sinir],
            *( [f"Atlandı: {', '.join(atla)}"] if atla else []),
            "Bağımsız kaynak: fiyat yfinance, kâr İş Yatırım birikimli net kâr (elle), TÜFE EVDS; TMS 29'lu sanayide kâr uygulamanınki.",
            "Yalnız bilgi etiketleri; skoru etkilemez."]
    (KOK / "raporlar").mkdir(exist_ok=True)
    (KOK / "raporlar" / f"etiket_denetimi_ozet_{bugun.isoformat()}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0 if gecti else 1


if __name__ == "__main__":
    raise SystemExit(main())
