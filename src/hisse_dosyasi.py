"""Hisse dosyası: alma ve almama gerekçeleri yan yana, "şu olursa fikir değişir" sınırları, son KAP bildirimleri.

Kurallarla yazılır, yapay zeka kullanılmaz (22.12.2026). Yalnız bilgi: puana, listeye, sepete girmez; test edilmiş bir
al/sat sinyali değildir. Hisse sayfasındaki iki gerekçe satırı bu dosyanın ilk maddeleridir, yani ekranla dosya hep aynı
şeyi söyler. Kaynaklar: bilanço analisti (KAP bilançosu; kâr, ana iş, nakit, borç konularında önceliklidir) ve rapordaki
hazır maddeler (sr.Madde). KAP metni yorumlanmaz: yalnız türü, tarihi ve bağlantısı.
"""
from __future__ import annotations

from src import bilanco_analisti as ba

EN_COK = 3
KAP_ADET = 5
YOK_ALMA, YOK_ALMAMA = "belirgin güçlü yan yok", "belirgin zayıf yan yok"

# Rapordaki maddelerin kısa söylenişi: (madde başlığı, konu, iyiyse, zayıfsa). Sıra önem sırasıdır.
MADDELER = [
    ("Kâr ve satışlar", "kar", "yıllık net kârı artıyor", "yıllık net zarar var"),
    ("Son 4 çeyrek faaliyet kârı", "ana_is", "son 4 çeyreğin hepsinde faaliyet kârı var", "son 4 çeyrekte faaliyet zararı var"),
    ("Borç durumu", "borc", "borç yükü düşük", "borç yükü yüksek"),
    ("FAVÖK / finansman gideri", "finansman", "finansman giderini rahat karşılıyor", "finansman gideri kârını zorluyor"),
    ("Serbest nakit akışı", "serbest_nakit", "nakit üretiyor", "yatırım sonrası nakit üretemiyor"),
    ("Kâr kalitesi", "nakit", "kârı nakde dönüyor", "kârının bir kısmı nakde dönmüyor"),
    ("Kârlılık", "roe", "özkaynak kârlılığı yüksek", "özkaynak kârlılığı düşük"),
    ("Kısa vadeli ödeme gücü", "likidite", "kısa vadeli borcunu rahat öder", "kısa vadeli borcu dönen varlığından fazla"),
    ("Esas faaliyet ve finansman", "ana_is", "ana işinden kazanıyor", "ana işinden zarar ediyor"),
    ("Özkaynak", "ozkaynak", "özkaynağı güçlü", "özkaynağı zayıf"),
]
# Analist bir bilanço yazdıysa bu konularda eski rapor maddeleri kullanılmaz: dönemi daha eski ve kaynağı farklıdır
ANALIST_KONULARI = {"kar", "ana_is", "nakit", "borc"}

# Bilgi taşımayan otomatik borsa/aracı duyuruları listeye alınmaz (şirketin kendi açıklaması değil)
RUTIN = ("spk işlem yasağı", "kamuyu aydınlatma platformu duyurusu", "bistech", "devre kesici", "likidite sağlayıcı",
         "piyasa yapıcılığı", "varant", "viop", "bist pay endeksleri", "borsada işlem gören tipe dönüşüm", "faiz içeren", "faizsiz")


def _g(konu: str, kisa: str, uzun: str | None = None) -> dict:
    return {"konu": konu, "kisa": kisa, "uzun": (uzun or kisa)}


def madde_gerekceleri(maddeler: list, durum: str) -> list[dict]:
    """'iyi' ya da 'zayif' sr.Madde'ler, önem sırasıyla. Uzun metin maddenin kendisidir (rakam içerir)."""
    bul = {m.baslik: m for m in maddeler if m.durum == durum}
    out = []
    for ad, konu, iyi, zayif in MADDELER:
        m = bul.pop(ad, None)
        if m is None:
            continue
        kisa = iyi if durum == "iyi" else zayif
        if ad == "Kâr ve satışlar" and durum == "iyi" and "önceki yıl" not in m.metin:
            kisa = "yıllık net kârı var"
        if ad == "Borç durumu" and "Net nakit" in m.metin:
            kisa = "nakdi borcundan fazla"
        out.append(_g(konu, kisa, _ilk_cumle(m.metin)))
    for m in bul.values():   # çarpanlar: F/K, PD/DD, FD/FAVÖK
        if "Zararda" in m.metin:
            out.append(_g("kar", "son 12 ayda zarar etmiş", _ilk_cumle(m.metin)))
        elif "negatif" in m.metin:
            out.append(_g("ana_is", "FAVÖK'ü negatif", _ilk_cumle(m.metin)))
        else:
            kiyas = "kendi geçmişine" if "kendi geçmişine" in m.metin else "sektörüne"
            out.append(_g("deger", f"{m.baslik} {kiyas} göre {'düşük' if durum == 'iyi' else 'yüksek'}", _ilk_cumle(m.metin)))
    return out


def _ilk_cumle(m: str) -> str:
    """'F/K 7,7, sektör ortalaması 10,0. Sektöre göre …' -> ilk cümle (ondalık virgüllü, nokta ayırıcı sayılmaz)."""
    i = m.find(". ")
    return (m[:i] if i > 0 else m).rstrip(".")


def _tl(v: float) -> str:
    return f"{v:,.{0 if abs(v) >= 100 else 1 if abs(v) >= 10 else 2}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def adaylar(bilanco_maddeleri: list, oran_maddeleri: list, analiz: dict | None = None, aralik: dict | None = None,
            fiyat: float | None = None, elendi: str | None = None, uyarilar: list[str] = (), tedbir: bool = False,
            dusen_bicak: bool = False) -> tuple[list[dict], list[dict]]:
    """(alma, almama) gerekçeleri, önem sırasıyla, konu başına bir tane. Yeni hesap ya da puan yok."""
    var = bool(analiz) and analiz.get("durum") == "tamam"
    maddeler = [*bilanco_maddeleri, *oran_maddeleri]
    # Analistin iki yandan birinde söz ettiği konu, eski maddeden ters yönde yeniden gelmesin
    konular = ANALIST_KONULARI | {g["konu"] for g in analiz["arti"] + analiz["eksi"]} if var else set()

    def eski(durum: str) -> list[dict]:
        return [g for g in madde_gerekceleri(maddeler, durum) if g["konu"] not in konular]
    alma = (list(analiz["arti"]) if var else []) + eski("iyi")
    almama = []
    if tedbir:
        almama.append(_g("tedbir", "borsa tedbiri (VBTS) var"))
    if elendi:
        elendi = elendi[:1].lower() + elendi[1:]
        almama.append(_g("on_eleme", elendi, f"Ön elemeden geçmedi: {elendi}"))
    if dusen_bicak:
        almama.append(_g("bicak", "düşen bıçak: fiyatı ve kârı birlikte geriliyor"))
    if var:   # nakit konusunu analist daha yeni bilançoyla anlatır
        uyarilar = [u for u in uyarilar if "nakde" not in u and "nakit" not in u]
    if uyarilar:
        u = uyarilar[0].rstrip(".")
        kisa = u.removeprefix("Kırmızı bayrak: ").split(" (")[0]   # ilk ekranda tek satır; ayrıntısı dosyada
        almama.append(_g("uyari", kisa[:1].lower() + kisa[1:], u))
    almama += (list(analiz["eksi"]) if var else []) + eski("zayif")
    alt, ust = (aralik or {}).get("alt"), (aralik or {}).get("ust")
    if fiyat and alt and fiyat < alt:
        alma.append(_g("fiyat", "fiyatı adil aralığın altında", f"Fiyat {_tl(fiyat)} TL, adil aralığın altı {_tl(alt)} TL"))
    if fiyat and ust and fiyat > ust:
        almama.append(_g("fiyat", "fiyatı adil aralığın üstünde", f"Fiyat {_tl(fiyat)} TL, adil aralığın üstü {_tl(ust)} TL"))
    return _tekil(alma), _tekil(almama)


def _tekil(l: list[dict]) -> list[dict]:
    gorulen, out = set(), []
    for g in l:
        if g["konu"] not in gorulen:
            gorulen.add(g["konu"])
            out.append(g)
    return out


def sec(l: list[dict], n: int = EN_COK) -> list[dict]:
    """İlk n gerekçe. İlki ekrandaki satırdır; fiyat gerekçesi varsa üçüncü sırada yer bulur (yalnız bilanço konuşmasın)."""
    if len(l) <= n:
        return l
    fiyat = next((g for g in l[n:] if g["konu"] in ("fiyat", "deger")), None)
    if fiyat and not any(g["konu"] in ("fiyat", "deger") for g in l[:n]):
        return l[: n - 1] + [fiyat]
    return l[:n]


# ---------------------------------------------------------------- fikir değiştiren sınırlar

def _pct(v: float) -> str:
    return f"%{v * 100:.0f}"


def _pct1(v: float) -> str:
    return ("−" if v < 0 else "") + f"%{abs(v) * 100:.1f}".replace(".", ",")


def sinirlar(analiz: dict | None, aralik: dict | None = None, fiyat: float | None = None) -> list[dict]:
    """[{yon: 'zayiflatir'|'guclendirir', metin}]: ölçülebilir eşikler, bugünkü değeriyle. En çok 3.

    zayiflatir: gerçekleşirse alma gerekçesi zayıflar; guclendirir: gerçekleşirse almama gerekçesi zayıflar."""
    out = []

    def ekle(yon: str, metin: str) -> None:
        out.append({"yon": yon, "metin": metin})
    o = analiz["olculer"] if analiz and analiz.get("durum") == "tamam" else {}
    bf, nb = o.get("borc_favok"), o.get("net_borc")
    if bf is not None and nb and nb > 0:
        if bf < ba.BORC_YUKSEK:
            ekle("zayiflatir", f"net borç/FAVÖK {ba.kat(ba.BORC_YUKSEK)} katı geçerse (şimdi {ba.kat(bf)})")
        else:
            ekle("guclendirir", f"net borç/FAVÖK {ba.kat(ba.BORC_YUKSEK)} katın altına inerse (şimdi {ba.kat(bf)})")
    elif nb is not None and nb <= 0:
        ekle("zayiflatir", f"net nakit biterse, yani borç nakdi geçerse (şimdi nakit {ba.tl(-nb)} fazla)")
    m, m0 = o.get("marj"), o.get("marj0")
    if m is not None and m0 is not None:
        if m > m0 and m > 0:
            ekle("zayiflatir", f"ana iş kâr marjı geçen yılki {_pct1(m0)} düzeyinin altına düşerse (şimdi {_pct1(m)})" if m0 > 0
                 else f"ana iş kâr marjı eksiye dönerse (şimdi {_pct1(m)})")
        elif m <= 0:
            ekle("guclendirir", f"ana iş kâr marjı sıfırın üstüne çıkarsa (şimdi {_pct1(m)})")
        else:
            ekle("guclendirir", f"ana iş kâr marjı geçen yılki {_pct1(m0)} düzeyine dönerse (şimdi {_pct1(m)})")
    r, e = o.get("roe"), o.get("enflasyon")
    if r is not None and e is not None:
        if r >= e:
            ekle("zayiflatir", f"özkaynak kârlılığı yıllık enflasyonun ({_pct(e)}) altına inerse (şimdi {_pct(r)})")
        else:
            ekle("guclendirir", f"özkaynak kârlılığı yıllık enflasyonu ({_pct(e)}) geçerse (şimdi {_pct(r)})")
    n = o.get("nakit_orani")
    if n is not None and len(out) < EN_COK:
        if n >= ba.NAKIT_IYI:
            ekle("zayiflatir", f"işletme nakdi net kârın {_pct(ba.NAKIT_IYI)} altına inerse (şimdi {_pct(n)})")
        else:
            ekle("guclendirir", f"işletme nakdi net kârın {_pct(ba.NAKIT_IYI)} üstüne çıkarsa (şimdi "
                                + (f"{_pct(n)})" if n >= 0 else "nakit çıkışı var)"))
    out = out[:EN_COK]
    alt, ust = (aralik or {}).get("alt"), (aralik or {}).get("ust")
    if fiyat and alt and ust:
        if fiyat < alt:
            f = ("zayiflatir", f"fiyat adil aralığın üstünü, {_tl(ust)} TL'yi geçerse (şimdi {_tl(fiyat)} TL)")
        elif fiyat > ust:
            f = ("guclendirir", f"fiyat adil aralığa, {_tl(ust)} TL'nin altına inerse (şimdi {_tl(fiyat)} TL)")
        else:
            f = ("zayiflatir", f"fiyat adil aralığın üstünü, {_tl(ust)} TL'yi geçerse (şimdi {_tl(fiyat)} TL)")
        out = out[: EN_COK - 1]
        ekle(*f)
    return out


# ---------------------------------------------------------------- KAP

def _kucuk(m: str) -> str:
    return (m or "").replace("İ", "i").replace("I", "ı").lower()


def kap_satirlari(bildirimler: list[dict], adet: int = KAP_ADET) -> list[dict]:
    """Son bildirimler [{tarih, tur, baslik, url}]; otomatik borsa duyuruları hariç. İçerik yorumlanmaz."""
    from src import kap_akisi

    out = []
    for b in sorted(bildirimler or [], key=lambda x: x["tarih"], reverse=True):
        if any(r.replace("ı", "i") in _kucuk(b["baslik"]).replace("ı", "i") for r in RUTIN):   # "BIST" ve "BİST" aynı
            continue
        url = str(b.get("url") or "")
        out.append({"tarih": b["tarih"], "tur": kap_akisi.kategori(b["baslik"]), "baslik": str(b["baslik"]).strip(),
                    "url": url if url.startswith("https://") else ""})
        if len(out) >= adet:
            break
    return out


def kap_oku(kod: str, kayit: dict | None = None, oku=None) -> dict:
    """{k: kap_bilanco.topla() çıktısı, kap: son bildirimler, ilk: son finansal raporun numarası, zaman}.

    kayit: önceki sonuç (sabah/akşam hazır veri paketinden ya da diskten). Yeni finansal rapor yoksa bilanço yeniden
    indirilmez; KAP'a hiç ulaşılamazsa kayit olduğu gibi döner (zamanı eski kalır, ekranda o yazar). İkisi de yoksa hata."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from src import kap_anlasma as ka, kap_bilanco as kb, kap_sinyalleri

    def liste_al() -> list[dict]:
        l = kap_sinyalleri.bildirimler(kod, limit=1000)   # yıl sonu raporu listenin eskilerinde kalabilir
        if not l:   # bildirimler() ağ hatasını boş liste olarak verir
            raise RuntimeError("KAP bildirim listesi boş")
        return l
    try:
        liste = ka._yeniden(liste_al, deneme=3, bekle=1.5)
        raporlar = kb.finansal_raporlar(liste)
        ilk = raporlar[0]["no"] if raporlar else None
        if ilk and kayit and kayit.get("ilk") == ilk and (kayit.get("k") or {}).get("son"):
            k = kayit["k"]
        else:
            k = kb.topla(liste, oku or kb.indir)
    except Exception:
        if kayit:
            return kayit
        raise
    return {"k": k, "kap": kap_satirlari(liste), "ilk": ilk, "zaman": datetime.now(ZoneInfo("Europe/Istanbul"))}
