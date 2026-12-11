""""Alfa hisse" yöntemi geçmiş testi: tek hisseye yoğunlaşma + hisseye özgü emtia sürücüsü (10 Ara 2026, kullanıcı isteği).

Kaynak: Kuzey Borsa videoları (arastirma/kuzeyborsa-videolar-2026-12-10.md). Anlatılan: portföyün en büyük payı
(~%35) en beklentili TEK hisseye ("alfa") gider; alfa derin tahtalı büyük şirketlerden seçilir; her hissenin izlenen
bir sürücüsü vardır (TUPRS için Brent: "Brent grafiği TUPRS'tan önemli"); hedefe gelince alfa değişir (ASTOR -> TUPRS).
Önceki test (src/kuzey_testi.py, K1) 10 eşit yer kullandı ve rastgele seçimi geçmedi; burada farklı olan yoğunlaşma
ve sürücü. Sabitler sonuçlara bakılmadan yazıldı (config/on_kayit.yaml, alfa_testi, 10.12.2026).

KONTROL: her ayın 15'i, o gün bilinen fiyat/bilanço/sürücü; işlem ertesi açılış.
PORTFÖY: %35 alfa (tek hisse) + %65 K1 portföyü (kuzey_testi ile aynı). Her kontrol günü %35/%65'e dengelenir.
  Alfa boşsa o pay katılım fonunda (KTV) bekler.
ALFA ALIMI: K1 alım kuralını geçen (adil değerin >=%20 altı, kârlı, reel faaliyet kârı büyüyor, NB/FAVÖK<3) ve o
  günün en likit 30 hissesi içindeki hisselerden en yüksek potansiyelli olan.
SÜRÜCÜ (config/makro.yaml sektor_duyarliligi metinlerinden): Kimya-petrol-plastik: Brent yükselişi lehte;
  Ulaştırma: Brent düşüşü lehte; Metal ana: çelik (HRC) yükselişi lehte. Diğer sektörlerin sürücüsü yok.
  Lehte = sürücünün son 26 hafta USD getirisi > 0.
ALFA ÇIKIŞI: bilanço bozuldu (K1 ile aynı) VEYA fiyat adil değere ulaştı (modeller medyanı, alt elemesiz) VEYA
  sürücü aleyhe döndü.
VARYANTLAR: A1 ana (sürücüsü olanda lehte şartı + aleyhe dönünce çık; sürücüsü olmayan serbest),
  A2 sürücü yok (yalnız yoğunlaşma), A3 alfa yalnız sürücüsü lehte hisselerden.
ŞANS KONTROLÜ: 500 deneme; alfa ayağı aynı günlerde en likit 30 içinden (R2: aynı sektörden) rastgele, K1 ayağı
  kuzey_testi'ndeki gibi rastgele; ikisi aynı ağırlıkla birleştirilir.

    python -m src.alfa_testi   -> raporlar/alfa_testi_<tarih>.md
"""
from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd

from src import kuzey_testi as kz
from src.kuzey_testi import Fiyat, Islem, Sonuc

TEST_ADI = "alfa_testi"
ALFA_PAY = 0.35
ALFA_LIKIT = 30
SURUCU_HAFTA = 26
RASTGELE_ADET = 500
TOHUM = 23

# sektör -> (sürücü kodu, yön): yön +1 sürücü yükselince lehte, -1 düşünce lehte
SURUCU = {
    "Kimya, petrol, plastik": ("BZ=F", 1),
    "Ulaştırma": ("BZ=F", -1),
    "Metal ana": ("HRC=F", 1),
}
SURUCU_ADI = {"BZ=F": "Brent petrol", "HRC=F": "Çelik (HRC)"}

VARYANTLAR = {
    "A1": "Ana kural: %35 alfa (sürücüsü olanda lehte şartı, aleyhe dönünce çık) + %65 K1",
    "A2": "Sürücüsüz: %35 alfa (yalnız yoğunlaşma) + %65 K1",
    "A3": "Sıkı: %35 alfa yalnız sürücüsü lehte hisselerden + %65 K1",
}


# ----------------------------------------------------------------- sürücü
def surucu_lehte(seriler: dict[str, pd.Series], sektor_adi: str | None, t: pd.Timestamp) -> bool | None:
    """Sektörün sürücüsü t günü bilinen veriyle lehte mi? Sürücü yoksa ya da veri yetersizse None."""
    if not sektor_adi or sektor_adi not in SURUCU:
        return None
    kod, yon = SURUCU[sektor_adi]
    s = seriler.get(kod)
    if s is None:
        return None
    s = pd.to_numeric(s, errors="coerce").dropna()
    a, b = s[s.index <= t], s[s.index <= t - pd.Timedelta(weeks=SURUCU_HAFTA)]
    if not len(a) or not len(b) or b.iloc[-1] <= 0 or (t - b.index[-1]).days > SURUCU_HAFTA * 7 + 21:
        return None
    return bool(yon * (a.iloc[-1] / b.iloc[-1] - 1) > 0)


# ----------------------------------------------------------------- alfa ayağı (tek yer)
def alfa_simule(kesitler: dict[pd.Timestamp, pd.DataFrame], gunluk: dict, varyant: str, bitis: pd.Timestamp,
                nakit: pd.Series | None = None, sektor: pd.Series | None = None,
                seriler: dict[str, pd.Series] | None = None) -> Sonuc:
    from src import evren_gecmisi as eg

    seriler = seriler or {}
    sektor = sektor if sektor is not None else pd.Series(dtype=object)
    f = Fiyat(gunluk)
    tarihler = sorted(t for t in kesitler if t <= bitis)
    deger, p, islemler, degerler, onceki = 1.0, None, [], {}, None
    for t in tarihler:
        df = kesitler[t]
        # 1) değerleme
        if p is None:
            if onceki is not None:
                deger *= kz._nakit_carpan(nakit, onceki, t)
        elif f.cikti_mi(p["kod"], t):
            son = float(gunluk[p["kod"]]["Close"].iloc[-1])
            deger = p["deger0"] * son / p["giris_fiyat"] * (1 + eg.AYRILIS_GETIRISI)
            p["islem"].cikis, p["islem"].neden, p["islem"].getiri = t, "borsadan çıktı", deger / p["deger0"] - 1
            p = None
        else:
            deger = p["deger0"] * kz._yer_deger(f, p["kod"], p["giris_t"], t, p["giris_fiyat"])
        # 2) çıkış
        cikan = None
        if p is not None and p["kod"] in df.index:
            s, neden = df.loc[p["kod"]], ""
            pah = pd.to_numeric(s.get("pahalilik"), errors="coerce")
            if bool(s.get("bozulma")):
                neden = "bilanço bozuldu"
            elif pd.notna(pah) and pah <= 0:
                neden = "adil değere ulaştı"
            elif varyant in ("A1", "A3") and surucu_lehte(seriler, sektor.get(p["kod"]), t) is False:
                neden = "sürücü aleyhe döndü"
            a = f.acilis(p["kod"], t) if neden else None
            if a is not None:
                deger = p["deger0"] * a / p["giris_fiyat"]
                p["islem"].cikis, p["islem"].neden, p["islem"].getiri = t, neden, a / p["giris_fiyat"] - 1
                cikan, p = p["kod"], None
        # 3) alım
        if p is None and "al" in df:
            sira = pd.to_numeric(df.get("likit_sira", pd.Series(0, index=df.index)), errors="coerce")
            aday = df[df["al"].astype(bool) & (sira < ALFA_LIKIT)]
            aday = aday[aday.index != cikan].sort_values("potansiyel", ascending=False)
            for kod in aday.index:
                d = surucu_lehte(seriler, sektor.get(kod), t)
                if (varyant == "A1" and d is False) or (varyant == "A3" and d is not True):
                    continue
                a = f.acilis(kod, t)
                if a is None:
                    continue
                isl = Islem(kod, t, None, sektor=str(sektor.get(kod, "") or ""))
                islemler.append(isl)
                p = {"kod": kod, "giris_t": t, "giris_fiyat": a, "deger0": deger, "islem": isl}
                break
        degerler[t] = deger
        onceki = t
    if p is not None:
        k = f.kapanis(p["kod"], bitis)
        p["islem"].getiri = (k / p["giris_fiyat"] - 1) if k else None
        p["islem"].neden = "dönem sonunda elde"
    return Sonuc(pd.Series(degerler, dtype=float), islemler)


def birlestir(alfa: pd.Series, k1: pd.Series, pay: float = ALFA_PAY) -> pd.Series:
    """Her kontrol günü %pay alfa / %(1-pay) K1'e dengelenen portföyün değeri (1'den başlar)."""
    d = pd.concat([alfa, k1], axis=1).dropna()
    if d.empty:
        return pd.Series(dtype=float)
    r = d.pct_change().fillna(0.0)
    return (1 + pay * r.iloc[:, 0] + (1 - pay) * r.iloc[:, 1]).cumprod()


def alfa_havuzu(kesitler: dict[pd.Timestamp, pd.DataFrame]) -> dict[pd.Timestamp, list[str]]:
    """Alfa ayağının rastgele kıyas evreni: en likit 30 içinde adil değeri hesaplanabilenler."""
    out = {}
    for t, df in kesitler.items():
        ok = pd.to_numeric(df["potansiyel"], errors="coerce").notna()
        if "likit_sira" in df:
            ok &= pd.to_numeric(df["likit_sira"], errors="coerce") < ALFA_LIKIT
        out[t] = list(df.index[ok])
    return out


def rastgele_kiyas(alfa: Sonuc, k1: Sonuc, kt, havuz_alfa, havuz_k1, gunluk, bitis, nakit=None, sektor=None,
                   adet: int = RASTGELE_ADET, tohum: int = TOHUM) -> dict | None:
    """Birleşik portföy ve alfa ayağı tek başına: aynı işlem takvimindeki rastgele seçimlerin yüzde kaçından iyi?"""
    from src import dogruluk as dg

    s_bir = kz.yillik(birlestir(alfa.deger, k1.deger))
    s_alfa = kz.yillik(alfa.deger)
    if s_bir is None:
        return None
    rng, f = np.random.default_rng(tohum), Fiyat(gunluk)
    rb, ra = [], []
    for _ in range(adet):
        ya = kz.rastgele_yol(alfa.islemler, kt, havuz_alfa, gunluk, bitis, rng, nakit, sektor, f, yer_sayisi=1)
        yk = kz.rastgele_yol(k1.islemler, kt, havuz_k1, gunluk, bitis, rng, nakit, sektor, f)
        b, a = kz.yillik(birlestir(ya, yk)), kz.yillik(ya)
        if b is not None:
            rb.append(b)
        if a is not None:
            ra.append(a)
    if not rb:
        return None

    def _o(s, r):
        r = np.array(r)
        y = float((r < s).mean())
        return {"strateji": s, "rastgele_medyan": float(np.median(r)), "rastgele_p90": float(np.quantile(r, dg.RASTGELE_ESIK)),
                "yuzdelik": y, "gecti": y >= dg.RASTGELE_ESIK, "adet": len(r)}

    return {"birlesik": _o(s_bir, rb), "alfa": _o(s_alfa, ra) if (ra and s_alfa is not None and alfa.islemler) else None}


# ----------------------------------------------------------------- rapor
def _surucu_md(seriler: dict, t: pd.Timestamp) -> list[str]:
    out = []
    for sek, (kod, yon) in SURUCU.items():
        d = surucu_lehte(seriler, sek, t)
        out.append(f"- {sek}: {SURUCU_ADI.get(kod, kod)} {'yükselişi' if yon > 0 else 'düşüşü'} lehte; "
                   f"son kontrol gününde: {'lehte' if d else ('aleyhte' if d is False else 'veri yok')}")
    return out


def rapor(s: dict) -> str:
    y, o = kz._y, kz._o
    r = [f"# \"Alfa hisse\" yöntemi geçmiş testi: yoğunlaşma + emtia sürücüsü ({date.today():%d.%m.%Y})", "",
         "Bilgi amaçlıdır, yatırım tavsiyesi değildir. Kurallar sonuçlara bakılmadan önce yazıldı "
         "(config/on_kayit.yaml, alfa_testi). Her karar o gün bilinen fiyat, bilanço ve sürücü verisiyle verildi.", "",
         f"Dönem: {s['bas']:%d.%m.%Y} - {s['bit']:%d.%m.%Y}. Kaynak: Kuzey Borsa videoları (alfa hisseye ~%35, "
         "derin tahtalı büyük şirket, hisseye özgü sürücü, hedefe gelince alfa değişir).", "", "## Kurallar", ""]
    r += [f"- **{k}:** {v}" for k, v in VARYANTLAR.items()]
    r += ["- K1 (kıyas): kuzey_testi ana kuralı, 10 eşit yer (önceki test, rastgele seçimi geçmemişti).",
          f"- Alfa: en likit {ALFA_LIKIT} hisse içinden K1 alım kuralını geçen en yüksek potansiyelli hisse; "
          "bilanço bozulunca, adil değere ulaşınca ya da (A1/A3) sürücü aleyhe dönünce satılır.", ""]
    r += ["### Sürücüler", ""] + s.get("surucu_md", []) + [f"Lehte: sürücünün son {SURUCU_HAFTA} hafta USD getirisi yönle aynı.", ""]
    r += ["## Sonuç tablosu", "", kz.ozet_tablosu(s["ozetler"]), "",
          "\"Açık farkla\": enflasyonun üstünde yıllık en az 10 puan (6 ayda 5 puan).", "",
          "## Şans kontrolü: aynı alım-satım günlerinde rastgele hisse", ""]
    for v in VARYANTLAR:
        r.append(f"**{v}**")
        for ad_, k in (("R1", "r1"), ("R2 (aynı sektörden)", "r2")):
            x = s[k].get(v) or {}
            r.append(kz._kiyas_md(f"{ad_}, birleşik portföy", x.get("birlesik")))
            r.append(kz._kiyas_md(f"{ad_}, yalnız alfa ayağı", x.get("alfa")))
        r.append("")
    oz = s["ozetler"]
    a1, a2, k1 = (oz.get(k, {}).get("Yıllık getiri") for k in ("A1", "A2", "K1"))
    if None not in (a1, a2, k1):
        r += [f"- Yoğunlaşmanın katkısı (A2 − K1): {y(a2 - k1)} yıllık",
              f"- Sürücünün katkısı (A1 − A2): {y(a1 - a2)} yıllık", ""]
    r += ["## Ön kayıtlı ölçüt (A1)", ""] + s.get("olcut_md", []) + [""]
    r += ["## Aşırı uyum kontrolü (Deflated Sharpe, 6 aylık TÜFE üstü getiri)", ""] + s["dsr"] + [""]
    r += [s.get("kilit", ""), ""]
    for v in VARYANTLAR:
        r += [f"## Alfa işlemleri ({v})", "", "| Hisse | Sektör | Alım kararı | Satış kararı | Neden | Getiri |",
              "|---|---|---|---|---|---|"]
        for i in s["alfa_islemler"].get(v, []):
            r.append(f"| {i.kod} | {i.sektor or '–'} | {i.giris:%m.%Y} | "
                     f"{i.cikis:%m.%Y} | {i.neden} | {y(i.getiri)} |" if i.cikis is not None else
                     f"| {i.kod} | {i.sektor or '–'} | {i.giris:%m.%Y} | – | {i.neden} | {y(i.getiri)} |")
        r.append("")
    b = s.get("bugun")
    if b is not None and len(b):
        r += ["## Son kontrol gününde alfa adayları (bilgi; ölçüt geçilmediyse karar kuralı değildir)", "",
              b.to_markdown(index=False), ""]
    r += ["## Sınırlar", "",
          "- Kuzey Borsa'nın kendi hedef fiyatı ve emtia beklentisi (ör. 'yıl sonu Brent 90$') kurala dökülemez; burada "
          "sürücünün yönü (son 26 hafta) kullanıldı, beklenti değil.",
          "- Sürücü yalnız 3 sektör için tanımlı (petrol, ulaştırma, çelik); diğer sektörlerde A1 = A2.",
          "- Kısa vadeli %5'lik vur-kaç portföyü ve onunla 'sıfır maliyetli' biriktirme proje kurallarına (stop yok, "
          "6-12 ay) uymadığı için test edilmedi.",
          "- Tek hisseye %35 ağırlık oynaklığı artırır; en büyük düşüş satırına bakın.",
          "- Bankalar ve sigortalar mali arşivde yok; işlem maliyeti dahil değil."]
    return "\n".join(r)


def olcut_md(oz: dict, r1: dict | None, dsr: dict | None) -> list[str]:
    a1, k1, bist = oz.get("A1", {}), oz.get("K1", {}), oz.get("BIST 100", {})
    t = "12 ay TÜFE'yi açık farkla yenme"
    sart = [
        ("R1 rastgele portföylerin %90'ından iyi", bool(r1 and r1.get("birlesik") and r1["birlesik"]["gecti"])),
        ("Deflated Sharpe %95", bool(dsr and dsr.get("dsr") is not None and dsr["dsr"] >= 0.95)),
        ("12 ayda TÜFE'yi açık farkla yenme oranı BIST 100'den yüksek",
         a1.get(t) is not None and bist.get(t) is not None and a1[t] > bist[t]),
        ("Yıllık getiri K1'den yüksek", a1.get("Yıllık getiri") is not None and k1.get("Yıllık getiri") is not None
         and a1["Yıllık getiri"] > k1["Yıllık getiri"]),
    ]
    out = [f"- {ad_}: {'✓' if ok else '✗'}" for ad_, ok in sart]
    out.append(f"- **Sonuç: {'GEÇTİ' if all(ok for _, ok in sart) else 'GEÇMEDİ'}**")
    return out


# ----------------------------------------------------------------- ana akış
def surucu_serileri(bas: str = "2017-01-01") -> dict[str, pd.Series]:
    import yfinance as yf

    out = {}
    for kod in sorted({k for k, _ in SURUCU.values()}):
        try:
            s = yf.Ticker(kod).history(start=bas, auto_adjust=False)["Close"]
            s.index = pd.DatetimeIndex(s.index).tz_localize(None)
            out[kod] = s.resample("W-FRI").last().dropna()
            print(f"[bilgi] sürücü {kod}: {len(out[kod])} hafta, {out[kod].index[0].date()}'den", file=sys.stderr)
        except Exception as e:
            print(f"[uyari] sürücü {kod}: {type(e).__name__}: {e}", file=sys.stderr)
    return out


def calistir(tarihler, gunluk, endeks, pay, mali, sektor, kiyas, nakit, bitis, seriler,
             adet: int = RASTGELE_ADET, kaydet: bool = True, kesitler: dict | None = None) -> dict:
    from src import dogruluk as dg

    if kesitler is None:
        kesitler = {}
        for t in tarihler:
            df = kz.kesit_isaretli(t, gunluk, endeks, pay, mali, sektor)
            if len(df):
                kesitler[t] = df
    kt = sorted(kesitler)
    bas = kt[0] if kt else kz.BASLANGIC
    seriler = {k: v[v.index <= bitis] for k, v in seriler.items()}
    k1 = kz.simule(kesitler, gunluk, "K1", bitis, nakit, sektor)
    alfalar = {v: alfa_simule(kesitler, gunluk, v, bitis, nakit, sektor, seriler) for v in VARYANTLAR}
    birlesik = {v: Sonuc(birlestir(alfalar[v].deger, k1.deger), alfalar[v].islemler + k1.islemler) for v in VARYANTLAR}
    ozetler = {v: kz.ozet(birlesik[v], kiyas) for v in VARYANTLAR}
    ozetler["K1"] = kz.ozet(k1, kiyas)
    for ad_, s in kiyas.items():
        if ad_ == "TÜFE" or s is None or not len(s):
            continue
        ss = s[(s.index >= bas) & (s.index <= bitis)]
        dd = ss.reindex(pd.DatetimeIndex(kt), method="ffill").dropna()
        ozetler[ad_] = kz.ozet(Sonuc(dd), {"TÜFE": kiyas["TÜFE"]})
    h_alfa, h_k1 = alfa_havuzu(kesitler), kz.havuzlar(kesitler)
    r1 = {v: rastgele_kiyas(alfalar[v], k1, kt, h_alfa, h_k1, gunluk, bitis, nakit, adet=adet) for v in VARYANTLAR}
    r2 = {v: rastgele_kiyas(alfalar[v], k1, kt, h_alfa, h_k1, gunluk, bitis, nakit, sektor, adet=adet) for v in VARYANTLAR}
    dsr_md, dsr_a1 = [], None
    for v in VARYANTLAR:
        x = dg.fazla_getiri(birlesik[v].deger, kiyas["TÜFE"], bas, bitis, ay=6)
        if kaydet:
            dg.deneme_kaydet(TEST_ADI, v, "6 ay", x)
        d = dg.deflated_sharpe(x, dg.deneme_sayisi(), dg.sharpe_varyansi("6 ay"))
        dsr_a1 = d if v == "A1" else dsr_a1
        dsr_md.append(dg.dsr_md(v, d))
    bugun_df = None
    if kt:
        t = kt[-1]
        d = kesitler[t]
        sira = pd.to_numeric(d.get("likit_sira", pd.Series(0, index=d.index)), errors="coerce")
        d = d[d["al"].astype(bool) & (sira < ALFA_LIKIT)].sort_values("potansiyel", ascending=False).head(10)
        bugun_df = pd.DataFrame({
            "Hisse": d.index, "Potansiyel": d["potansiyel"].map(kz._y),
            "Sektör": [sektor.get(k, "–") for k in d.index],
            "Sürücü": [{True: "lehte", False: "aleyhte"}.get(surucu_lehte(seriler, sektor.get(k), t), "yok")
                       for k in d.index]})
    return {"bas": bas, "bit": bitis, "ozetler": ozetler, "r1": r1, "r2": r2, "dsr": dsr_md,
            "olcut_md": olcut_md(ozetler, r1.get("A1"), dsr_a1),
            "alfa_islemler": {v: a.islemler for v, a in alfalar.items()}, "bugun": bugun_df,
            "surucu_md": _surucu_md(seriler, kt[-1]) if kt else []}


def main() -> int:
    from src import dogruluk as dg

    bitis, acik, tarihler, gunluk, endeks, pay, mali, sektor, kiyas, nakit, cikan = kz.test_verisi(TEST_ADI)
    seriler = surucu_serileri()
    s = calistir(tarihler, gunluk, endeks, pay, mali, sektor, kiyas, nakit, bitis, seriler)
    s.update(kilit=dg.kilit_md(TEST_ADI, acik))
    metin = rapor(s)
    yol = kz.KOK / "raporlar" / f"alfa_testi_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
