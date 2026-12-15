"""Tanı (tek seferlik, Actions, 15.12.2026): tek hissenin veri zinciri + KAP dipnotları. İlk kullanım LINK.

Mustafa: "hatalı verimiz olmasın". Kontroller: tek çeyrek ayrıştırma (yıl başından birikimli -> tek çeyrek),
son 12 ay kâr, bedelsiz düzeltmesi (ham/düzeltilmiş fiyat), puan ve etiketler (neden takip listesinde değil),
KAP finansal rapor dipnotlarında yatırım faaliyeti gelir/giderleri ve şirketin kendi beklenti açıklamaları.
KOD=LINK python -m src.hisse_veri_tani -> raporlar/hisse_veri_tani_ozet.txt (~30 satır) + _kap.txt (alıntılar)
"""
from __future__ import annotations

import io
import os
import re
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parents[1]
CIKTI = KOK / "raporlar" / "hisse_veri_tani_ozet.txt"
KAP_CIKTI = KOK / "raporlar" / "hisse_veri_tani_kap.txt"
ANAHTAR = ["yatırım faaliyetlerinden gider", "yatırım faaliyetlerinden gelir", "değer düşüklüğü", "abrakadabra",
           "yatırım amaçlı gayrimenkul", "finansal yatırımlar", "iştirak", "kâra geç", "kara geç", "başabaş",
           "geri dönüş", "beklenti", "değer artış", "değer azalış", "yatırım fonu", "hisse senedi", "ar-ge",
           "satış kar", "satış zarar", "gerçeğe uygun değer farkı"]
EK = re.compile(r'(?:https://www\.kap\.org\.tr)?/(?:tr|en)/api/(?:file/download|BildirimPdf|bildirim-ek|ek)/[A-Za-z0-9\-]+'
                r'|(?:https://www\.kap\.org\.tr)?/(?:tr|en)/api/file/download/[A-Za-z0-9\-]+')


def _hata(e: Exception) -> str:
    return f"{type(e).__name__}: {str(e)[:120]}"


def ceyrekler(kod: str, satir: list[str]) -> None:
    from src import metrikler, sirket_raporu as sr, temel_ozet as to
    t = sr.temel_tablolar(kod, kod in metrikler.BANKALAR)
    g = t.get("gelir")
    if g is None or g.empty:
        satir.append(f"Gelir tablosu yok: format {t.get('format')}, hatalar {str(t.get('hatalar'))[:300]}")
        return
    satir.append(f"Gelir tablosu sütunları: {[str(c) for c in g.columns[:8]]}")
    ham = {c: sr.kalem(g, *to.SATIS, sutun=i) for i, c in enumerate(g.columns[:8])}
    satir.append("Kaynak birikimli satış (mn): " + ", ".join(f"{c} {v / 1e6:.0f}" for c, v in ham.items() if v is not None))
    gs = to.gelir_serileri(g)
    for c in ("satis", "brut_kar", "net_kar"):
        s = gs[c].dropna().tail(8)
        satir.append(f"Uygulama tek çeyrek {c} (mn): " + ", ".join(f"{d} {v / 1e6:.0f}" for d, v in s.items()))
    for c in ("satis_yillik", "net_kar_yillik"):
        if c in gs:
            s = gs[c].dropna().tail(3)
            satir.append(f"Uygulama son 12 ay {c} (mn): " + ", ".join(f"{d} {v / 1e6:.0f}" for d, v in s.items()))


def fiyat(kod: str, satir: list[str]) -> None:
    import borsapy as bp
    from src import veri
    d = veri.fiyat_gecmisi(kod, "2y", onbellek=False)["Close"].dropna()
    h = veri._standartlastir(bp.Ticker(kod).history(period="2y", interval="1d"))["Close"].dropna()
    oran = (d / d.shift(1)).dropna()
    sicrama = [f"{t:%d.%m.%Y} x{v:.2f}" for t, v in oran.items() if v < 0.85 or v > 1.18]
    y1 = d[d.index >= d.index[-1] - pd.Timedelta(days=365)]
    satir.append(f"Fiyat (uygulama, düzeltilmiş): son {d.iloc[-1]:.2f}, 52h {y1.min():.2f}-{y1.max():.2f}, "
                 f"±%15 dışı günler {sicrama[:5] or 'yok'}; ham borsapy 2y {h.min():.2f}-{h.max():.2f}")
    p = d[(d.index >= "2026-03-10") & (d.index <= "2026-03-20")]
    satir.append("Bedelsiz çevresi (düzeltilmiş): " + ", ".join(f"{t:%d.%m} {v:.2f}" for t, v in p.items()))


def puan(kod: str, satir: list[str]) -> None:
    from src import evren as evm, tarama, etiketler
    ev = evm.evren_verisi(tanilama=False)
    df = tarama.puanla([kod], evren_df=ev)
    r = df.iloc[0].to_dict()
    kisa = {k: v for k, v in r.items() if not isinstance(v, (list, dict)) and pd.notna(v)} if True else r
    satir.append(f"Puan: {r.get('skor')} (takip eşiği 3,5); alanlar: " + str({k: kisa[k] for k in list(kisa)[:30]})[:900])
    for k, v in r.items():
        if isinstance(v, (list, dict)) and v:
            satir.append(f"  {k}: {str(v)[:300]}")
    try:
        et = etiketler.hisse_etiketleri(kod, None, deger_tuzagi=r.get("deger_tuzagi"))
        satir.append("Etiketler: " + "; ".join(f"{e['etiket']} ({e['aciklama'][:120]})" for e in et))
    except Exception as e:
        satir.append(f"Etiketler alınamadı: {_hata(e)}")


def _pdf_metin(no: str, url: str | None = None) -> str:
    import httpx
    from pypdf import PdfReader
    from src import kap_anlasma as ka
    r = httpx.get(url or f"https://www.kap.org.tr/tr/api/BildirimPdf/{no}", headers=ka.BASLIK, timeout=90,
                  follow_redirects=True)
    r.raise_for_status()
    icerik = r.content
    if icerik[:2] == b"PK":   # zip içinde PDF'ler
        import zipfile
        z = zipfile.ZipFile(io.BytesIO(icerik))
        return "\n".join(_pdf_yazi(z.read(a)) for a in z.namelist() if a.lower().endswith(".pdf"))
    bas = icerik.find(b"%PDF", 0, 4096)
    if bas < 0:
        raise RuntimeError(f"PDF değil ({r.headers.get('content-type')}, ilk baytlar {icerik[:16]!r})")
    return _pdf_yazi(icerik[bas:])


def _pdf_yazi(icerik: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(icerik)).pages)


def _alinti(metin: str, en_cok: int = 20) -> list[str]:
    duz = re.sub(r"\s+", " ", metin)
    kucuk = duz.replace("İ", "i").replace("I", "ı").lower()
    out, son = [], -1000
    for m in re.finditer("|".join(re.escape(a) for a in ANAHTAR), kucuk):
        if m.start() - son < 400:
            continue
        son = m.start()
        out.append("… " + duz[max(0, m.start() - 250): m.start() + 450] + " …")
        if len(out) >= en_cok:
            break
    return out


def kap(kod: str, satir: list[str], kap_satir: list[str]) -> None:
    from borsapy._providers.kap import get_kap_provider
    df = get_kap_provider().get_disclosures(kod, limit=300)
    satir.append(f"KAP bildirimi: {len(df)}")
    kucuk = df["Title"].astype(str).str.replace("İ", "i").str.lower()
    secim = df[kucuk.str.contains("finansal rapor|faaliyet raporu|sunum|özel durum|yatırım|iştirak|ortaklık|sermaye",
                                  regex=True)]
    kap_satir.append("Seçilen bildirimler: " + " | ".join(f"{r.Date} {r.Title} {r.URL}" for r in secim.head(25).itertuples()))
    alinan = 0
    from src import kap_anlasma as ka
    rapor = secim[secim["Title"].astype(str).str.contains("Finansal Rapor|Faaliyet Raporu", regex=True)].head(8)
    for r in rapor.itertuples():
        no = re.search(r"(\d{6,})", str(r.URL))
        if not no:
            continue
        try:
            import httpx
            sayfa = httpx.get(ka.KAP_URL.format(no=no.group(1)), headers=ka.BASLIK, timeout=60,
                              follow_redirects=True).text.replace("\\/", "/")
            ekler = sorted(set(m.group(0) for m in EK.finditer(sayfa)))
            ekler += sorted(set("https://www.kap.org.tr/tr/api/file/download/" + m.group(1)
                                for m in re.finditer(r'download\\?/([0-9a-fA-F]{20,})', sayfa)))
            kap_satir.append(f"\n## {r.Date} {r.Title} ({no.group(1)}): {len(ekler)} ek bağlantı {ekler[:6]}")
            for u in list(dict.fromkeys(ekler))[:4]:
                u = u if u.startswith("http") else "https://www.kap.org.tr" + u
                try:
                    m = _pdf_metin(no.group(1), u)
                    al = _alinti(m)
                    alinan += 1
                    kap_satir.append(f"### ek {u[-40:]}: {len(m)} karakter, {len(al)} alıntı")
                    kap_satir += al
                except Exception as e:
                    kap_satir.append(f"### ek {u[-40:]}: alınamadı {_hata(e)}")
        except Exception as e:
            kap_satir.append(f"\n## {r.Date} {r.Title} ({no.group(1)}): sayfa alınamadı {_hata(e)}")
    satir.append(f"KAP PDF okunan: {alinan} (alıntılar {KAP_CIKTI.name})")


def main() -> int:
    kod = os.environ.get("KOD", "LINK").upper()
    satir = [f"Hisse veri tanısı {kod} {pd.Timestamp.now():%Y-%m-%d %H:%M}"]
    kap_satir = [f"KAP alıntıları {kod}"]
    bolumler = (os.environ.get("BOLUMLER") or "ceyrek,fiyat,puan,kap").split(",")
    for ad, is_ in (("ceyrek", lambda: ceyrekler(kod, satir)), ("fiyat", lambda: fiyat(kod, satir)),
                    ("puan", lambda: puan(kod, satir)), ("kap", lambda: kap(kod, satir, kap_satir))):
        if ad not in bolumler:
            continue
        try:
            is_()
        except Exception as e:
            satir.append(f"{ad} bölümü hata: {_hata(e)}")
    satir.append("Yalnız tanı; puan, takip listesi, sepet değişmez. Yatırım tavsiyesi değildir.")
    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    CIKTI.write_text("\n".join(satir) + "\n", encoding="utf-8")
    KAP_CIKTI.write_text("\n".join(kap_satir)[:60000] + "\n", encoding="utf-8")
    print("\n".join(satir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
