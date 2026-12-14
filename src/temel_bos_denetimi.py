"""Temel kartında boş kalan alanları sayar (bankalar, sigorta, finansman, GYO, holding ve bir sanayi örneği).

`python -m src.temel_bos_denetimi` -> raporlar/temel_bos_ozet_<tarih>.txt (~10 satır). Her hisse için
uygulamanın kullandığı yol çalışır: sirket_raporu.temel_tablolar + temel_ozet.ozet. Boş alanın nedenini
yazmak için ilk boş bankanın bilanço/gelir satır adlarından özkaynak ve kâr satırları da özete yazılır.
"""
from __future__ import annotations

import os
import random
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
ALANLAR = ("fk", "pddd", "fd_favok", "piyasa_degeri", "odenmis_sermaye", "defter_degeri_hisse", "fiili_dolasim", "hbk")
ANAHTAR = ("özkaynak", "ozkaynak", "özsermaye", "net dönem", "dönem net", "dönem kar", "grubun kar")


def grup_adi(sektor: str | None, kod: str, bankalar: set[str]) -> str:
    s = sektor.lower() if isinstance(sektor, str) else ""
    if kod in bankalar or "banka" in s:
        return "banka"
    if "sigorta" in s or "emeklilik" in s:
        return "sigorta"
    if "gayrimenkul yatırım" in s or "gyo" in s:
        return "gyo"
    if "holding" in s:
        return "holding"
    if any(k in s for k in ("finansman", "kiralama", "faktoring", "aracı kurum")):
        return "finansman"
    return "sanayi"


FAVOK_YOK = {"banka", "sigorta", "finansman", "holding", "gyo"}   # kartta "Geçerli değil" (nedeniyle), boş sayılmaz


def bos_alanlar(oz: dict, grup: str = "sanayi") -> list[str]:
    return [a for a in ALANLAR if oz.get(a) is None and not (a == "fd_favok" and grup in FAVOK_YOK)]


def ornek_sec(ev, bankalar: set[str], sanayi_sayisi: int = 40, tohum: int = 1) -> dict[str, str]:
    gruplar = {kod: grup_adi(ev.loc[kod].get("sektor") if "sektor" in ev else None, kod, bankalar) for kod in ev.index}
    secim = {k: g for k, g in gruplar.items() if g != "sanayi"}
    sanayi = sorted(k for k, g in gruplar.items() if g == "sanayi")
    random.Random(tohum).shuffle(sanayi)
    secim.update({k: "sanayi" for k in sanayi[:sanayi_sayisi]})
    return secim


ATLA = ("yöntem", "karşılı", "gerçeğe", "değer farkı", "pay", "sermaye yedek", "dağıtılmamış", "geçmiş yıl")


def satir_adlari(df, adet: int = 6) -> str:
    if df is None or getattr(df, "empty", True):
        return "tablo yok"
    adlar = [str(i).strip() for i in df.index if any(a in str(i).lower() for a in ANAHTAR)
             and not any(a in str(i).lower() for a in ATLA)]
    return "; ".join(adlar[:adet]) or f"eşleşen satır yok (ilk satırlar: {'; '.join(map(str, list(df.index)[:4]))})"


def main() -> int:
    from src import evren, metrikler, sirket_raporu as sr, temel_ozet

    ev = evren.evren_verisi(tanilama=False)   # data/oranlar.csv varsa bizim hesap uygulanır (düzeltilmiş yol)
    secim = ornek_sec(ev, set(metrikler.BANKALAR))
    secim.setdefault("ALBRK", "banka")

    def bir(kod):
        banka = secim[kod] == "banka"
        try:
            t = sr.temel_tablolar(kod, banka)
            oz = temel_ozet.ozet(t.get("info"), t.get("bilanco"), t.get("gelir"))
            yeni = temel_ozet.kendi_hesabimizla(oz, ev.loc[kod] if kod in ev.index else None)
            not_ = ev.loc[kod].get("oran_notu") if kod in ev.index and "oran_notu" in ev else None
            not_ = not_ if isinstance(not_, str) else None
            return kod, t, (bos_alanlar(oz, secim[kod]), bos_alanlar(yeni, secim[kod]), not_)
        except Exception as e:
            h = [f"hata {type(e).__name__}"]
            return kod, None, (h, h, None)

    with ThreadPoolExecutor(max_workers=6) as h:
        sonuc = list(h.map(bir, sorted(secim)))
    toplam = Counter(secim.values())
    tani, sat = [], []
    tarih = date.today().isoformat()
    sat.append(f"Temel kartı boş alan denetimi ({tarih}): {len(secim)} hisse "
               f"({', '.join(f'{g} {n}' for g, n in toplam.items())}); şimdiki yol -> düzeltilmiş yol (kendi hesabımız).")
    for g in ("banka", "sigorta", "finansman", "gyo", "holding", "sanayi"):
        parca = []
        for yol in (0, 1):
            c = Counter()
            for kod, _, b in sonuc:
                if secim[kod] == g and b[yol]:
                    c["hisse"] += 1
                    c.update(b[yol])
            alan = ", ".join(f"{a} {c[a]}" for a in ALANLAR if c[a]) or "yok"
            parca.append(f"{c['hisse']}/{toplam.get(g, 0)} ({alan})")
        sat.append(f"{g}: boş alanı olan {parca[0]} -> {parca[1]}")
    kalan = [f"{k}: {', '.join(b[1])}" + (f" [{b[2]}]" if b[2] else "") for k, _, b in sonuc if b[1]][:10]
    sat.append("Düzeltilmiş yolda hâlâ boş: " + (" | ".join(kalan) or "yok"))
    for kod, t, b in sonuc:
        if kod == "ALBRK" or (t is not None and len(tani) < 2 and secim[kod] in ("banka", "sigorta")
                              and ("defter_degeri_hisse" in b[0] or "hbk" in b[0])):
            if t is not None and (b[0] or kod == "ALBRK"):
                tani.append(f"{kod} ({t.get('format')}) şimdiki boş: {', '.join(b[0]) or 'yok'}; bilanço "
                            f"[{satir_adlari(t.get('bilanco'))}]; gelir [{satir_adlari(t.get('gelir'))}]")
    sat += tani[:3]
    for kod, t, b in sonuc:   # net kâr satırlarının son dönemleri (ALBRK, QNBTR F/K boşluğu tanısı)
        if kod in ("ALBRK", "QNBTR") and t is not None and t.get("gelir") is not None:
            g = t["gelir"]
            for i, ad in enumerate(g.index):
                n = str(ad).lower()
                if any(a in n for a in ("grubun kar", "net dönem kar", "net dönem karı")) and "14.4" not in n:
                    deg = ", ".join(f"{c}:{v}" for c, v in list(g.iloc[i].items())[:5])
                    sat.append(f"{kod} satır '{str(ad).strip()[:40]}': {deg}")
    for kod in os.environ.get("TANI_KOD", "ALBRK,QNBTR").split(","):
        if kod in ev.index:
            r = ev.loc[kod]
            sat.append(f"{kod} evren: kaynak {r.get('oran_kaynak')}, fk {r.get('fk')}, fk_isy {r.get('fk_isy')}, "
                       f"çeyrek {r.get('son_ceyrek')}, net_soy {r.get('net_soy')}, not {r.get('oran_notu')}")
    sat.append("Yatırım tavsiyesi değildir.")
    yol = KOK / "raporlar" / f"temel_bos_ozet_{tarih}.txt"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
