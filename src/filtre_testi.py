"""Teknik filtrelerin geçmiş testi (olay çalışması).

Her filtre sinyalinde: bir sonraki haftanın açılışından (+kayma) alınır, 26 ve 52 hafta sonraki kapanışa
bakılır. Sonuç aynı dönemin enflasyonu, BIST 100'ü ve gram altınıyla karşılaştırılır.
Yanlılık önlemleri: her tarihte yalnızca O TARİHTEKİ hacme göre en likit N hisse; sinyal sonraki açılışta
işleme döner; aynı hissede 13 hafta içinde tekrarlanan sinyal tek sayılır; komisyon ve kayma düşülür.
Kıyas tabanı: aynı likit evrenden rastgele (her hisse, 13 haftada bir) alım.

    python -m src.filtre_testi    -> raporlar/filtre_testi_<tarih>.md
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import teknik_filtreler as tf

KOK = Path(__file__).resolve().parent.parent
UFUKLAR = [(26, "6 ay"), (52, "12 ay")]


def likit_maske(k: pd.DataFrame, v: pd.DataFrame, ilk: int = 100) -> pd.DataFrame:
    tutar = (k * v).rolling(26, min_periods=13).mean()
    return tutar.rank(axis=1, ascending=False) <= ilk


def seyrelt(sinyal: pd.DataFrame, bekleme: int = 13) -> pd.DataFrame:
    """Aynı hissede bir sinyalden sonraki `bekleme` hafta içindeki sinyalleri yok sayar."""
    s = sinyal.fillna(False).to_numpy(dtype=bool)
    cikti = np.zeros_like(s)
    for j in range(s.shape[1]):
        son = -10**9
        for i in range(s.shape[0]):
            if s[i, j] and i - son >= bekleme:
                cikti[i, j] = True
                son = i
    return pd.DataFrame(cikti, index=sinyal.index, columns=sinyal.columns)


def olaylar(sinyal: pd.DataFrame, k: pd.DataFrame, acilis: pd.DataFrame, endeks: pd.Series,
            enflasyon: pd.Series | None, altin: pd.Series | None, ufuk: int,
            kayma: float = 0.003, komisyon: float = 0.002, son_tarih: pd.Timestamp | None = None) -> pd.DataFrame:
    """Her sinyal için ufuk sonundaki getiri ve kıyaslar."""
    idx = k.index
    enf = enflasyon.reindex(idx).ffill() if enflasyon is not None else None
    alt = altin.reindex(idx).ffill() if altin is not None else None
    satirlar = []
    ii, jj = np.nonzero(sinyal.reindex(index=idx, columns=k.columns).fillna(False).to_numpy(dtype=bool))
    for i, j in zip(ii, jj):
        g, c = i + 1, i + 1 + ufuk
        if c >= len(idx) or (son_tarih is not None and idx[c] > son_tarih):
            continue
        kod = k.columns[j]
        giris = acilis.iat[g, j] if pd.notna(acilis.iat[g, j]) else k.iat[g, j]
        cikis = k.iloc[:c + 1, j].dropna()
        if pd.isna(giris) or cikis.empty:
            continue
        giris *= 1 + kayma
        getiri = cikis.iloc[-1] * (1 - komisyon) / (giris * (1 + komisyon)) - 1
        satir = {"tarih": idx[i], "kod": kod, "getiri": getiri,
                 "endeks": endeks.iloc[c] / endeks.iloc[g] - 1 if pd.notna(endeks.iloc[g]) else np.nan}
        if enf is not None and pd.notna(enf.iloc[g]) and pd.notna(enf.iloc[c]):
            satir["enflasyon"] = enf.iloc[c] / enf.iloc[g] - 1
        if alt is not None and pd.notna(alt.iloc[g]) and pd.notna(alt.iloc[c]):
            satir["altin"] = alt.iloc[c] / alt.iloc[g] - 1
        satirlar.append(satir)
    return pd.DataFrame(satirlar)


def ozetle(o: pd.DataFrame, ezme: float = 0.10) -> dict:
    if o.empty:
        return {"Sinyal": 0}
    r = {"Sinyal": len(o), "Yıl": o["tarih"].dt.year.nunique(),
         "Ort. getiri": o["getiri"].mean(), "Medyan getiri": o["getiri"].median()}
    if "enflasyon" in o:
        reel = (1 + o["getiri"]) / (1 + o["enflasyon"]) - 1
        r.update({"Enflasyonu yenen": (reel > 0).mean(), f"Açık farkla (reel>%{ezme*100:.0f})": (reel > ezme).mean(),
                  "Medyan reel": reel.median()})
    r["BIST 100'ü yenen"] = (o["getiri"] > o["endeks"]).mean()
    r["Ort. BIST 100 farkı"] = (o["getiri"] - o["endeks"]).mean()
    if "altin" in o:
        r["Altını yenen"] = (o["getiri"] > o["altin"]).mean()
    return r


def kap_sinyali(tarihler: dict[str, list], index: pd.DatetimeIndex, columns) -> pd.DataFrame:
    """Hisse -> bildirim tarihleri listesinden haftalık sinyal tablosu (bildirimin düştüğü hafta)."""
    s = pd.DataFrame(False, index=index, columns=columns)
    for kod, liste in tarihler.items():
        if kod not in s.columns:
            continue
        for t in liste:
            i = index.searchsorted(pd.Timestamp(t))
            if i < len(index):
                s.iat[i, s.columns.get_loc(kod)] = True
    return s


def geri_alim_tarihleri(kodlar: list[str]) -> dict[str, list]:
    from concurrent.futures import ThreadPoolExecutor

    from src import kap_sinyalleri as ks

    def tek(kod):
        b = ks.bildirimler(kod, limit=300)
        return kod, [x["tarih"] for x in b if any(a in ks._kucuk(x["baslik"]) for a in ks.GERI_ALIM)]
    with ThreadPoolExecutor(max_workers=8) as h:
        return dict(h.map(tek, kodlar))


def calistir(fiyatlar: dict[str, pd.DataFrame], endeks: pd.Series, enflasyon: pd.Series | None,
             altin: pd.Series | None, ayar: dict | None = None, ek_sinyaller: dict | None = None) -> pd.DataFrame:
    ayar = ayar or {}
    bas = pd.Timestamp(ayar["islem_baslangic"]) if ayar.get("islem_baslangic") else None
    bit = pd.Timestamp(ayar["islem_bitis"]) if ayar.get("islem_bitis") else None
    k = pd.DataFrame({c: f["Close"] for c, f in fiyatlar.items()}).reindex(endeks.index)
    a = pd.DataFrame({c: f["Open"] for c, f in fiyatlar.items()}).reindex(endeks.index)
    v = pd.DataFrame({c: f.get("Volume", pd.Series(dtype=float)) for c, f in fiyatlar.items()}).reindex(endeks.index)
    veri = {"k": k, "v": v, "endeks": endeks}
    maske = likit_maske(k, v, ayar.get("likidite_ilk", 100))
    mom = tf.momentum_ilk(k, endeks, ayar.get("momentum_ilk", 20))
    spek = tf.spekulatif(k).fillna(False)
    adaylar = {"Taban: likit evrenden rastgele alım": pd.DataFrame(True, index=k.index, columns=k.columns),
               "Taban, spekülatifler hariç": ~spek,
               "Momentum kuralı (mevcut test)": mom,
               "Momentum, spekülatifler hariç": mom & ~spek,
               "Momentum, spekülatifler hariç (canlı tanım)": mom & ~tf.spekulatif_canli(k, endeks).fillna(False)}
    tepe = tf.tepe(k, v).fillna(False)
    adaylar.update({"Tepe sinyali: aşırı uzamış hisseyi almak": tepe,
                    "Taban, tepe hariç": ~tepe,
                    "Momentum, tepe hariç": mom & ~tepe,
                    "Momentum, spekülatifler ve tepe hariç": mom & ~spek & ~tepe})
    for ad, f in tf.FILTRELER.items():
        s = f(veri)
        adaylar[ad] = s
        adaylar[f"{ad} + momentum"] = s & mom
    for ad, s in (ek_sinyaller or {}).items():
        s = s.reindex(index=k.index, columns=k.columns).fillna(False).astype(bool)
        adaylar[ad] = s
        adaylar[f"{ad} + momentum"] = s & mom
    satirlar = []
    for ad, s in adaylar.items():
        s = seyrelt(s & maske & k.notna(), ayar.get("bekleme_hafta", 13))
        if bas is not None:
            s.loc[s.index < bas] = False
        for ufuk, uad in UFUKLAR:
            o = olaylar(s, k, a, endeks, enflasyon, altin, ufuk, ayar.get("kayma", 0.003), ayar.get("komisyon", 0.002), bit)
            satirlar.append({"Filtre": ad, "Ufuk": uad, **ozetle(o, ayar.get("ezme_esigi", 0.10))})
    return pd.DataFrame(satirlar)


def _bicim(t: pd.DataFrame) -> pd.DataFrame:
    t = t.copy()
    for c in t.columns:
        if c in ("Filtre", "Ufuk"):
            continue
        if c in ("Sinyal", "Yıl"):
            t[c] = t[c].map(lambda x: f"{x:.0f}" if pd.notna(x) else "–")
        elif "yenen" in c or "Açık" in c:
            t[c] = t[c].map(lambda x: f"%{x*100:.0f}" if pd.notna(x) else "–")
        else:
            t[c] = t[c].map(lambda x: f"%{x*100:+.0f}" if pd.notna(x) else "–")
    return t


def rapor(tablo: pd.DataFrame, bas, son, evren_sayisi: int, ayar: dict) -> str:
    parcalar = [f"# Teknik filtrelerin geçmiş testi – {date.today():%d.%m.%Y}", "",
                f"Referans dönemi (sinyal ve 6/12 aylık sonuç bu aralıkta): {bas:%d.%m.%Y} – {son:%d.%m.%Y}. Evren: {evren_sayisi} hisse; her tarihte o tarihteki hacme göre "
                f"en likit {ayar.get('likidite_ilk', 100)} hisse. Alım sinyalden sonraki haftanın açılışında, "
                f"%{ayar.get('kayma', 0.003)*100:.1f} kayma ve alım-satımda %{ayar.get('komisyon', 0.002)*100:.1f} komisyonla. "
                f"Aynı hissede 13 hafta içindeki tekrar sinyalleri tek sayıldı.", "",
                "**Nasıl okunur:** Bir filtre ancak **taban satırını** (aynı hisselerden rastgele alım) belirgin şekilde "
                "geçiyorsa işe yarıyor demektir. \"Enflasyonu yenen\" ve \"Açık farkla\" sizin başarı ölçütünüzdür. "
                "Sinyal sayısı az (50'nin altı) olan satırlar güvenilir değildir. Geri alım satırı yalnızca KAP'ta "
                "erişilebilen son bildirimleri kapsar (genelde son 1-3 yıl); dönemi daha kısadır.", "",
                "Not: Temel skorun (değerleme, kalite) geçmiş testi henüz yok; \"+ momentum\" satırları filtrenin mevcut "
                "momentum kuralına ek olarak kullanılmasını ölçer. Temettü dahil değildir. Bilgi amaçlıdır, yatırım tavsiyesi değildir.", ""]
    for _, uad in UFUKLAR:
        parcalar += [f"## {uad} sonra", "", _bicim(tablo[tablo["Ufuk"] == uad].drop(columns="Ufuk")).to_markdown(index=False), ""]
    return "\n".join(parcalar)


def main() -> int:
    from src.geri_test import veri_hazirla
    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    fiyatlar, endeks, karsilastirma, _, enflasyon = veri_hazirla(kural)
    ek = {}
    try:
        k = pd.DataFrame({c: f["Close"] for c, f in fiyatlar.items()}).reindex(endeks.index)
        v = pd.DataFrame({c: f["Volume"] for c, f in fiyatlar.items()}).reindex(endeks.index)
        likit_kodlar = sorted(c for c in k.columns if likit_maske(k, v, kural.get("likidite_ilk", 100))[c].any())
        ga = geri_alim_tarihleri(likit_kodlar)
        if any(ga.values()):
            ek["Pay geri alımı bildirimi (KAP)"] = kap_sinyali(ga, endeks.index, k.columns)
            print(f"[bilgi] geri alım: {sum(map(len, ga.values()))} bildirim, {sum(bool(x) for x in ga.values())} hisse",
                  file=sys.stderr)
    except Exception as e:
        print(f"[uyari] geri alım sinyali: {type(e).__name__}: {e}", file=sys.stderr)
    tablo = calistir(fiyatlar, endeks, enflasyon, karsilastirma.get("Gram altın"), kural, ek)
    bas = pd.Timestamp(kural.get("islem_baslangic") or endeks.index[0])
    bit = pd.Timestamp(kural.get("islem_bitis") or endeks.index[-1])
    metin = rapor(tablo, bas, bit, len(fiyatlar), kural)
    if kural.get("islem_bitis"):
        oos_ayar = {**kural, "islem_baslangic": (bit + pd.Timedelta(days=1)).strftime("%Y-%m-%d"), "islem_bitis": None}
        oos = calistir(fiyatlar, endeks, enflasyon, karsilastirma.get("Gram altın"), oos_ayar, ek)
        oos = oos[oos["Ufuk"] == "6 ay"].drop(columns="Ufuk")
        metin += ("\n## Örneklem dışı kontrol: referans döneminden sonraki sinyaller (6 ay)\n\n"
                  "Kurallar bu döneme bakılmadan seçildi. Sinyal sayısı az olduğu için yalnızca yön kontrolüdür.\n\n"
                  + _bicim(oos).to_markdown(index=False) + "\n")
    yol = KOK / "raporlar" / f"filtre_testi_{date.today().isoformat()}.md"
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
