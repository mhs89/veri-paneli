"""Kriz / risk-off çıkışı: "burası tehlikeli" deyip hisseden çıkmak, sakinleşince alttan geri almak.

Fiyat stopu değildir (tek hissenin düşüşüne bakmaz); piyasa ortamına bakar. Kullanıcı kuralı (8 Ara 2026):
fon krizi, savaş gibi bir tehlike sinyali gelince para altın / katılım fonuna geçsin, dipten dönünce geri alınsın.

Günlük sinyaller (o günün kapanışında bilinenle; işlem ertesi gün kapanıştan):
  kur      : dolar/TL 5 iş gününde %4'ten fazla yükseldi
  endeks   : BIST 100 5 iş gününde %8'den fazla düştü
  oynaklik : BIST 100'ün 10 günlük oynaklığı son bir yılın ortancasının 2 katını ve yıllık %40'ı geçti
  vix      : VIX 30'un üstünde ya da 5 günde %50'den fazla yükseldi (küresel korku)
En az ikisi aynı gün yanarsa ALARM: hisse satılır, para %50 altın + %50 katılım fonuna geçer.
Tekrar giriş: son 10 iş günü hiç sinyal yok VE BIST 100 kapanışı 10 günlük ortalamasının üstünde (dipten dönüş)
VE son 5 günün hacmi 20 günlük ortalamanın altında değil (dönüş hacimle).
Eşikler ve kurallar test sonuçlarına bakılmadan önce belirlendi.

Ölçülemeyenler: CDS geçmişi ücretsiz kaynakta yok; haber / KAP / savaş anahtar kelimeleri ve endeks genişliği
geçmişe dönük elde yok; fon akışı kaydı yeni başladı. Bunlar canlıda ek uyarı olarak eklenebilir, testte yok.

    python -m src.kriz_testi   -> raporlar/kriz_testi_<tarih>.md, data/kriz_karar.json
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
KARAR_DOSYASI = KOK / "data" / "kriz_karar.json"
REFERANS = (pd.Timestamp("2020-01-01"), pd.Timestamp("2025-12-31"))
MALIYET = 0.002          # her geçişte (satış veya alış) komisyon + kayma
SINYALLER = {
    "kur": "dolar/TL 5 günde %4+ yükseldi",
    "endeks": "BIST 100 5 günde %8+ düştü",
    "oynaklik": "BIST 100 oynaklığı patladı (10 günlük, yıllık ortancanın 2 katı ve %40 üstü)",
    "vix": "VIX 30 üstü ya da 5 günde %50+ arttı",
}
KRIZLER = [  # (ad, başlangıç, bitiş) – değerlendirme pencereleri, sinyal tanımında kullanılmadı
    ("Mart 2020 COVID", "2020-02-17", "2020-06-30"),
    ("Aralık 2021 kur şoku", "2021-11-01", "2022-02-28"),
    ("Mayıs 2023 seçimi", "2023-04-01", "2023-07-31"),
    ("Mart 2025 (19 Mart)", "2025-03-01", "2025-06-30"),
    ("2026 (fon krizi dahil, örneklem dışı)", "2026-01-01", None),
]


# ----------------------------------------------------------------- sinyaller
def sinyaller(endeks: pd.Series, dolar: pd.Series | None, vix: pd.Series | None) -> pd.DataFrame:
    idx = endeks.index
    s = pd.DataFrame(index=idx)
    if dolar is not None and len(dolar.dropna()):
        d = dolar.reindex(idx).ffill()
        s["kur"] = (d.pct_change(5, fill_method=None) > 0.04).where(d.shift(5).notna())
    s["endeks"] = (endeks.pct_change(5, fill_method=None) < -0.08).where(endeks.shift(5).notna())
    r = endeks.pct_change(fill_method=None)
    oyn = r.rolling(10).std() * 252 ** 0.5
    ortanca = oyn.rolling(250, min_periods=120).median()
    s["oynaklik"] = ((oyn > 2 * ortanca) & (oyn > 0.40)).where(ortanca.notna())
    if vix is not None and len(vix.dropna()):
        v = vix.reindex(idx).ffill()
        s["vix"] = ((v > 30) | (v.pct_change(5, fill_method=None) > 0.50)).where(v.notna())
    return s


def alarm_durumu(s: pd.DataFrame, endeks: pd.Series, hacim: pd.Series | None = None,
                 en_az: int = 2, sakin_gun: int = 10) -> pd.Series:
    """Her gün kapanışta: risk-off'ta mıyız (True) – alarm başlangıcından tekrar giriş koşuluna kadar."""
    yanan = s.fillna(False).astype(int).sum(axis=1)
    alarm_gunu = yanan >= en_az
    herhangi = yanan >= 1
    sakin = ~herhangi.rolling(sakin_gun, min_periods=sakin_gun).max().fillna(1).astype(bool)
    donus = endeks > endeks.rolling(10).mean()
    if hacim is not None and len(hacim.dropna()):
        h = hacim.reindex(endeks.index)
        hacimli = (h.rolling(5).mean() >= h.rolling(20).mean()).fillna(True)
    else:
        hacimli = pd.Series(True, index=endeks.index)
    durum, ic = [], False
    for t in endeks.index:
        if not ic and alarm_gunu.at[t]:
            ic = True
        elif ic and sakin.at[t] and donus.at[t] and hacimli.at[t]:
            ic = False
        durum.append(ic)
    return pd.Series(durum, index=endeks.index)


# ----------------------------------------------------------------- simülasyon
def simule(hisse_agirlik: pd.Series, getiri: pd.DataFrame, siginak: dict[str, float]) -> pd.Series:
    """Günlük. hisse_agirlik: o gün kapanışta hedeflenen hisse payı (ertesi gün uygulanır); kalan sığınağa."""
    w = hisse_agirlik.shift(1).reindex(getiri.index).ffill().fillna(1.0)
    kalan = 1 - w
    r = w * getiri["hisse"].fillna(0.0)
    for v, pay in siginak.items():
        r = r + kalan * pay * getiri[v].fillna(0.0) if v in getiri else r
    degisim = w.diff().abs().fillna(0.0)
    r = r - degisim * MALIYET
    return (1 + r).cumprod()


def epizotlar(durum: pd.Series, endeks: pd.Series) -> pd.DataFrame:
    """Her alarm: çıkış ve tekrar giriş tarihi, aradaki BIST 100 değişimi. Geri alım çıkıştan pahalıysa yanlış alarm."""
    d = durum.astype(int).diff().fillna(durum.astype(int))
    baslar, bitler = list(d[d == 1].index), list(d[d == -1].index)
    satirlar = []
    for b in baslar:
        sonra = [x for x in bitler if x > b]
        e = sonra[0] if sonra else None
        cikis = endeks.shift(-1).get(b, endeks.loc[b])     # ertesi gün kapanıştan çıkılır
        giris = endeks.shift(-1).get(e) if e is not None else None
        en_dusuk = endeks[b:e].min() if e is not None else endeks[b:].min()
        satirlar.append({
            "Alarm": b, "Geri alım": e if e is not None else "devam ediyor",
            "Gün": int(((e or endeks.index[-1]) - b).days),
            "Kaçınılan / kaçırılan (BIST 100)": (giris / cikis - 1) if giris and pd.notna(giris) and pd.notna(cikis) else None,
            "Alarmdan sonraki en dip": en_dusuk / endeks.loc[b] - 1,
        })
    o = pd.DataFrame(satirlar)
    if len(o):
        o["Sonuç"] = o["Kaçınılan / kaçırılan (BIST 100)"].map(
            lambda v: "–" if v is None or pd.isna(v) else ("doğru alarm (daha ucuza geri alındı)" if v < 0
                                                           else "yanlış alarm (daha pahalıya geri alındı)"))
    return o


def ozet(deger: pd.Series, tufe: pd.Series | None = None) -> dict:
    d = deger.dropna()
    if len(d) < 5:
        return {}
    yil = (d.index[-1] - d.index[0]).days / 365.25
    toplam = d.iloc[-1] / d.iloc[0] - 1
    o = {"Yıllık getiri": (1 + toplam) ** (1 / yil) - 1 if yil > 0 else None, "Toplam getiri": toplam,
         "En büyük düşüş": float((d / d.cummax() - 1).min())}
    if tufe is not None and len(tufe.dropna()):
        tt = tufe.reindex(d.index, method="ffill").dropna()
        if len(tt) > 1:
            o["Reel toplam"] = (1 + toplam) / (tt.iloc[-1] / tt.iloc[0]) - 1
    return o


def karar(ozet_ref: pd.DataFrame, donem: pd.DataFrame, ana: str, taban: str) -> dict:
    """Ölçüt test öncesinde belirlendi: al-tut'a göre yıllık getiriden en fazla 1 puan kaybetmemeli, en büyük
    düşüşü en az 5 puan azaltmalı ve sonucun farklı olduğu 6 aylık dönemlerin en az yarısında daha iyi olmalı."""
    o = ozet_ref.set_index("Strateji")
    if ana not in o.index or taban not in o.index:
        return {"kullan": False, "neden": "veri yok"}
    dg = o.at[ana, "Yıllık getiri"] - o.at[taban, "Yıllık getiri"]
    dd = o.at[ana, "En büyük düşüş"] - o.at[taban, "En büyük düşüş"]
    fark = (pd.to_numeric(donem.get(ana), errors="coerce") - pd.to_numeric(donem.get(taban), errors="coerce")).dropna()
    fark = fark[fark.abs() >= 0.005]
    iyi, kotu = int((fark > 0).sum()), int((fark < 0).sum())
    kullan = bool(dg >= -0.01 and dd >= 0.05 and iyi >= kotu and iyi + kotu > 0)
    return {"kullan": kullan,
            "neden": (f"yıllık getiri farkı {dg*100:+.1f} puan, en büyük düşüş farkı {dd*100:+.1f} puan, "
                      f"farklı sonuç veren {iyi + kotu} altı aylık dönemin {iyi}'inde daha iyi")}


def kriz_tablosu(seriler: dict[str, pd.Series], durum: pd.Series) -> pd.DataFrame:
    satirlar = []
    for ad, bas, bit in KRIZLER:
        b = pd.Timestamp(bas)
        e = pd.Timestamp(bit) if bit else None
        r = {"Dönem": ad}
        for sad, s in seriler.items():
            p = s[(s.index >= b) & ((s.index <= e) if e is not None else True)].dropna()
            r[sad] = float(p.iloc[-1] / p.iloc[0] - 1) if len(p) > 2 else None
        dd = durum[(durum.index >= b) & ((durum.index <= e) if e is not None else True)].astype(int)
        basla = dd[dd.diff() == 1].index
        if len(dd) and dd.iloc[0] == 1:
            r["Alarm"] = "dönem başında zaten alarmda"
        else:
            r["Alarm"] = ", ".join(f"{t:%d.%m.%Y}" for t in basla) if len(basla) else "yok"
        satirlar.append(r)
    return pd.DataFrame(satirlar)


# ----------------------------------------------------------------- veri ve rapor
def veri_topla(bas: str = "2018-06-01"):
    import borsapy as bp

    from src import katilim_fonu, veri
    from src.temel_skor import kurallari_oku

    xu = veri.endeks_gecmisi("XU100", "10y")
    xu.index = pd.to_datetime(xu.index).tz_localize(None)
    xu = xu[xu.index >= bas]
    endeks = pd.to_numeric(xu["Close"], errors="coerce").dropna()
    hacim = pd.to_numeric(xu["Volume"], errors="coerce") if "Volume" in xu else None
    seriler = {"hisse": endeks}
    for ad, kod in (("altin", "gram-altin"), ("dolar", "USD")):
        try:
            h = bp.FX(kod).history(start=bas)
            s = pd.to_numeric(h["Close"], errors="coerce")
            s.index = pd.to_datetime(s.index).tz_localize(None)
            seriler[ad] = s.dropna()
        except Exception as e:
            print(f"[uyari] {kod}: {e}", file=sys.stderr)
    kod, fon = katilim_fonu.seri(kurallari_oku()["geri_test"].get("nakit_fon_kodu") or "otomatik", bas)
    if fon is not None:
        from src import vergi
        seriler["fon"] = vergi.net_seri(fon)   # kazançtan stopaj sonrası
    vix = None
    try:
        import yfinance as yf
        v = yf.Ticker("^VIX").history(start=bas, auto_adjust=False)["Close"]
        v.index = pd.to_datetime(v.index).tz_localize(None).normalize()
        vix = v.dropna()
    except Exception as e:
        print(f"[uyari] VIX: {e}", file=sys.stderr)
    tufe = None
    try:
        t = bp.Inflation().tufe(start=bas)
        t.index = pd.to_datetime(t.index).tz_localize(None)
        tufe = (1 + t["MonthlyInflation"].sort_index() / 100).cumprod()
    except Exception as e:
        print(f"[uyari] TÜFE: {e}", file=sys.stderr)
    fon_adi = f"katılım fonu {kod} ({fon.index[0]:%m.%Y}'den beri; öncesinde getiri 0)" if fon is not None else "veri yok (getiri 0)"
    return seriler, hacim, vix, tufe, fon_adi


def _yuzde(t: pd.DataFrame, haric=("Strateji", "Dönem", "Alarm", "Geri alım", "Gün", "Sonuç")) -> pd.DataFrame:
    t = t.copy()
    for c in t.columns:
        if c in haric:
            continue
        t[c] = t[c].map(lambda v: f"%{v*100:+.0f}" if v is not None and pd.notna(v) else "–")
    return t


def bugun(s: pd.DataFrame, durum: pd.Series) -> str:
    son = s.iloc[-1]
    satir = [f"- {'🔴' if bool(son.get(k)) is True else '⚪'} {SINYALLER[k]}" for k in SINYALLER if k in s]
    ne = "**RİSK-OFF (alarm sürüyor)**" if bool(durum.iloc[-1]) else "**Normal (alarm yok)**"
    return f"Son gün ({s.index[-1]:%d.%m.%Y}): {ne}\n\n" + "\n".join(satir)


def main() -> int:
    from src.dagilim_testi import donemler

    seriler, hacim, vix, tufe, fon_adi = veri_topla()
    fiyat = pd.DataFrame(seriler).sort_index()
    fiyat = fiyat[fiyat["hisse"].notna()].ffill()
    endeks = fiyat["hisse"]
    s = sinyaller(endeks, fiyat.get("dolar"), vix)
    durum = alarm_durumu(s, endeks, hacim)
    print(f"[bilgi] sinyal dolu %: " + ", ".join(f"{k} {s[k].notna().mean()*100:.0f}" for k in s), file=sys.stderr)
    getiri = fiyat.where(fiyat > 0).pct_change(fill_method=None).replace([float("inf"), float("-inf")], float("nan"))
    hisse_w = (~durum).astype(float)
    ana = "Kriz çıkışı (sığınak: %50 altın, %50 fon)"
    stratejiler = {
        "Al-tut (BIST 100)": (pd.Series(1.0, index=endeks.index), {}),
        ana: (hisse_w, {"altin": 0.5, "fon": 0.5}),
        "Kriz çıkışı (sığınak: altın)": (hisse_w, {"altin": 1.0}),
        "Kriz çıkışı (sığınak: katılım fonu)": (hisse_w, {"fon": 1.0}),
    }

    def bolum(bas, bit=None):
        g = getiri[(getiri.index >= bas) & ((getiri.index <= bit) if bit is not None else True)]
        return {ad: simule(w, g, sg) for ad, (w, sg) in stratejiler.items()}
    ref = bolum(*REFERANS)
    oos = bolum(REFERANS[1] + pd.Timedelta(days=1))
    ozet_ref = pd.DataFrame([{"Strateji": a, **ozet(d, tufe)} for a, d in ref.items()])
    ozet_oos = pd.DataFrame([{"Strateji": a, **ozet(d, tufe)} for a, d in oos.items() if len(d) > 5])
    tum = bolum(REFERANS[0])
    donem = donemler(tum, tufe, REFERANS[0], endeks.index[-1])
    bitis = lambda d: pd.Timestamp(int(d.split("-")[1][3:]), int(d.split("-")[1][:2]), 1)
    ref_donem = donem[[bitis(d) <= REFERANS[1] for d in donem["Dönem"]]]
    k = karar(ozet_ref, ref_donem, ana, "Al-tut (BIST 100)")
    ep = epizotlar(durum, endeks)
    if len(ep):
        ep = ep[ep["Alarm"] >= REFERANS[0] - pd.Timedelta(days=60)].reset_index(drop=True)
    ep_ref = ep[ep["Alarm"] <= REFERANS[1]] if len(ep) else ep
    dogru = int((ep_ref["Sonuç"].str.startswith("doğru")).sum()) if len(ep_ref) else 0
    yanlis = int((ep_ref["Sonuç"].str.startswith("yanlış")).sum()) if len(ep_ref) else 0
    kt = kriz_tablosu({"Al-tut (BIST 100)": tum["Al-tut (BIST 100)"], ana: tum[ana]}, durum)

    KARAR_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
    KARAR_DOSYASI.write_text(json.dumps({**k, "alarm_sayisi": len(ep_ref), "dogru": dogru, "yanlis": yanlis,
                                         "risk_off": bool(durum.iloc[-1]), "_tarih": date.today().isoformat()},
                                        ensure_ascii=False, indent=1), encoding="utf-8")
    ep_md = _yuzde(ep.assign(**{"Alarm": ep["Alarm"].map(lambda t: f"{t:%d.%m.%Y}"),
                                "Geri alım": ep["Geri alım"].map(lambda t: t if isinstance(t, str) else f"{t:%d.%m.%Y}")})
                   ).to_markdown(index=False) if len(ep) else "Alarm yok."
    sinyal_md = "\n".join(f"- **{k2}:** {v}" for k2, v in SINYALLER.items())
    metin = f"""# Kriz çıkışı testi ({date.today():%d.%m.%Y})

"Burası tehlikeli" deyip hisseden çıkmak, sakinleşince alttan geri almak işe yarar mıydı? Fiyat stopu değil,
piyasa ortamı kuralı. Hisse = BIST 100 (temettü hariç), altın = gram altın, fon = {fon_adi}.
Sinyal günün kapanışında, işlem ertesi gün kapanışta; her geçişte %{MALIYET*100:.1f} maliyet. Bilgi amaçlıdır.

{bugun(s, durum)}

## Kurallar (test öncesinde belirlendi)

{sinyal_md}

En az ikisi aynı gün yanarsa **alarm**: hisse satılır, para sığınağa geçer. **Geri alım:** son 10 iş günü hiç sinyal
yok, BIST 100 10 günlük ortalamasının üstüne çıktı ve dönüş hacimli (5 günlük hacim ≥ 20 günlük).

## Sonuç: {'İŞE YARIYOR' if k['kullan'] else 'işe yaramıyor'}

{k['neden']}. Ölçüt: al-tut'a göre yıllık getiriden en fazla 1 puan kaybetmemeli, en büyük düşüşü en az 5 puan
azaltmalı, farklı sonuç veren 6 aylık dönemlerin en az yarısında daha iyi olmalı.

2020-2025'te {len(ep_ref)} alarm: {dogru} doğru (daha ucuza geri alındı), {yanlis} yanlış (daha pahalıya geri alındı).

## 2020-2025

{_yuzde(ozet_ref).to_markdown(index=False) if len(ozet_ref) else "–"}

## Gerçek kriz dönemlerinde

{_yuzde(kt).to_markdown(index=False)}

## Her alarm

{ep_md}

## Her 6 aylık dönem

{_yuzde(donem).to_markdown(index=False) if len(donem) else "–"}

## 2026 kontrolü (kurallar bu dönemi görmedi)

{_yuzde(ozet_oos).to_markdown(index=False) if len(ozet_oos) else "–"}

## Sınırlar

- CDS, haber/KAP/savaş anahtar kelimeleri ve endeks genişliğinin geçmişi elde yok; testte yalnızca fiyat sinyalleri var.
  Canlıda haber ve düzenleyici duyuruları ek uyarı olarak gösterilebilir, ama karar kuralı bunlarla test edilmedi.
- Fon akışı kaydı Aralık 2026'da başladı; kayıt uzayınca sinyale eklenip aynı ölçütle test edilecek.
- Canlı kurala eklemek ayrı bir karardır.
"""
    (KOK / "raporlar" / f"kriz_testi_{date.today().isoformat()}.md").write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
