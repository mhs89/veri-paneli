"""BIST 100 "Neden düştü / yükseldi?" yanındaki bağlam göstergeleri (yalnız bilgi; Mustafa 14.12.2026).

Yabancı payı: BIST 100 üyelerinin piyasa değeri ağırlıklı yabancı payı (İş Yatırım tarama ekranı, evren).
1 aylık değişim, İş Yatırım'ın "yabancı oranı 1 ay değişimi" sütunundan (göreli %, yüzde puan değil) geri hesaplanır.
CDS: ücretsiz ve güvenilir güncel kaynak yok; gösterilmez, nedeni yazılır.
Pay senedi yatırımcı sayısı (Mustafa 14.12.2026): MKK aylık "System Statistics" PDF'i, "Number of Investors with
Balance in Equities" satırı (son 12 ay). Hisse bazında sayı MKK/Matriks'te ücretli, eklenmedi.
TR tahvil faizi: küresel kartın TR 2 yıllık satırından (src.tahvil, doviz.com).
"""
from __future__ import annotations

import pandas as pd

CDS_NOTU = ("Türkiye 5 yıllık CDS: ücretsiz ve güvenilir güncel bir kaynak bulunamadı, bu yüzden gösterilmiyor. "
            "Risk algısı için Dolar/TL ve korku endeksi (VIX) satırlarına bakılabilir.")


def yabanci_payi(evren: pd.DataFrame | None) -> dict | None:
    """{'simdi', 'once', 'degisim_puan', 'n'} ya da veri yoksa None."""
    if evren is None or not {"yabanci_payi", "piyasa_degeri_mn_tl", "bist100"} <= set(evren.columns):
        return None
    d = evren[evren["bist100"].fillna(False).astype(bool)]
    yp = pd.to_numeric(d["yabanci_payi"], errors="coerce")
    pd_ = pd.to_numeric(d["piyasa_degeri_mn_tl"], errors="coerce")
    ok = yp.notna() & pd_.notna() & (pd_ > 0)
    if ok.sum() < 50:
        return None
    simdi = float((yp[ok] * pd_[ok]).sum() / pd_[ok].sum())
    sonuc = {"simdi": simdi, "once": None, "degisim_puan": None, "n": int(ok.sum())}
    if "yabanci_degisim_1a_puan" in d:
        c = pd.to_numeric(d["yabanci_degisim_1a_puan"], errors="coerce")
        ok2 = ok & c.notna() & (c > -100)
        if ok2.sum() >= 50:
            once_yp = yp[ok2] / (1 + c[ok2] / 100)
            # Ağırlık bugünkü piyasa değeri (1 ay önceki değer elde yok); yalnız yabancı payındaki değişimi gösterir
            once = float((once_yp * pd_[ok2]).sum() / pd_[ok2].sum())
            simdi2 = float((yp[ok2] * pd_[ok2]).sum() / pd_[ok2].sum())
            sonuc.update(once=once, degisim_puan=(simdi2 - once) * 100)
    return sonuc


def yabanci_payi_metni(y: dict | None) -> str | None:
    if not y:
        return None
    metin = f"BIST 100'de yabancı payı (piyasa değeri ağırlıklı, {y['n']} hisse): %{_v(y['simdi'] * 100)}"
    if y.get("degisim_puan") is not None:
        p = y["degisim_puan"]
        yon = "arttı" if p > 0.05 else "azaldı" if p < -0.05 else "değişmedi"
        metin += f"; son 1 ayda {_v(abs(p))} puan {yon}" if yon != "değişmedi" else "; son 1 ayda değişmedi"
    return metin + " (İş Yatırım)."


def _v(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


# ---------------------------------------------------------------- TR tahvil faizi satırı

def tahvil_satiri(kart: list[dict] | None) -> str | None:
    bul = {k.get("ad"): k for k in kart or []}
    iki, on = bul.get("TR 2 yıllık tahvil"), bul.get("TR 10 yıllık tahvil")
    if not iki:
        return None
    metin = f"TR 2 yıllık gösterge tahvil faizi %{iki['deger']:.2f}".replace(".", ",")
    if iki.get("degisim_bp") is not None:
        metin += f" (günlük {iki['degisim_bp']:+.0f} bp)"
    if on:
        metin += f", 10 yıllık %{on['deger']:.2f}".replace(".", ",")
    return metin + " (doviz.com). Faiz düşüşü genelde hisse için destekleyicidir; işaret değildir."


# ---------------------------------------------------------------- MKK pay senedi yatırımcı sayısı

MKK_LISTE = "https://www.mkk.com.tr/en/data-services/system-statistics"
AYLAR_EN = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER", "OCTOBER",
            "NOVEMBER", "DECEMBER"]
AYLAR_TR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def yatirimci_ayristir(metin: str) -> list[tuple[str, int]]:
    """PDF metninden [('2026-11', 6505013), ...] (eskiden yeniye). Okunamazsa boş liste.

    PDF'te önce satır adları (1, 2, 3, 3.1 ...), sonra her satırın 12 aylık değerleri ayrı bir satır olarak gelir;
    "Balance in Equities" adının sırası değer satırının sırasıdır. Ad ve değer yan yanaysa doğrudan okunur."""
    import re
    aylar = [f"{y}-{AYLAR_EN.index(a) + 1:02d}" for y, a in
             re.findall(r"(20\d\d)\s*-\s*(" + "|".join(AYLAR_EN) + r")\b", metin)]
    if not aylar:
        return []
    sayi = r"\d{1,3}(?:\.\d{3})+"
    sayilar: list[int] = []
    etiketler = list(re.finditer(r"(?m)^[ \t]*\d{1,2}(?:\.\d+)?[ \t]*-\s", metin))   # "2026 - MAY" başlığı değil
    sira = next((i for i, m in enumerate(etiketler)
                 if re.search(r"Balance\s+in\s+Equities",
                              metin[m.end():etiketler[i + 1].start() if i + 1 < len(etiketler) else m.end() + 200])),
                None)
    satirlar = [ln.split() for ln in metin.splitlines()
                if ln.split() and len(ln.split()) == len(aylar) and all(re.fullmatch(sayi, t) for t in ln.split())]
    if sira is not None and sira < len(satirlar):
        sayilar = [int(t.replace(".", "")) for t in satirlar[sira]]
    m = re.search(r"Balance\s+in\s+Equities", metin)
    if not (sayilar and 1_000_000 <= sayilar[-1] <= 60_000_000) and m:
        sayilar = [int(x.replace(".", "")) for x in re.findall(sayi, metin[m.end():m.end() + 600])][:len(aylar)]
    if len(sayilar) < 2 or not 1_000_000 <= sayilar[-1] <= 60_000_000:
        return []
    return list(zip(aylar[:len(sayilar)], sayilar))


def yatirimci_oku(zaman_asimi: int = 15) -> list[tuple[str, int]]:
    """MKK İngilizce istatistik sayfasındaki en yeni System Statistics PDF'ini okur."""
    import io
    import re
    import urllib.request

    from pypdf import PdfReader

    def al(url: str) -> bytes:
        istek = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (veri-paneli)"})
        with urllib.request.urlopen(istek, timeout=zaman_asimi) as y:
            return y.read()

    html = al(MKK_LISTE).decode("utf-8", "ignore")
    linkler = [l for l in re.findall(r'href="([^"]+?\.pdf)"', html) if "SYSTEM_STATISTICS" in l.upper()]
    if not linkler:
        return []
    son = max(linkler, key=lambda l: (re.search(r"/(20\d\d-\d\d)/", l) or re.search("", "")).group(0))
    pdf = al(son if son.startswith("http") else "https://www.mkk.com.tr" + son)
    return yatirimci_ayristir(" ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages))


def _bin(x: int) -> str:
    return f"{x / 1000:+,.0f} bin".replace(",", ".")


def yatirimci_satiri(seri: list[tuple[str, int]] | None) -> str | None:
    if not seri:
        return None
    ay, son = seri[-1]
    y, a = ay.split("-")
    metin = f"Pay senedi yatırımcı sayısı (bakiyeli, MKK): {son / 1e6:.2f} milyon ({AYLAR_TR[int(a) - 1]} {y})".replace(".", ",", 1)
    if len(seri) >= 2:
        metin += f"; bir ayda {_bin(son - seri[-2][1])}"
    if len(seri) >= 6:
        y0, a0 = seri[0][0].split("-")
        metin += f", {AYLAR_TR[int(a0) - 1]} {y0}'ten beri {_bin(son - seri[0][1])}"
    return metin + ". Hisse bazında sayı ücretsiz yayımlanmıyor."
