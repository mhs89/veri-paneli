"""Piyasa geneli değerleme: en likit 100 hissenin toplam F/K ve PD/DD'si, kendi geçmişine göre (yalnız bilgi).

Mustafa 15.12.2026 (ISMEN ekranı, "BIST çok ucuz"): hisse adil değerleri emsale göredir, bütün piyasanın ucuz ya da
pahalı olduğunu gösteremez. Bu modül bütün piyasanın çarpanını kendi geçmişiyle kıyaslar. Puana, takip listesine,
sepete girmez. Tanım ve ifade eşikleri sonuca bakmadan yazıldı (config/on_kayit.yaml, piyasa_degerleme).

Hesap:
  - Evren: her ay sonu, son 26 haftanın ortalama işlem tutarına göre en likit 100 hisse (BIST 100'e yakın).
  - Piyasa değeri: o günkü düzeltilmiş kapanış / son kapanış × bugünkü piyasa değeri (model_testi ile aynı).
  - Kâr: o gün açıklanmış son çeyreğin son 12 ay net kârı (zarar edenler dahil, eksiye düşürür); özkaynak: aynı
    çeyrek. Enflasyon muhasebesi (TMS 29) dönemi src/tms29.py ile; bankalar ve sigorta (UFRS) nominal.
  - Toplam F/K = Σ piyasa değeri / Σ net kâr; toplam PD/DD = Σ piyasa değeri / Σ özkaynak (özkaynak > 0).
  - Bugün: aynı 100 hisse, canlı piyasa değeri (borsapy) ve arşiv + yeni açıklanan mali tablolar.
  - Kıyas: son 10 yılın aylık değerlerinin yüzde kaçı bugünkünden düşük; ayrıca TMS 29 döneminin (2024 Nisan+) aralığı.
Sınır: 2024'ten beri özkaynak enflasyona göre yeniden değerlendiği için PD/DD eski yıllardan düşük, F/K yüksek görünür;
uzun geçmiş kıyası kabadır. Borsadan çıkan şirketlerin bugünkü piyasa değeri olmadığı için eski aylarda kapsam düşer.

python -m src.piyasa_degerleme  ->  raporlar/piyasa_degerleme.json + raporlar/piyasa_degerleme_ozet.txt
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
JSON = KOK / "raporlar" / "piyasa_degerleme.json"
OZET = KOK / "raporlar" / "piyasa_degerleme_ozet.txt"
LIKIT = 100
BAS = pd.Timestamp("2010-01-01")
YIL_ANA = 10
TMS29_BAS = pd.Timestamp("2024-04-01")   # ilk enflasyon muhasebeli yıllık bilançoların açıklanmasından sonra
KAPSAM_MIN = 60                          # 100 hissenin en az 60'ında kâr ve piyasa değeri yoksa ay atlanır
UCUZ, PAHALI = 0.20, 0.80                # ifade eşikleri (yüzdelik)
NOMINAL_GRUP = ("UFRS", "UFRS_K")


def _nominal(v: dict) -> bool:
    return (v or {}).get("_grup") in NOMINAL_GRUP


def net_ve_ozkaynak(v: dict, y: int, c: int) -> tuple[float | None, float | None]:
    """(son 12 ay net kâr, özkaynak), (y, c) sonu TL'si; bankalar/sigorta nominal."""
    from src import temel_test as tt
    from src import tms29
    if not v:
        return None, None
    if _nominal(v):
        net = tms29.ttm({**tt._seri(v, "net"), "_nominal": True}, y, c, cekim=tt.ESKI_ARSIV_CEKIM)
        oz = (v.get("ozkaynak") or {}).get(tt.anahtar(y, c))
        oz = float(oz) if oz is not None and pd.notna(oz) else None
    else:
        net, oz = tt.ttm(v, "net", y, c), tt._deger(v, "ozkaynak", y, c)
    return net, oz


def toplam(satirlar: list[tuple[float | None, float | None, float | None]]) -> dict:
    """[(piyasa değeri, net kâr, özkaynak)] -> {'fk', 'pddd', 'n'}; Σ net <= 0 ise F/K yok."""
    pk = [(p, n) for p, n, _ in satirlar if p and n is not None]
    po = [(p, o) for p, _, o in satirlar if p and o and o > 0]
    fk = sum(p for p, _ in pk) / sum(n for _, n in pk) if pk and sum(n for _, n in pk) > 0 else None
    pddd = sum(p for p, _ in po) / sum(o for _, o in po) if po else None
    return {"fk": fk, "pddd": pddd, "n": len(pk)}


def yuzdelik(seri: pd.Series, deger: float | None) -> float | None:
    s = pd.to_numeric(seri, errors="coerce").dropna()
    if deger is None or s.empty:
        return None
    return float((s < deger).mean())


def ifade(p: float | None) -> str:
    if p is None:
        return "kıyas yok"
    if p < UCUZ:
        return "geçmişine göre ucuz"
    if p > PAHALI:
        return "geçmişine göre pahalı"
    return "geçmişinin olağan aralığında"


def _kopya():
    from src import veri_kopyasi as vk

    def yok():
        raise RuntimeError("veri kopyası yok (model_testi ile aynı etiket gerekir)")
    paket, _ = vk.al("model_fiyat", yok)
    (mali, pay, harita), _ = vk.al("model_mali", yok)
    return paket, mali, pay, harita


def seri_hesapla(paket: dict, mali: dict, pay: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Aylık geçmiş seri; dönüş (seri, kapanış, işlem tutarı ortalaması)."""
    from src import adil_test as at
    from src import temel_test as tt
    fiyatlar = {k: v for k, v in paket["fiyatlar"].items() if len(v)}
    idx = paket["endeks"].index
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx)
    tutar = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx, columns=kapanis.columns)
    tutar_ort = tutar.rolling(26, min_periods=13).mean()
    son = {k: float(kapanis[k].dropna().iloc[-1]) for k in kapanis.columns if kapanis[k].notna().any()}
    ay_sonlari = pd.Series(idx, index=idx).groupby(idx.to_period("M")).max()
    satirlar = []
    for t in ay_sonlari[ay_sonlari >= BAS]:
        ev = at.likit_evren(tutar_ort, kapanis, t, LIKIT)
        y, c = tt.aciklanmis_son_ceyrek(t.date())
        veri = []
        for k in ev:
            p = pay.get(k)
            pdg = float(kapanis.at[t, k] / son[k] * p) if p and son.get(k) and pd.notna(kapanis.at[t, k]) else None
            n, o = net_ve_ozkaynak(mali.get(k) or {}, y, c)
            veri.append((pdg, n, o))
        top = toplam(veri)
        if top["n"] >= KAPSAM_MIN:
            satirlar.append({"t": t, **top})
    return pd.DataFrame(satirlar).set_index("t"), kapanis, tutar_ort


def bugun_hesapla(kodlar: list[str], mali: dict, pay: dict) -> dict:
    """Canlı piyasa değeri + arşiv/yeni mali tablolar (alınamazsa kopyadaki)."""
    import borsapy as bp

    from src import temel_test as tt
    son = tt.aciklanmis_son_ceyrek(date.today())
    ceyrekler, (y, c) = [], (son[0] - 2, son[1])
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)

    def bir(k):
        try:
            p = bp.Ticker(k).info.get("marketCap")
        except Exception:
            p = None
        try:
            v = tt.mali_veri(k, ceyrekler)
        except Exception:
            v = None
        v = v if v and (v.get("net") or {}) else (mali.get(k) or {})
        n, o = net_ve_ozkaynak(v, *son)
        if n is None:   # son çeyrek henüz yoksa bir önceki
            n, o = net_ve_ozkaynak(v, *tt.onceki(*son))
        return (float(p) if p else (pay.get(k) or None)), n, o

    with ThreadPoolExecutor(max_workers=6) as h:
        veri = list(h.map(bir, kodlar))
    return {"tarih": date.today().isoformat(), **toplam(veri)}


def ozetle(seri: pd.DataFrame, bugun: dict) -> dict:
    sinir = pd.Timestamp(date.today()) - pd.DateOffset(years=YIL_ANA)
    ana = seri[seri.index >= sinir]
    tms = seri[seri.index >= TMS29_BAS]
    sonuc = {"tarih": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "bugun": bugun, "kiyas": {}}
    for o in ("fk", "pddd"):
        d = bugun.get(o)
        sonuc["kiyas"][o] = {
            "yuzdelik_10y": yuzdelik(ana[o], d), "ortanca_10y": float(ana[o].median()) if len(ana) else None,
            "tms29_alt": float(tms[o].min()) if len(tms) else None, "tms29_ust": float(tms[o].max()) if len(tms) else None,
            "yuzdelik_tms29": yuzdelik(tms[o], d), "ifade": ifade(yuzdelik(ana[o], d))}
    sonuc["seri"] = [{"t": t.strftime("%Y-%m"), "fk": r.fk, "pddd": r.pddd, "n": int(r.n)} for t, r in seri.iterrows()]
    sonuc["ay_sayisi_10y"] = int(len(ana))
    return sonuc


def _s(v, b=1):
    return "-" if v is None else f"{v:.{b}f}".replace(".", ",")


def _y(v):
    return "-" if v is None else f"%{v * 100:.0f}"


def ozet_metni(o: dict, kaynak: str) -> str:
    b, k = o["bugun"], o["kiyas"]
    s = o["seri"]
    satir = [f"Piyasa değerlemesi {o['tarih']} · en likit {LIKIT} hisse, toplam çarpan · {kaynak}",
             f"Bugün ({b['tarih']}, {b['n']} hisse): F/K {_s(b['fk'])}, PD/DD {_s(b['pddd'], 2)}",
             f"Son {YIL_ANA} yıl ({o['ay_sayisi_10y']} ay): F/K'dan düşük ay {_y(k['fk']['yuzdelik_10y'])} "
             f"(ortanca {_s(k['fk']['ortanca_10y'])}) -> {k['fk']['ifade']}",
             f"  PD/DD'den düşük ay {_y(k['pddd']['yuzdelik_10y'])} (ortanca {_s(k['pddd']['ortanca_10y'], 2)}) "
             f"-> {k['pddd']['ifade']}",
             f"TMS 29 dönemi (2024-04+): F/K {_s(k['fk']['tms29_alt'])}–{_s(k['fk']['tms29_ust'])}, "
             f"PD/DD {_s(k['pddd']['tms29_alt'], 2)}–{_s(k['pddd']['tms29_ust'], 2)}",
             f"Seri: {s[0]['t'] if s else '-'} – {s[-1]['t'] if s else '-'}, {len(s)} ay; kapsam en az {KAPSAM_MIN}/100",
             "Sınır: 2024'ten beri enflasyon muhasebesi; PD/DD eski yıllardan düşük, F/K yüksek görünür.",
             "Yalnız bilgi; puan, takip listesi, sepet değişmez. Yatırım tavsiyesi değildir."]
    return "\n".join(satir)


def main() -> int:
    from src import tms29
    from src import veri_kopyasi as vk
    try:
        tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29: {type(e).__name__}", file=sys.stderr)
    paket, mali, pay, _ = _kopya()
    seri, kapanis, tutar_ort = seri_hesapla(paket, mali, pay)
    t_son = kapanis.index[-1]
    kodlar = __import__("src.adil_test", fromlist=["x"]).likit_evren(tutar_ort, kapanis, t_son, LIKIT)
    bugun = bugun_hesapla(kodlar, mali, pay)
    o = ozetle(seri, bugun)
    o["kaynak"] = f"{vk.satir()}; bugün canlı piyasa değeri (borsapy) + İş Yatırım mali tablo"
    JSON.parent.mkdir(parents=True, exist_ok=True)
    JSON.write_text(json.dumps(o, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    metin = ozet_metni(o, o["kaynak"])
    OZET.write_text(metin + "\n", encoding="utf-8")
    print(metin)
    return 0 if bugun.get("fk") or bugun.get("pddd") else 1


def satir(o: dict | None) -> str | None:
    """Uygulamadaki bağlam satırı (Özet > BIST 100). o: raporlar/piyasa_degerleme.json."""
    if not o or not o.get("bugun"):
        return None
    b, k = o["bugun"], o["kiyas"]
    try:
        tarih = pd.Timestamp(b["tarih"]).strftime("%d.%m.%Y")
    except Exception:
        tarih = b.get("tarih")
    parca = []
    if b.get("fk"):
        parca.append(f"F/K {_s(b['fk'])} (son 10 yılın aylarının {_y(k['fk']['yuzdelik_10y'])}'inde daha düşüktü, "
                     f"ortanca {_s(k['fk']['ortanca_10y'])}: {k['fk']['ifade']})")
    if b.get("pddd"):
        parca.append(f"PD/DD {_s(b['pddd'], 2)} ({_y(k['pddd']['yuzdelik_10y'])}, ortanca "
                     f"{_s(k['pddd']['ortanca_10y'], 2)}: {k['pddd']['ifade']})")
    if not parca:
        return None
    tms = ""
    if k["fk"].get("tms29_alt") is not None and k["pddd"].get("tms29_alt") is not None:
        tms = (f" Enflasyon muhasebesine geçilen 2024'ten beri F/K {_s(k['fk']['tms29_alt'])}–"
               f"{_s(k['fk']['tms29_ust'])}, PD/DD {_s(k['pddd']['tms29_alt'], 2)}–{_s(k['pddd']['tms29_ust'], 2)} "
               "aralığında; bu dönemde PD/DD eski yıllardan düşük, F/K yüksek görünür, uzun kıyas kabadır.")
    return (f"Piyasa değerlemesi (en likit 100 hisse, toplam; {tarih}): " + "; ".join(parca) + "." + tms
            + " Hisselerin adil aralıkları emsallerine göredir, bütün piyasanın ucuzluğunu bu satır gösterir.")


if __name__ == "__main__":
    raise SystemExit(main())
