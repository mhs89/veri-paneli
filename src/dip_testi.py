""""Bilanço dipteyken ucuz hisse al" kuralı geçmiş testi (10 Ara 2026, kullanıcı isteği).

Kaynak: Kuzey Borsa'nın bilinen alımlarında göstergeler (src/kuzey_alimlari.py, raporlar/kuzey_alimlari_*.md):
ASTOR (Kasım 2025, ~100 TL) ve TUPRS (2026 başı, ~200 TL) alındığında hisse adil değerinin %30-60 altındaydı, ama
faaliyet kârı reel olarak %30-45 düşüyordu; önceki K1 kuralı (büyüme >= 0 şartı) bu yüzden ikisini de almadı.
Kuzey'i birebir kopyalamak yerine bu ortak iz kural olarak sınanır. Sabitler sonuçlara bakılmadan önce yazıldı
(config/on_kayit.yaml, dip_testi, 10.12.2026).

ALIM: en likit 100; potansiyel >= %30; reel faaliyet kârı büyümesi < 0; net kâr > 0; NB/FAVÖK < 3. En çok 10 hisse.
D1 ana: adil değere ulaşınca (potansiyel <= 0, alt elemesiz) ya da net kâr <= 0 olunca sat.  D2: 12 ay tut.
Simülasyon, rastgele kıyas (R1, R2) ve ölçüler src/kuzey_testi.py ile aynıdır.

    python -m src.dip_testi   -> raporlar/dip_testi_<tarih>.md
"""
from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd

from src import kuzey_testi as kz

TEST_ADI = "dip_testi"
ALIM_POTANSIYEL = 0.30
BORC_SINIRI = 3.0

VARYANTLAR = {
    "D1": "Ana kural: adil değerin >=%30 altı + faaliyet kârı reel düşüyor + kârlı + NB/FAVÖK<3 al; adil değere ulaşınca sat",
    "D2": "Aynı alım, 12 ay tut",
    "D4": "Dönüş: adil değerin >=%30 altı + reel faaliyet kârı büyümesi bu çeyrek >=0, bir önceki çeyrek <0 (yeni dönmüş); adil değerde sat",
    "D3": "Temel + teknik teyit: D1 alımı, ayrıca SAR fiyatın altında + 9g ort > 21g ort + endekse göre güç 50g ortalamasının üstünde",
}
# kuzey_testi.simule varyant anlamları: "K2" = pahali olunca hemen sat (+ bozulma), "K3" = 12 ay tut
SIMULE = {"D1": "K2", "D2": "K3", "D3": "K2", "D4": "K2"}


def dip_isaretle(df: pd.DataFrame) -> pd.DataFrame:
    """kuzey_testi.kesit_isaretli çıktısına dip kuralının işaretleri: al, bozulma (net kâr <= 0), pahali (adil değerde)."""
    df = df.copy()
    n = lambda s: pd.to_numeric(df[s], errors="coerce") if s in df else pd.Series(np.nan, index=df.index)
    likit = df["likit"].astype(bool) if "likit" in df else pd.Series(True, index=df.index)
    df["al"] = likit & ((n("potansiyel") >= ALIM_POTANSIYEL) & (n("reel_faaliyet") < 0) & (n("net_ttm") > 0)
                        & (n("net_borc_favok") < BORC_SINIRI)).fillna(False)
    df["bozulma"] = (n("net_ttm") <= 0).fillna(False)
    df["pahali"] = (n("pahalilik") <= 0).fillna(False)
    return df


def donus_isaretle(df: pd.DataFrame) -> pd.DataFrame:
    """D4: ucuz + reel faaliyet kârı büyümesi negatiften pozitife yeni dönmüş."""
    df = dip_isaretle(df)
    n = lambda s: pd.to_numeric(df[s], errors="coerce") if s in df else pd.Series(np.nan, index=df.index)
    likit = df["likit"].astype(bool) if "likit" in df else pd.Series(True, index=df.index)
    df["al"] = likit & ((n("potansiyel") >= ALIM_POTANSIYEL) & (n("reel_faaliyet") >= 0)
                        & (n("reel_faaliyet_onceki") < 0) & (n("net_ttm") > 0)
                        & (n("net_borc_favok") < BORC_SINIRI)).fillna(False)
    return df


def teknik_teyit(df: pd.DataFrame, gunluk: dict, endeks: pd.Series | None, t: pd.Timestamp) -> pd.DataFrame:
    """D3: alım adaylarından günlük grafikte teyidi olmayanların al işaretini kaldırır (o gün bilinen veriyle)."""
    from src import kuzey_alimlari as ka

    df = df.copy()
    for kod in df.index[df["al"].astype(bool)]:
        g = gunluk.get(kod)
        x = ka.grafik_gostergeleri(g, endeks, t) if g is not None else {}
        df.at[kod, "al"] = bool(x.get("sar_alti") and x.get("ort9_ustu_21") and x.get("endekse_gore_ort_ustu"))
    return df


def calistir(tarihler, gunluk, endeks, pay, mali, sektor, kiyas, nakit, bitis, adet: int = kz.RASTGELE_ADET,
             kaydet: bool = True, kesitler: dict | None = None) -> dict:
    from src import dogruluk as dg

    if kesitler is None:
        kesitler = {}
        for t in tarihler:
            df = kz.kesit_isaretli(t, gunluk, endeks, pay, mali, sektor)
            if len(df):
                kesitler[t] = df
    kes4 = {t: donus_isaretle(df) for t, df in kesitler.items()}
    kesitler = {t: dip_isaretle(df) for t, df in kesitler.items()}
    for t, df in kesitler.items():
        print(f"[bilgi] {t.date()}: dip alım adayı {int(df['al'].sum())}", file=sys.stderr)
    kt = sorted(kesitler)
    bas = kt[0] if kt else kz.BASLANGIC
    havuz = kz.havuzlar(kesitler)   # D3'ün rastgele kıyası da aynı evrenden (teyit şansa açık)
    kes3 = {t: teknik_teyit(df, gunluk, endeks, t) for t, df in kesitler.items()}
    secim = {"D3": kes3, "D4": kes4}
    sonuclar = {v: kz.simule(secim.get(v, kesitler), gunluk, SIMULE[v], bitis, nakit, sektor) for v in VARYANTLAR}
    for v, s in sonuclar.items():   # neden metinleri bu kurala göre
        for i in s.islemler:
            i.neden = {"adil değerin 2 katı": "adil değere ulaştı", "bilanço bozuldu": "net kâr <= 0"}.get(i.neden, i.neden)
    ozetler = {v: kz.ozet(sonuclar[v], kiyas) for v in VARYANTLAR}
    for ad_, s in kiyas.items():
        if ad_ == "TÜFE" or s is None or not len(s):
            continue
        ss = s[(s.index >= bas) & (s.index <= bitis)]
        dd = ss.reindex(pd.DatetimeIndex(kt), method="ffill").dropna()
        ozetler[ad_] = kz.ozet(kz.Sonuc(dd), {"TÜFE": kiyas["TÜFE"]})
    r1 = {v: kz.rastgele_kiyas(sonuclar[v], kt, havuz, gunluk, bitis, nakit, adet=adet) for v in VARYANTLAR}
    r2 = {v: kz.rastgele_kiyas(sonuclar[v], kt, havuz, gunluk, bitis, nakit, sektor, adet=adet) for v in VARYANTLAR}
    dsr, dsr_d1, dsr_d3, dsr_d4 = [], None, None, None
    for v in VARYANTLAR:
        x = dg.fazla_getiri(sonuclar[v].deger, kiyas["TÜFE"], bas, bitis, ay=6)
        if kaydet:
            dg.deneme_kaydet(TEST_ADI, v, "6 ay", x)
        d = dg.deflated_sharpe(x, dg.deneme_sayisi(), dg.sharpe_varyansi("6 ay"))
        dsr_d1 = d if v == "D1" else dsr_d1
        dsr_d3 = d if v == "D3" else dsr_d3
        dsr_d4 = d if v == "D4" else dsr_d4
        dsr.append(dg.dsr_md(v, d))
    bugun_df = None
    if kt:
        d = kesitler[kt[-1]]
        d = d[d["al"]].sort_values("potansiyel", ascending=False).head(15)
        bugun_df = pd.DataFrame({"Hisse": d.index, "Potansiyel": d["potansiyel"].map(kz._y),
                                 "Reel faaliyet kârı büyümesi": d["reel_faaliyet"].map(kz._y),
                                 "Sektör": [sektor.get(k, "–") for k in d.index]})
    return {"bas": bas, "bit": bitis, "ozetler": ozetler, "r1": r1, "r2": r2, "dsr": dsr,
            "olcut": olcut_md(ozetler, r1.get("D1"), dsr_d1),
            "olcut3": olcut_md(ozetler, r1.get("D3"), dsr_d3, "D3"),
            "olcut4": olcut_md(ozetler, r1.get("D4"), dsr_d4, "D4"),
            "islemler4": sonuclar["D4"].islemler,
            "sektor": kz.sektor_dagilimi(sonuclar["D1"]), "islemler": sonuclar["D1"].islemler, "bugun": bugun_df}


def olcut_md(oz: dict, r1: dict | None, dsr: dict | None, varyant: str = "D1") -> list[str]:
    d1, bist = oz.get(varyant, {}), oz.get("BIST 100", {})
    t = "12 ay TÜFE'yi açık farkla yenme"
    sart = [("R1 rastgele portföylerin %90'ından iyi", bool(r1 and r1["gecti"])),
            ("Deflated Sharpe %95", bool(dsr and dsr.get("dsr") is not None and dsr["dsr"] >= 0.95)),
            ("12 ayda TÜFE'yi açık farkla yenme oranı BIST 100'den yüksek",
             d1.get(t) is not None and bist.get(t) is not None and d1[t] > bist[t])]
    out = [f"- {a}: {'✓' if ok else '✗'}" for a, ok in sart]
    out.append(f"- **Sonuç: {'GEÇTİ' if all(ok for _, ok in sart) else 'GEÇMEDİ'}**")
    return out


def rapor(s: dict) -> str:
    y = kz._y
    r = [f"# \"Bilanço dipteyken ucuz hisse al\" kuralı geçmiş testi ({date.today():%d.%m.%Y})", "",
         "Bilgi amaçlıdır, yatırım tavsiyesi değildir. Kural Kuzey Borsa'nın ASTOR ve TUPRS alımlarındaki ortak izden "
         "çıkarıldı ve sonuçlara bakılmadan önce yazıldı (config/on_kayit.yaml, dip_testi).", "",
         f"Dönem: {s['bas']:%d.%m.%Y} - {s['bit']:%d.%m.%Y}. Evren: her ay o günün en likit 100 hissesi.", "", "## Kurallar", ""]
    r += [f"- **{k}:** {v}" for k, v in VARYANTLAR.items()]
    r += ["- Karşılaştırma için önceki K1 (aynı değer şartı ama büyüme >= 0): raporlar/kuzey_testi_2026-12-10.md "
          "(yıllık %51, rastgele ortanca %49, geçmedi).", "",
          "## Sonuç tablosu", "", kz.ozet_tablosu(s["ozetler"]), "",
          "\"Açık farkla\": enflasyonun üstünde yıllık en az 10 puan (6 ayda 5 puan).", "",
          "## Şans kontrolü: aynı alım-satım günlerinde rastgele hisse", ""]
    for v in VARYANTLAR:
        r.append(f"**{v}**")
        r.append(kz._kiyas_md("R1 (değerlenebilen likit evrenden rastgele)", s["r1"].get(v)))
        r.append(kz._kiyas_md("R2 (aldığı hissenin sektöründen rastgele)", s["r2"].get(v)))
        r.append("")
    o1, o3 = (s["ozetler"].get(v, {}).get("Yıllık getiri") for v in ("D1", "D3"))
    if o1 is not None and o3 is not None:
        r += [f"- Teknik teyidin katkısı (D3 − D1): {y(o3 - o1)} yıllık", ""]
    r += ["## Ön kayıtlı ölçüt (D3, temel + teknik teyit)", ""] + s["olcut3"] + [""]
    r += ["## Ön kayıtlı ölçüt (D4, bilanço dipten yeni dönmüş)", ""] + s["olcut4"] + [""]
    a1, a2 = s["r1"].get("D1"), s["r2"].get("D1")
    if a1 and a2:
        r += [f"- Sektör katkısı (R2 ortanca − R1 ortanca): {y(a2['rastgele_medyan'] - a1['rastgele_medyan'])} yıllık",
              f"- Hisse seçimi katkısı (strateji − R2 ortanca): {y(a1['strateji'] - a2['rastgele_medyan'])} yıllık", ""]
    r += ["## Ön kayıtlı ölçüt (D1)", ""] + s["olcut"] + [""]
    r += ["## Aşırı uyum kontrolü (Deflated Sharpe, 6 aylık TÜFE üstü getiri)", ""] + s["dsr"] + ["", s.get("kilit", ""), ""]
    sd = s.get("sektor")
    if sd is not None and len(sd):
        r += ["## Sektörler (D1)", "", "| Sektör | Alım | Pay | Ortalama işlem getirisi |", "|---|---|---|---|"]
        for sek, x in sd.head(15).iterrows():
            r.append(f"| {sek} | {x['Alım']:.0f} | {kz._o(x['Pay'])} | {y(x['Ortalama'])} |")
        r.append("")
    r += ["## İşlemler (D1)", "", "| Hisse | Sektör | Alım kararı | Satış kararı | Neden | Getiri |", "|---|---|---|---|---|---|"]
    for i in s["islemler"]:
        r.append(f"| {i.kod} | {i.sektor or '–'} | {i.giris:%m.%Y} | {i.cikis:%m.%Y} "
                 f"| {i.neden} | {y(i.getiri)} |" if i.cikis is not None else
                 f"| {i.kod} | {i.sektor or '–'} | {i.giris:%m.%Y} | – | {i.neden} | {y(i.getiri)} |")
    r += ["", "## İşlemler (D4)", "", "| Hisse | Sektör | Alım kararı | Satış kararı | Neden | Getiri |", "|---|---|---|---|---|---|"]
    for i in s.get("islemler4", []):
        r.append(f"| {i.kod} | {i.sektor or '–'} | {i.giris:%m.%Y} | "
                 + (f"{i.cikis:%m.%Y}" if i.cikis is not None else "–") + f" | {i.neden} | {y(i.getiri)} |")
    b = s.get("bugun")
    if b is not None and len(b):
        r += ["", "## Son kontrol gününde alım kuralını geçenler (bilgi; ölçüt geçilmediyse karar kuralı değildir)", "",
              b.to_markdown(index=False)]
    r += ["", "## Sınırlar", "",
          "- Kural yalnız 2 olaydan çıkarıldı; %30 eşiği bu olaylara göre seçildi (aşırı uydurma riski, Deflated Sharpe "
          "bu yüzden önemli).",
          "- Kuzey Borsa'nın açıklamadığı alımlar ve gerçek işlem tarihleri bilinmiyor.",
          "- Bankalar ve sigortalar mali arşivde yok; işlem maliyeti dahil değil."]
    return "\n".join(r)


def kiyas_eksikleri(kiyas: dict) -> list[str]:
    """İndirilemeyen (boş) kıyas serileri; katılım fonu hiç gelmediyse o da sayılır."""
    eksik = [k for k, v in kiyas.items() if v is None or pd.to_numeric(v, errors="coerce").dropna().empty]
    if "Katılım fonu" not in kiyas:
        eksik.append("Katılım fonu")
    return eksik


def main() -> int:
    from src import dogruluk as dg

    bitis, acik, tarihler, gunluk, endeks, pay, mali, sektor, kiyas, nakit, cikan = kz.test_verisi(TEST_ADI)
    eksik = kiyas_eksikleri(kiyas)
    if "TÜFE" in eksik:   # ön kayıtlı ölçüt TÜFE'ye dayanır: uzun hesaba girmeden dur
        print("[hata] TÜFE serisi indirilemedi; ön kayıtlı ölçüt hesaplanamaz. Daha sonra yeniden çalıştırın.",
              file=sys.stderr)
        return 2
    for ad_ in eksik:
        print(f"[uyari] {ad_} kıyas serisi indirilemedi; tabloda o sütun boş kalır.", file=sys.stderr)
    s = calistir(tarihler, gunluk, endeks, pay, mali, sektor, kiyas, nakit, bitis)
    s.update(kilit=dg.kilit_md(TEST_ADI, acik))
    metin = rapor(s)
    yol = kz.KOK / "raporlar" / f"dip_testi_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
