"""Sektör ileri testi: her hafta en güçlü sektörler dondurulur, 13 ve 26 hafta sonra gerçekte ne olduğu ölçülür.

Geri test (src/sektor_senaryo.py) geçmişe bakar; bu kayıt ise kuralın bugün verdiği sektör seçimini değiştirilemez
şekilde saklar. Kural, zamanlama testinden seçilen ve önceden kaydedilen kuraldır (config/on_kayit.yaml,
test: sektor_takip): bugünkü sektör endeksi üyelerinin eşit ağırlıklı sepetleri, 13 haftalık getiriye göre en
güçlü 3 sektör. O haftanın üyeleri ve kapanışları da dondurulur; sonuç sonradan değişen üyelikten etkilenmez.

Ölçü: seçilen 3 sektörün ortalama getirisi − tüm sektörlerin eşit ağırlığı; aynı haftanın bütün 3'lü sektör
birleşimlerine göre yüzdelik (rastgele 3 sektör). Sonradan fiyatı bulunamayan hisse (borsadan çıkan) dışarıda
kalır ve sayısı yazılır. Bilgi amaçlıdır, yatırım tavsiyesi değildir.

Ayrıca data/sektor_senaryo.json'daki "şu an" bölümü (en güçlü sektörler, açık senaryolar) her hafta tazelenir;
senaryoların geçmişte tutup tutmadığı ağır testten (src/sektor_senaryo.py) gelir, burada yeniden hesaplanmaz.

    python -m src.sektor_takip -> data/sektor_takip/, raporlar/sektor_takip.md, data/sektor_senaryo.json
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from src import sektor_senaryo as ss

KOK = Path(__file__).resolve().parent.parent
KLASOR = KOK / "data" / "sektor_takip"
RAPOR = KOK / "raporlar" / "sektor_takip.md"
DURUM = KOK / "data" / "sektor_senaryo.json"
BAKIS = 13
ADET = 3
UFUKLAR = {"13 hafta": 91, "26 hafta": 182}


# ----------------------------------------------------------------- saf fonksiyonlar (testli)
def haftalik_getiri(kapanis: pd.DataFrame) -> pd.DataFrame:
    """Günlük kapanışlardan haftalık (cuma) getiri."""
    h = kapanis.resample("W-FRI").last()
    return h.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(-0.6, 1.5)


def secim(kapanis: pd.DataFrame, harita: dict[str, str], bakis: int = BAKIS) -> pd.DataFrame:
    """Sektörlerin bakis haftalık gücüne göre sırası. Sütunlar: sektor, sira, guc, uyeler."""
    sek_g = ss.sepetler(haftalik_getiri(kapanis), harita)
    endeks = (1 + sek_g.fillna(0.0)).cumprod()
    if len(endeks) <= bakis:
        return pd.DataFrame(columns=["sektor", "sira", "guc", "uyeler"])
    guc = (endeks.iloc[-1] / endeks.iloc[-1 - bakis] - 1).dropna().sort_values(ascending=False)
    uyeler = {}
    for kod, sek in harita.items():
        if kod in kapanis.columns and kapanis[kod].notna().any():
            uyeler.setdefault(sek, []).append(kod)
    return pd.DataFrame({"sektor": guc.index, "sira": range(1, len(guc) + 1), "guc": guc.to_numpy(),
                         "uyeler": [";".join(sorted(uyeler.get(s, []))) for s in guc.index]})


def dondur(tablo: pd.DataFrame, kapanis: pd.DataFrame, tarih: date, klasor: Path = KLASOR) -> Path | None:
    """Haftanın seçimini ve üyelerin o günkü kapanışını kaydeder. Aynı ISO haftası zaten varsa dokunmaz."""
    if tablo is None or tablo.empty:
        return None
    klasor.mkdir(parents=True, exist_ok=True)
    for y in klasor.glob("secim_*.csv"):
        if date.fromisoformat(y.stem[6:]).isocalendar()[:2] == tarih.isocalendar()[:2]:
            return None
    yol = klasor / f"secim_{tarih.isoformat()}.csv"
    tablo.to_csv(yol, index=False)
    son = kapanis[kapanis.index <= pd.Timestamp(tarih)].ffill().iloc[-1]
    satir = [{"kod": k, "sektor": r.sektor, "kapanis": float(son[k])}
             for r in tablo.itertuples() for k in str(r.uyeler).split(";") if k and k in son and pd.notna(son[k])]
    pd.DataFrame(satir).to_csv(klasor / f"fiyat_{tarih.isoformat()}.csv", index=False)
    return yol


def kayitlar(klasor: Path = KLASOR) -> dict[date, tuple[pd.DataFrame, pd.DataFrame]]:
    out = {}
    for y in sorted(klasor.glob("secim_*.csv")):
        t = y.stem[6:]
        f = klasor / f"fiyat_{t}.csv"
        if f.exists():
            out[date.fromisoformat(t)] = (pd.read_csv(y), pd.read_csv(f))
    return out


def _fiyat(seri: pd.Series, gun: date) -> float | None:
    s = seri[seri.index <= pd.Timestamp(gun)].dropna()
    return float(s.iloc[-1]) if len(s) else None


def degerlendir(tablo: pd.DataFrame, fiyat: pd.DataFrame, bas: date, kapanis: pd.DataFrame, bugun: date,
                adet: int = ADET) -> dict:
    """Bir haftanın seçimi için bugüne kadar ve 13/26 hafta ufkunda sonuç."""
    secilen = list(tablo.sort_values("sira")["sektor"].head(adet))
    sonuc = {"tarih": bas, "secilen": secilen}
    for ad, bit in {"bugüne kadar": bugun, **{u: bas + timedelta(days=g) for u, g in UFUKLAR.items()}}.items():
        if bit > bugun or bit <= bas:
            sonuc[ad] = None
            continue
        getiriler, eksik = {}, 0
        for r in fiyat.itertuples():
            son = _fiyat(kapanis[r.kod], bit) if r.kod in kapanis else None
            if son is None or not r.kapanis:
                eksik += 1
                continue
            getiriler.setdefault(r.sektor, []).append(son / r.kapanis - 1)
        sek = pd.Series({s: float(np.mean(v)) for s, v in getiriler.items()})
        if not set(secilen) <= set(sek.index) or len(sek) < adet + 1:
            sonuc[ad] = None
            continue
        sec = float(sek[secilen].mean())
        hepsi = float(sek.mean())
        birlesim = np.array([sek[list(c)].mean() for c in combinations(sek.index, adet)])
        sonuc[ad] = {"secilen": sec, "esit": hepsi, "fazla": sec - hepsi,
                     "yuzdelik": float((birlesim < sec).mean()), "eksik": eksik,
                     "sektorler": {s: float(sek[s]) for s in secilen}}
    return sonuc


def ozet(sonuclar: list[dict], ufuk: str, adim: int) -> dict | None:
    """Örtüşmeyen gözlemler (ilk kayıttan itibaren her `adim` haftada bir) ve tüm haftalar için özet."""
    tum = [s for s in sonuclar if s.get(ufuk)]
    if not tum:
        return None
    ilk = min(s["tarih"] for s in sonuclar)
    ortusmeyen = [s for s in tum if ((s["tarih"] - ilk).days // 7) % adim == 0]

    def ort(liste):
        f = [s[ufuk]["fazla"] for s in liste]
        return {"gozlem": len(f), "ort_fazla": float(np.mean(f)) if f else None,
                "onde": float(np.mean([v > 0 for v in f])) if f else None,
                "ort_yuzdelik": float(np.mean([s[ufuk]["yuzdelik"] for s in liste])) if liste else None}
    return {"tum": ort(tum), "ortusmeyen": ort(ortusmeyen)}


def rapor(sonuclar: list[dict], bugun: date) -> str:
    def y(v, isaret=True):
        return "–" if v is None else (f"%{v*100:+.1f}" if isaret else f"%{v*100:.0f}")
    satir = [f"# Sektör ileri testi ({bugun:%d.%m.%Y})", "",
             f"Kural (önceden kayıtlı): {BAKIS} haftalık getiriye göre en güçlü {ADET} sektör, her hafta dondurulur. "
             "Fazla = seçilen sektörlerin ortalaması − tüm sektörlerin eşit ağırlığı. Yüzdelik = aynı haftanın bütün "
             f"{ADET}'lü sektör birleşimlerine göre. Kayıt 10.12.2026'da başladı; geri testten bağımsız ilk kanıt budur. "
             "Bilgi amaçlıdır, yatırım tavsiyesi değildir.", "", "## Özet", ""]
    if not sonuclar:
        return "\n".join(satir + ["Henüz kayıt yok."]) + "\n"
    satir += ["| Ufuk | Ölçülen hafta | Ortalama fazla | Önde olunan hafta | Ortalama yüzdelik | "
              "Örtüşmeyen gözlem | Örtüşmeyen ort. fazla |", "|" + "---|" * 7]
    for u, adim in (("13 hafta", 13), ("26 hafta", 26)):
        o = ozet(sonuclar, u, adim)
        if not o:
            satir.append(f"| {u} | 0 | – | – | – | 0 | – |")
            continue
        t, r = o["tum"], o["ortusmeyen"]
        satir.append(f"| {u} | {t['gozlem']} | {y(t['ort_fazla'])} | {y(t['onde'], False)} | "
                     f"{y(t['ort_yuzdelik'], False)} | {r['gozlem']} | {y(r['ort_fazla'])} |")
    satir += ["", "Haftalar birbirine örtüşür (13 haftalık ufukta ardışık 13 hafta aynı dönemi paylaşır); karar için "
              "örtüşmeyen gözlemlere bakın. 26 haftalık ufukta anlamlı bir yargı için en az 4-6 örtüşmeyen gözlem gerekir.",
              "", "## Haftalar", "",
              "| Dondurma | Seçilen sektörler | Bugüne kadar fazla | 13 hafta fazla | 13h yüzdelik | 26 hafta fazla | 26h yüzdelik |",
              "|" + "---|" * 7]
    for s in sorted(sonuclar, key=lambda s: s["tarih"], reverse=True):
        b, a, c = s.get("bugüne kadar"), s.get("13 hafta"), s.get("26 hafta")
        satir.append(f"| {s['tarih']:%d.%m.%Y} | {', '.join(s['secilen'])} | {y(b and b['fazla'])} | "
                     f"{y(a and a['fazla'])} | {y(a and a['yuzdelik'], False)} | {y(c and c['fazla'])} | "
                     f"{y(c and c['yuzdelik'], False)} |")
    return "\n".join(satir) + "\n"


def durum_guncelle(eski: dict, yeni: dict, ileri: dict) -> dict:
    """Ağır testin senaryo geçmişini koruyarak "şu an" bölümünü tazeler."""
    gecmis = dict(eski.get("senaryo_gecmisi") or {})
    for a in eski.get("acik_senaryolar") or []:
        gecmis.setdefault(a["senaryo"], a.get("gecmiste") or {})
    for a in yeni.get("acik_senaryolar") or []:
        a["gecmiste"] = gecmis.get(a["senaryo"], {})
    return {**eski, **yeni, "senaryo_gecmisi": gecmis, "ileri_test": ileri,
            "guncellendi": date.today().isoformat()}


# ----------------------------------------------------------------- çalıştırma
def _gunluk(seri: pd.Series) -> pd.Series:
    s = pd.to_numeric(seri, errors="coerce")
    s.index = pd.to_datetime(s.index).tz_localize(None)
    return s.sort_index()


def main() -> int:
    from concurrent.futures import ThreadPoolExecutor

    import borsapy as bp

    from src import evren as ev
    from src import veri

    harita = ev.sektor_haritasi()
    onceki = kayitlar()
    kodlar = set(harita)
    for _, f in onceki.values():
        kodlar |= set(f["kod"])

    def bir(kod):
        try:
            g = veri.kurumsal_islem_duzelt(veri._standartlastir(bp.Ticker(kod).history(period="2y")), kod)
            return kod, _gunluk(g["Close"]) if len(g) > 20 else None
        except Exception as e:
            print(f"[uyari] {kod}: {type(e).__name__}: {e}", file=sys.stderr)
            return kod, None

    with ThreadPoolExecutor(max_workers=8) as h:
        kapanis = pd.DataFrame({k: v for k, v in h.map(bir, sorted(kodlar)) if v is not None})
    if kapanis.empty:
        print("[hata] fiyat alınamadı", file=sys.stderr)
        return 1
    son_gun = kapanis.index[-1].date()
    print(f"[bilgi] {kapanis.shape[1]} hisse, son veri {son_gun}", file=sys.stderr)

    tablo = secim(kapanis[[k for k in harita if k in kapanis]], harita)
    if dondur(tablo, kapanis, son_gun):
        print(f"[bilgi] {son_gun} seçimi donduruldu: {', '.join(tablo['sektor'].head(ADET))}", file=sys.stderr)

    sonuclar = [degerlendir(t, f, d, kapanis, son_gun) for d, (t, f) in kayitlar().items()]
    RAPOR.parent.mkdir(parents=True, exist_ok=True)
    RAPOR.write_text(rapor(sonuclar, son_gun), encoding="utf-8")

    # Şu an: güçlü sektörler + açık senaryolar (son 2 yılın verisiyle)
    sek_g = ss.sepetler(haftalik_getiri(kapanis[[k for k in harita if k in kapanis]]), harita)
    brent = dolar = faiz = None
    try:
        import yfinance as yf
        brent = _gunluk(yf.Ticker("BZ=F").history(period="2y", auto_adjust=False)["Close"]).resample("W-FRI").last()
    except Exception as e:
        print(f"[uyari] Brent: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        dolar = _gunluk(veri._standartlastir(bp.FX("USD").history(period="2y"))["Close"]).resample("W-FRI").last()
    except Exception as e:
        print(f"[uyari] dolar: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        f = bp.TCMB().history("policy", period="max")
        sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
        f = _gunluk(f[sut[0]]).dropna()
        faiz = f[~f.index.duplicated(keep="last")].resample("W-FRI").last().ffill()
    except Exception as e:
        print(f"[uyari] faiz: {type(e).__name__}: {e}", file=sys.stderr)
    tetik = ss.tetikleyiciler(brent, faiz, dolar, sek_g.index)
    eski = json.loads(DURUM.read_text(encoding="utf-8")) if DURUM.exists() else {}
    yeni = ss.su_an(sek_g, tetik, {})
    o13, o26 = ozet(sonuclar, "13 hafta", 13), ozet(sonuclar, "26 hafta", 26)
    ileri = {"baslangic": min(d.isoformat() for d in kayitlar()) if kayitlar() else None,
             "hafta": len(sonuclar), "13 hafta": o13, "26 hafta": o26}
    DURUM.write_text(json.dumps(durum_guncelle(eski, yeni, ileri), ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
