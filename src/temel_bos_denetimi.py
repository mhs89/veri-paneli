"""Temel kartında boş kalan alanları sayar (bankalar, sigorta, finansman, GYO, holding ve bir sanayi örneği).

`python -m src.temel_bos_denetimi` -> raporlar/temel_bos_ozet_<tarih>.txt (~10 satır). Her hisse için
uygulamanın kullandığı yol çalışır: sirket_raporu.temel_tablolar + temel_ozet.ozet. Boş alanın nedenini
yazmak için ilk boş bankanın bilanço/gelir satır adlarından özkaynak ve kâr satırları da özete yazılır.
"""
from __future__ import annotations

import random
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
ALANLAR = ("fk", "pddd", "piyasa_degeri", "odenmis_sermaye", "defter_degeri_hisse", "fiili_dolasim", "hbk")
ANAHTAR = ("özkaynak", "ozkaynak", "özsermaye", "kar", "kâr", "zarar")


def grup_adi(sektor: str | None, kod: str, bankalar: set[str]) -> str:
    s = (sektor or "").lower()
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


def bos_alanlar(oz: dict) -> list[str]:
    return [a for a in ALANLAR if oz.get(a) is None]


def ornek_sec(ev, bankalar: set[str], sanayi_sayisi: int = 40, tohum: int = 1) -> dict[str, str]:
    gruplar = {kod: grup_adi(ev.loc[kod].get("sektor") if "sektor" in ev else None, kod, bankalar) for kod in ev.index}
    secim = {k: g for k, g in gruplar.items() if g != "sanayi"}
    sanayi = sorted(k for k, g in gruplar.items() if g == "sanayi")
    random.Random(tohum).shuffle(sanayi)
    secim.update({k: "sanayi" for k in sanayi[:sanayi_sayisi]})
    return secim


def satir_adlari(df, adet: int = 6) -> str:
    if df is None or getattr(df, "empty", True):
        return "tablo yok"
    adlar = [str(i) for i in df.index if any(a in str(i).lower() for a in ANAHTAR)]
    return "; ".join(adlar[:adet]) or f"eşleşen satır yok (ilk satırlar: {'; '.join(map(str, list(df.index)[:4]))})"


def main() -> int:
    from src import evren, metrikler, sirket_raporu as sr, temel_ozet

    ev = evren.evren_verisi(tanilama=False, hesap_oranlar=False)
    secim = ornek_sec(ev, set(metrikler.BANKALAR))

    def bir(kod):
        banka = secim[kod] == "banka"
        try:
            t = sr.temel_tablolar(kod, banka)
            oz = temel_ozet.ozet(t.get("info"), t.get("bilanco"), t.get("gelir"))
            return kod, t, bos_alanlar(oz)
        except Exception as e:
            return kod, None, [f"hata {type(e).__name__}"]

    with ThreadPoolExecutor(max_workers=6) as h:
        sonuc = list(h.map(bir, sorted(secim)))
    sayac: dict[str, Counter] = {}
    toplam = Counter(secim.values())
    tani = []
    for kod, t, bos in sonuc:
        g = secim[kod]
        c = sayac.setdefault(g, Counter())
        if bos:
            c["hisse"] += 1
        for a in bos:
            c[a] += 1
        if bos and t is not None and len(tani) < 3 and g in ("banka", "sigorta") and (
                "defter_degeri_hisse" in bos or "hbk" in bos):
            tani.append(f"{kod} ({t.get('format')}): bilanço [{satir_adlari(t.get('bilanco'))}]; "
                        f"gelir [{satir_adlari(t.get('gelir'))}]")
    tarih = date.today().isoformat()
    sat = [f"Temel kartı boş alan denetimi ({tarih}): {len(secim)} hisse ({', '.join(f'{g} {n}' for g, n in toplam.items())})."]
    for g in ("banka", "sigorta", "finansman", "gyo", "holding", "sanayi"):
        c = sayac.get(g, Counter())
        alan = ", ".join(f"{a} {c[a]}" for a in ALANLAR if c[a]) or "yok"
        hata = sum(v for k, v in c.items() if k.startswith("hata"))
        sat.append(f"{g}: boş alanı olan {c['hisse']}/{toplam.get(g, 0)}; alan bazında: {alan}"
                   + (f"; hata {hata}" if hata else ""))
    ornek = [f"{k}: {', '.join(b)}" for k, _, b in sonuc if b][:8]
    sat.append("Örnek: " + (" | ".join(ornek) or "yok"))
    sat += tani
    sat.append("Yatırım tavsiyesi değildir.")
    yol = KOK / "raporlar" / f"temel_bos_ozet_{tarih}.txt"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
