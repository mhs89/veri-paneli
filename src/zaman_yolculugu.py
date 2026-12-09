"""Zaman yolculuğu testi: "6 ay (ve 12 ay) önce bu sistem hangi hisseleri bulurdu, ne kazandırırdı?"

Her başlangıç tarihinde YALNIZCA o güne kadar bilinen verilerle:
- Evren: o tarihteki 26 haftalık işlem hacmine göre en likit 100 hisse.
- Temel veri: o tarihte AÇIKLANMIŞ son bilanço (çeyrek sonu + 75 gün, yıllık için + 100 gün).
  F/K = piyasa değeri / son 12 ay net kâr, PD/DD = piyasa değeri / özkaynak, ROE = 12 ay net kâr / özkaynak.
  Piyasa değeri = o günkü (bedelsiz düzeltmeli) fiyat × bugünkü pay sayısı.
- Fiyat: o tarihteki 26 haftalık BIST 100'e göre güç, 40 haftalık ortalama üstünde mi, 52 haftalık oynaklık.
- Skor: değerleme (F/K, PD/DD), kalite (ROE), trend, risk gruplarının evren içi sıralaması; ağırlıklar
  config/kurallar.yaml'dan. Kurum hedefleri, yabancı akışı ve makro geçmişte bilinmediği için yok.
- Spekülasyon filtresi: 6 ayda endeksin %100'den fazla önüne geçmiş ve skoru 3'ün altında olanlar elenir.
Alım: tarihten sonraki ilk işlem gününün açılışı. Sonuç: bugüne kadar tutma ve "+%60'ta sat" kuralı.

    python -m src.zaman_yolculugu   -> raporlar/zaman_yolculugu_<tarih>.md
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
GECIKME = {1: 75, 2: 75, 3: 75, 4: 100}  # çeyrek sonundan açıklanmaya kadar gün (ihtiyatlı)
KAR_AL = 0.60


# ----------------------------------------------------------------- temel veri
def ceyrek_sonu(yil: int, c: int) -> date:
    return {1: date(yil, 3, 31), 2: date(yil, 6, 30), 3: date(yil, 9, 30), 4: date(yil, 12, 31)}[c]


def aciklanmis_son_ceyrek(tarih: date) -> tuple[int, int]:
    """O tarihte açıklanmış olması kesin olan son çeyrek."""
    y, c = tarih.year, 4
    while True:
        if ceyrek_sonu(y, c) + timedelta(days=GECIKME[c]) <= tarih:
            return y, c
        c -= 1
        if c == 0:
            y, c = y - 1, 4


def ttm(birikimli: dict[str, float], y: int, c: int) -> float | None:
    """Son 12 ay = bu yıl birikimli + geçen yıl yıllık − geçen yıl aynı dönem birikimli
    (TMS 29 döneminde aynı TL birimine çevrilerek, src/tms29.py)."""
    from src import tms29

    k = lambda yy, cc: birikimli.get(f"{yy}Q{cc}")
    if c != 4 and None in (k(y, c), k(y - 1, 4), k(y - 1, c)):
        return k(y, c) * 4 / c if k(y, c) is not None else None  # yedek: yıllıklaştır
    return tms29.ttm(birikimli, y, c)


def temel_veri(kod: str, ceyrekler: list[tuple[int, int]]) -> dict[str, dict[str, float]]:
    """{'net_kar': {'2026Q1': ...}, 'ozkaynak': {...}} — İş Yatırım, istenen çeyrekler (5'li gruplarla)."""
    from borsapy._providers.isyatirim import get_isyatirim_provider

    from src import bilanco

    p = get_isyatirim_provider()
    sonuc: dict[str, dict[str, float]] = {"net_kar": {}, "ozkaynak": {}}
    donemler = [(y, c * 3) for y, c in ceyrekler]
    for grup in (p.FINANCIAL_GROUP_INDUSTRIAL, p.FINANCIAL_GROUP_BANK):
        for i in range(0, len(donemler), 5):
            parca = donemler[i:i + 5]
            for tablo, anahtar in (("GELIR_TABLOSU", "net_kar"), ("BILANCO_PASIF", "ozkaynak")):
                try:
                    df = p._fetch_financial_table(symbol=kod, table_name=tablo, financial_group=grup, periods=parca)
                except Exception:
                    continue
                s = bilanco.kalem(df, anahtar) if not df.empty else None
                if s is not None:
                    sonuc[anahtar].update({k: float(v) for k, v in s.dropna().items()})
        if sonuc["net_kar"]:
            break
    return sonuc


# ----------------------------------------------------------------- skor
def _sira(s: pd.Series, dusuk_iyi: bool) -> pd.Series:
    """0-1 arası yüzdelik sıra (1 en iyi)."""
    return s.rank(pct=True, ascending=not dusuk_iyi)


def skorla(df: pd.DataFrame, agirlik: dict[str, float]) -> pd.Series:
    """df: fk, pddd, roe, gg26, ort_ustu, oynaklik. Dönüş: 1-5 skor."""
    fk = df["fk"].where(df["fk"] > 0)            # zarar edenler değerlemede en kötü
    pd_ = df["pddd"].where(df["pddd"] > 0)
    deg = pd.concat([_sira(fk, True).fillna(0), _sira(pd_, True).fillna(0)], axis=1).mean(axis=1)
    kal = _sira(df["roe"], False).fillna(0.5)
    trend = (_sira(df["gg26"], False).fillna(0.5) + df["ort_ustu"].astype(float)) / 2
    risk = _sira(df["oynaklik"], True).fillna(0.5)
    w = {"degerleme": agirlik.get("degerleme", .2), "kalite": agirlik.get("kalite", .2),
         "trend": agirlik.get("trend_goreceli_guc", .15), "risk": agirlik.get("asagi_yon_riski", .1)}
    toplam = (deg * w["degerleme"] + kal * w["kalite"] + trend * w["trend"] + risk * w["risk"]) / sum(w.values())
    return 1 + 4 * toplam.rank(pct=True)


# ----------------------------------------------------------------- simülasyon
def secim(tarih: pd.Timestamp, gunluk: dict[str, pd.DataFrame], endeks: pd.Series, pay: dict[str, float],
          temel: dict[str, dict], agirlik: dict, n: int = 10) -> pd.DataFrame:
    satirlar = []
    for kod, g in gunluk.items():
        g = g[g.index <= tarih]
        if len(g) < 200:
            continue
        k = g["Close"]
        satirlar.append({"kod": kod, "kapanis": float(k.iloc[-1]),
                         "tutar26": float((k * g["Volume"]).tail(126).mean()),
                         "gg26": float(k.iloc[-1] / k.iloc[-126] - 1) - float(endeks[:tarih].iloc[-1] / endeks[:tarih].iloc[-126] - 1),
                         "ort_ustu": bool(k.iloc[-1] > k.tail(200).mean()),
                         "oynaklik": float(k.pct_change().tail(252).std() * np.sqrt(252))})
    df = pd.DataFrame(satirlar).set_index("kod")
    df = df.sort_values("tutar26", ascending=False).head(100)
    y, c = aciklanmis_son_ceyrek(tarih.date())
    for kod in df.index:
        t = temel.get(kod) or {}
        nk = ttm(t.get("net_kar", {}), y, c)
        oz = t.get("ozkaynak", {}).get(f"{y}Q{c}")
        pdg = df.at[kod, "kapanis"] * pay.get(kod, np.nan)
        df.loc[kod, "fk"] = pdg / nk if nk else np.nan
        df.loc[kod, "pddd"] = pdg / oz if oz else np.nan
        df.loc[kod, "roe"] = nk / oz if nk is not None and oz else np.nan
    df["skor"] = skorla(df, agirlik)
    df["spekulatif"] = (df["gg26"] > 1.0) & (df["skor"] < 3)
    df["bilanco"] = f"{y}Q{c}"
    return df


def sonuc_hesapla(kod: str, g: pd.DataFrame, tarih: pd.Timestamp) -> dict:
    sonra = g[g.index > tarih]
    if sonra.empty:
        return {}
    giris = float(sonra["Open"].iloc[0]) if pd.notna(sonra["Open"].iloc[0]) else float(sonra["Close"].iloc[0])
    son = float(sonra["Close"].iloc[-1])
    zirve = float(sonra["High"].max()) if "High" in sonra else float(sonra["Close"].max())
    hedef = sonra[sonra["Close"] >= giris * (1 + KAR_AL)]
    r = {"giris_tarihi": sonra.index[0].date(), "giris": giris, "son": son, "getiri": son / giris - 1,
         "en_yuksek": zirve / giris - 1, "kar_al_tarihi": hedef.index[0].date() if len(hedef) else None}
    r["kural_getiri"] = KAR_AL if len(hedef) else r["getiri"]
    return r


def _seri_getiri(seri: pd.Series, bas: pd.Timestamp) -> float | None:
    s = seri.dropna()
    s1, s2 = s[s.index > bas], s
    return float(s2.iloc[-1] / s1.iloc[0] - 1) if len(s1) else None


def calistir(tarihler: list[pd.Timestamp], gunluk, endeks, pay, temel, agirlik, kiyas: dict[str, pd.Series]):
    bolumler = []
    for t in tarihler:
        df = secim(t, gunluk, endeks, pay, temel, agirlik)
        uygun = df[~df["spekulatif"]].sort_values("skor", ascending=False)
        ilk = uygun.head(10)
        satirlar = []
        for kod, r in ilk.iterrows():
            s = sonuc_hesapla(kod, gunluk[kod], t)
            satirlar.append({"kod": kod, "skor": r["skor"], "fk": r["fk"], "pddd": r["pddd"], "roe": r["roe"], **s})
        secilen = pd.DataFrame(satirlar)
        tum = [sonuc_hesapla(k, gunluk[k], t).get("getiri") for k in df.index]
        tum = [x for x in tum if x is not None]
        k = {"Seçilen 10 hisse (bugüne kadar tut)": secilen["getiri"].mean(),
             "Seçilen 10 hisse (+%60'ta sat)": secilen["kural_getiri"].mean(),
             "Rastgele: o günkü en likit 100 hissenin ortalaması": float(np.mean(tum)) if tum else None}
        for ad, s in kiyas.items():
            k[ad] = _seri_getiri(s, t)
        bolumler.append((t, df, secilen, k, df["spekulatif"].sum()))
    return bolumler


def rapor(bolumler) -> str:
    y = lambda v: f"%{v*100:+.0f}" if v is not None and pd.notna(v) else "–"
    f = lambda v: f"{v:.1f}" if v is not None and pd.notna(v) else "–"
    p = [f"# Zaman yolculuğu: sistem geçmişte ne bulurdu? ({date.today():%d.%m.%Y})", "",
         "Her tarihte yalnızca **o güne kadar bilinen** fiyat ve **açıklanmış** bilançolarla skor hesaplandı, "
         "ilk 10 hisse (spekülatifler hariç) bir sonraki işlem gününün açılışından alındı. Bilgi amaçlıdır.", ""]
    for t, df, s, k, spek in bolumler:
        p += [f"## Başlangıç: {t:%d.%m.%Y} (kullanılan bilanço: {df['bilanco'].iloc[0]})", "",
              "| Hisse | Skor | F/K | PD/DD | ROE | Alış | Alış fiyatı | Bugün | Getiri | En yüksek | +%60 hedefi |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        kapsama = df["fk"].notna().mean() if "fk" in df and len(df) else 0.0
        if kapsama < 0.5:
            p[-3:-3] = [f"**Uyarı:** bu tarihte hisselerin yalnızca %{kapsama*100:.0f}'inde bilanço verisi alınabildi; "
                        "seçim büyük ölçüde fiyat (trend, oynaklık) ile yapıldı, temel skoru temsil etmiyor.", ""]
        for _, r in s.iterrows():
            p.append(f"| {r['kod']} | {f(r['skor'])} | {f(r['fk'])} | {f(r['pddd'])} | {y(r['roe'])} | "
                     f"{r.get('giris_tarihi', '–')} | {f(r.get('giris'))} | {f(r.get('son'))} | {y(r.get('getiri'))} | "
                     f"{y(r.get('en_yuksek'))} | {r['kar_al_tarihi'] if pd.notna(r.get('kar_al_tarihi')) else 'ulaşmadı'} |")
        p += ["", "| Karşılaştırma (aynı dönem) | Getiri |", "|---|---|"]
        p += [f"| {ad} | {y(v)} |" for ad, v in k.items()]
        p += ["", f"Spekülasyon filtresiyle elenen: {int(spek)} hisse.", ""]
    p += ["## Sınırlar", "",
          "- Kurum hedefleri, yabancı akışı ve makro puanı geçmişte bilinmediği için skorda yok (ağırlığın ~%35'i).",
          "- Tedbir (VBTS) geçmişi yok; bu filtre uygulanamadı. Temettü dahil değil.",
          "- Pay sayısı bugünkü sayıdır; bedelli sermaye artırımı yapan şirketlerde geçmiş piyasa değeri hafif hatalı olabilir.",
          "- Yalnızca 2 başlangıç tarihi ve 10'ar hisse: şans payı yüksek, genelleme için geçmiş test raporlarına bakın.",
          "- Bankalarda bilanço kalemleri farklı olduğundan F/K, PD/DD eksik kalabilir."]
    return "\n".join(p) + "\n"


def main() -> int:
    from src import tms29

    tms29.yukle()  # TMS 29 dönemi çeyreklik rakamları için TÜFE (ağ yoksa düzeltmesiz)
    import borsapy as bp

    from src import veri
    from src.geri_test import veri_hazirla
    from src.temel_skor import kurallari_oku

    kurallar = kurallari_oku()
    bugun = pd.Timestamp(date.today())
    tarihler = [bugun - pd.DateOffset(months=12), bugun - pd.DateOffset(months=6)]
    kodlar = [c["symbol"] for c in bp.Index("XUTUM").components]
    gunluk = {}
    for kod in kodlar:
        try:
            g = veri.fiyat_gecmisi(kod, "5y")
            if len(g) > 300:
                gunluk[kod] = g
        except Exception as e:
            print(f"[uyari] {kod}: {e}", file=sys.stderr)
    endeks = veri.endeks_gecmisi("XU100", "5y")["Close"]
    # Temel veri yalnızca o tarihlerde en likit olabilecek hisseler için (hız)
    adaylar = set()
    for t in tarihler:
        tutar = {k: float((g[g.index <= t]["Close"] * g[g.index <= t]["Volume"]).tail(126).mean()) for k, g in gunluk.items()}
        adaylar |= set(sorted(tutar, key=lambda k: -np.nan_to_num(tutar[k]))[:110])
    ceyrekler = [(y, c) for y in range(bugun.year - 3, bugun.year + 1) for c in (1, 2, 3, 4)]

    def pay_sayisi(kod):
        try:
            info = bp.Ticker(kod).info
            pd_ = info.get("marketCap")
            return kod, (pd_ / float(gunluk[kod]["Close"].iloc[-1])) if pd_ else np.nan
        except Exception:
            return kod, np.nan
    with ThreadPoolExecutor(max_workers=6) as h:
        temel = dict(zip(adaylar, h.map(lambda k: temel_veri(k, ceyrekler), adaylar)))
        pay = dict(h.map(pay_sayisi, adaylar))
    _, _, karsilastirma, _, _ = veri_hazirla({**kurallar["geri_test"], "evren_endeks": "XU030"})
    kiyas = {"BIST 100": endeks}
    for ad in ("Gram altın", "Enflasyon (TÜFE)"):
        if ad in karsilastirma:
            kiyas[ad] = karsilastirma[ad]
    bolumler = calistir(tarihler, {k: gunluk[k] for k in gunluk}, endeks, pay, temel, kurallar["agirliklar"], kiyas)
    metin = rapor(bolumler)
    (KOK / "raporlar" / f"zaman_yolculugu_{date.today().isoformat()}.md").write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
