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

Kâr verimi ve faiz (ön kayıt piyasa_kar_verimi + değişikliği, Mustafa 15.12.2026 "işlere de ekle"): faiz yüksekken
düşük F/K tek başına ucuzluk değildir. Kâr verimi (100 / F/K) TCMB fiilî fonlama faiziyle (EVDS TP.APIFON4) kıyaslanır;
fark ve beklenen enflasyon düşülmüş (reel) fark kendi geçmişine göre okunur. 10 yıllık tahvilin ücretsiz aylık geçmişi
bulunamadı (FRED/OECD Actions'tan açılmadı, EVDS'te gösterge seri yok): bugünkü 10Y (doviz.com) yalnız bilgi olarak yazılır.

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
FAIZ_EVDS = KOK / "data" / "faiz_evds.csv"
EVDS_EK = KOK / "data" / "evds_ek.csv"
EVDS_MAKRO = KOK / "data" / "evds_makro.csv"
KV_AY_MIN = 60                           # son 10 yılda faiz verisi olan en az 60 ay yoksa kıyas yok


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


def ifade_fark(p: float | None) -> str:
    """Fark büyükse (kâr verimi faize göre yüksek) hisseler faize göre ucuzdur."""
    if p is None:
        return "kıyas yok"
    if p > PAHALI:
        return "faize göre hisseler geçmişine göre ucuz"
    if p < UCUZ:
        return "faize göre hisseler geçmişine göre pahalı"
    return "faize göre olağan aralıkta"


def _ay_sonu_son(s: pd.Series) -> pd.Series:
    s = pd.to_numeric(s, errors="coerce").dropna()
    s = s.groupby(s.index.to_period("M")).last()
    s.index = s.index.to_timestamp(how="end").normalize()
    return s


def politika_aylik(dosya: Path = FAIZ_EVDS) -> pd.Series | None:
    """EVDS fiilî fonlama faizi (TP.APIFON4), ay sonu son değer (%)."""
    try:
        s = _ay_sonu_son(pd.read_csv(dosya, index_col=0, parse_dates=True)["politika"])
    except Exception:
        return None
    return s if len(s) else None


def enf_beklentisi(dosya: Path = EVDS_EK) -> pd.Series | None:
    """EVDS 12 ay sonrası TÜFE beklentisi, ay sonu son değer (%)."""
    try:
        s = _ay_sonu_son(pd.read_csv(dosya, index_col=0, parse_dates=True)["enf_bekl_12a"])
    except Exception:
        return None
    return s if len(s) else None


def fark_serisi(fk: pd.Series, faiz: pd.Series | None, bekl: pd.Series | None = None) -> pd.DataFrame:
    """Aylık kâr verimi, faiz, fark, reel fark (puan). fk ay sonu tarihli."""
    fk = pd.to_numeric(fk, errors="coerce")
    fk = fk[fk > 0]
    anahtar = fk.index.to_period("M")
    kv = pd.Series(100 / fk.values, index=anahtar)
    df = pd.DataFrame({"kv": kv})
    if faiz is not None and len(faiz):
        df["faiz"] = pd.Series(faiz.values, index=faiz.index.to_period("M")).groupby(level=0).last().reindex(anahtar).values
    else:
        df["faiz"] = np.nan
    df["fark"] = df["kv"] - df["faiz"]
    if bekl is not None and len(bekl):
        b = pd.Series(bekl.values, index=bekl.index.to_period("M")).groupby(level=0).last().reindex(anahtar).values
        df["reel_fark"] = df["kv"] - (df["faiz"] - b)
    else:
        df["reel_fark"] = np.nan
    df.index = fk.index
    return df


def kar_verimi_ozetle(seri: pd.DataFrame, bugun_fk: float | None, faiz: pd.Series | None,
                      bekl: pd.Series | None, tahvil_10y: float | None = None, kaynak: str = "") -> dict | None:
    """Bugünkü fark ve reel farkın son 10 yıldaki yeri. Bugünkü F/K ya da faiz yoksa None.
    Bugünkü faiz/beklenti = serinin son değeri; 10Y tahvil yalnız bilgi (geçmiş yok)."""
    if not bugun_fk or bugun_fk <= 0 or faiz is None or not len(faiz):
        return None
    df = fark_serisi(seri["fk"], faiz, bekl)
    sinir = pd.Timestamp(date.today()) - pd.DateOffset(years=YIL_ANA)
    ana = df[df.index >= sinir]
    kv, b_faiz = 100 / bugun_fk, float(faiz.iloc[-1])
    b_bekl = float(bekl.iloc[-1]) if bekl is not None and len(bekl) else None
    sonuc = {"kv": kv, "faiz": b_faiz, "faiz_tarih": faiz.index[-1].strftime("%Y-%m"), "fark": kv - b_faiz,
             "bekl": b_bekl, "reel_faiz": None if b_bekl is None else b_faiz - b_bekl,
             "reel_fark": None if b_bekl is None else kv - (b_faiz - b_bekl),
             "tahvil_10y": tahvil_10y, "fark_10y": None if tahvil_10y is None else kv - tahvil_10y, "kaynak": kaynak}
    for o in ("fark", "reel_fark"):
        s = ana[o].dropna()
        p = yuzdelik(s, sonuc[o]) if len(s) >= KV_AY_MIN and sonuc[o] is not None else None
        sonuc[o + "_kiyas"] = {"ay": int(len(s)), "yuzdelik_10y": p, "ortanca_10y": float(s.median()) if len(s) else None,
                               "alt_10y": float(s.min()) if len(s) else None, "ust_10y": float(s.max()) if len(s) else None,
                               "ifade": ifade_fark(p)}
    tms = df[df.index >= TMS29_BAS]["fark"].dropna()
    sonuc["fark_tms29"] = [float(tms.min()), float(tms.max())] if len(tms) else None
    sonuc["seri"] = [{"t": t.strftime("%Y-%m"), **{k: (None if pd.isna(getattr(r, k)) else float(getattr(r, k)))
                                                   for k in ("kv", "faiz", "fark", "reel_fark")}} for t, r in df.iterrows()]
    return sonuc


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
             "Sınır: 2024'ten beri enflasyon muhasebesi; PD/DD eski yıllardan düşük, F/K yüksek görünür."]
    kv = o.get("kar_verimi")
    if kv:
        f, r = kv["fark_kiyas"], kv["reel_fark_kiyas"]
        satir += [f"Kâr verimi %{_s(kv['kv'])}, fonlama faizi %{_s(kv['faiz'])} ({kv['faiz_tarih']}): fark "
                  f"{_s(kv['fark'])} puan; 10 yılda ({f['ay']} ay) düşük ay {_y(f['yuzdelik_10y'])}, ortanca "
                  f"{_s(f['ortanca_10y'])}, aralık {_s(f['alt_10y'])}..{_s(f['ust_10y'])} -> {f['ifade']}",
                  f"  Reel (beklenti %{_s(kv['bekl'])}): faiz %{_s(kv['reel_faiz'])}, fark {_s(kv['reel_fark'])} puan; "
                  f"düşük ay {_y(r['yuzdelik_10y'])}, ortanca {_s(r['ortanca_10y'])}, aralık {_s(r['alt_10y'])}.."
                  f"{_s(r['ust_10y'])} -> {r['ifade']}",
                  f"  10Y tahvil (bilgi) %{_s(kv['tahvil_10y'])}, fark {_s(kv['fark_10y'])} · {kv['kaynak']}"]
    else:
        satir.append("Kâr verimi/faiz: hesaplanamadı (EVDS faiz dosyası ya da bugünkü F/K yok).")
    satir.append("Yalnız bilgi; puan, takip listesi, sepet değişmez. Yatırım tavsiyesi değildir.")
    return "\n".join(satir)


def evds_tufe_yukle(dosya: Path = EVDS_MAKRO) -> bool:
    """borsapy TÜFE inmezse yedek: EVDS aylık TÜFE seviyesinden (data/evds_makro.csv 'tufe') TMS 29 endeksi."""
    from src import tms29
    try:
        s = pd.to_numeric(pd.read_csv(dosya, index_col=0, parse_dates=True)["tufe"], errors="coerce").dropna()
    except Exception:
        return False
    oran = s.sort_index().pct_change().dropna()
    oran.index = oran.index.to_period("M").to_timestamp()
    oran = oran[oran.index >= pd.Timestamp("2015-01-01")]
    endeks = tms29.ceyrek_endeksi(oran)
    if not endeks:
        return False
    tms29.ayarla(endeks, "EVDS aylık TÜFE (yedek)")
    return True


def kar_verimi_hesapla(seri: pd.DataFrame, bugun: dict) -> dict | None:
    from src import tahvil as th
    try:
        tahvil_10y = (th.oku().get("10Y") or (None,))[0]
    except Exception as e:
        print(f"[uyari] bugünkü tahvil: {type(e).__name__}", file=sys.stderr)
        tahvil_10y = None
    return kar_verimi_ozetle(seri, bugun.get("fk"), politika_aylik(), enf_beklentisi(), tahvil_10y,
                             "faiz ve beklenti EVDS (TP.APIFON4, 12 ay TÜFE beklentisi); 10Y doviz.com")


def main() -> int:
    from src import tms29
    from src import veri_kopyasi as vk
    try:
        tufe = tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29: {type(e).__name__}", file=sys.stderr)
        tufe = False
    if not tufe:
        tufe = evds_tufe_yukle()
        print(f"[bilgi] TÜFE yedeği EVDS: {'alındı' if tufe else 'yok'}", file=sys.stderr)
    if not tufe:   # TÜFE yoksa TMS 29 kârları düzeltilmez, F/K ve PD/DD sessizce değişir: eski sonuç korunur
        print("[hata] TÜFE alınamadı; piyasa değerlemesi yazılmadı, önceki sonuç geçerli", file=sys.stderr)
        return 1
    paket, mali, pay, _ = _kopya()
    seri, kapanis, tutar_ort = seri_hesapla(paket, mali, pay)
    t_son = kapanis.index[-1]
    kodlar = __import__("src.adil_test", fromlist=["x"]).likit_evren(tutar_ort, kapanis, t_son, LIKIT)
    bugun = bugun_hesapla(kodlar, mali, pay)
    o = ozetle(seri, bugun)
    o["kar_verimi"] = kar_verimi_hesapla(seri, bugun)
    o["kaynak"] = f"{vk.satir()}; bugün canlı piyasa değeri (borsapy) + İş Yatırım mali tablo; TÜFE: {tms29._KAYNAK}"
    JSON.parent.mkdir(parents=True, exist_ok=True)
    JSON.write_text(json.dumps(o, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    metin = ozet_metni(o, o["kaynak"])
    OZET.write_text(metin + "\n", encoding="utf-8")
    print(metin)
    return 0 if bugun.get("fk") or bugun.get("pddd") else 1


KISA_IFADE = {"geçmişine göre ucuz": "ucuz", "geçmişinin olağan aralığında": "olağan",
              "geçmişine göre pahalı": "pahalı"}


def kisa_baslik(o: dict | None) -> str | None:
    """Özet'teki açılır bölümün başlığı: tek bakışta piyasa ucuz mu (ör. "Piyasa değerlemesi: F/K 8,8 olağan ·
    PD/DD 0,99 ucuz"). Ayrıntı `satir` ve `kar_verimi_satiri`'nda."""
    if not o or not o.get("bugun"):
        return None
    b, k = o["bugun"], o.get("kiyas") or {}
    parca = []
    for anahtar, ad, ondalik in (("fk", "F/K", 1), ("pddd", "PD/DD", 2)):
        if not b.get(anahtar):
            continue
        ifade_ = KISA_IFADE.get((k.get(anahtar) or {}).get("ifade"), "")
        parca.append(f"{ad} {_s(b[anahtar], ondalik)}" + (f" {ifade_}" if ifade_ else ""))
    return ("Piyasa değerlemesi: " + " · ".join(parca)) if parca else None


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


def kar_verimi_satiri(o: dict | None) -> str | None:
    """Bağlam satırı: kâr verimi (1/F/K) ile faiz farkı, kendi geçmişine göre."""
    kv = (o or {}).get("kar_verimi")
    if not kv:
        return None
    f, r = kv["fark_kiyas"], kv["reel_fark_kiyas"]

    def gecmis(k):
        if k.get("yuzdelik_10y") is None:
            return "geçmiş kıyası yok"
        return (f"son 10 yılın aylarının {_y(k['yuzdelik_10y'])}'inde fark daha düşüktü, ortanca "
                f"{_s(k['ortanca_10y'])}: {k['ifade']}")
    m = (f"Kâr verimi ve faiz: piyasanın kâr verimi (1/F/K) %{_s(kv['kv'])}, TCMB fonlama faizi %{_s(kv['faiz'])}; "
         f"fark {_s(kv['fark'])} puan ({gecmis(f)}).")
    if kv.get("reel_fark") is not None:
        m += (f" Beklenen enflasyon (%{_s(kv['bekl'])}) düşülünce reel faiz %{_s(kv['reel_faiz'])}, fark "
              f"{_s(kv['reel_fark'])} puan ({gecmis(r)}).")
    if kv.get("tahvil_10y") is not None:
        m += f" 10 yıllık tahvil %{_s(kv['tahvil_10y'])} (fark {_s(kv['fark_10y'])} puan; geçmiş verisi yok)."
    return m + (" Faiz yüksekken düşük F/K tek başına ucuzluk demek değildir. 2024'ten beri enflasyon muhasebesi "
                "nedeniyle uzun kıyas kabadır.")


if __name__ == "__main__":
    raise SystemExit(main())
