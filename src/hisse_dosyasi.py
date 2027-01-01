"""Hisse dosyası: alma ve almama gerekçeleri yan yana, "şu olursa fikir değişir" sınırları.

Kurallarla yazılır, yapay zeka kullanılmaz (22.12.2026). Yalnız bilgi: puana, listeye, sepete girmez; test edilmiş bir
al/sat sinyali değildir. Kaynaklar: bilanço analisti (KAP bilançosu; kâr, ana iş, nakit, borç konularında önceliklidir)
ve rapordaki hazır maddeler (sr.Madde). Satırların yazımı: src/hisse_ekrani.py.
"""
from __future__ import annotations

from src import bilanco_analisti as ba

EN_COK = 3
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
        elif "Özkaynağı eksi" in m.metin:
            out.append(_g("ozkaynak", "özkaynağı eksi: borçları varlıklarından fazla", _ilk_cumle(m.metin)))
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


def adaylar(bilanco_maddeleri: list, oran_maddeleri: list, analiz: dict | None = None, elendi: str | None = None,
            uyarilar: list[str] = (), tedbir: str | None = None, dusen_bicak: bool = False,
            geri_alim: str | None = None, bedelli: str | None = None) -> tuple[list[dict], list[dict]]:
    """(alma, almama) gerekçeleri, önem sırasıyla, konu başına bir tane. Yeni hesap ya da puan yok.
    tedbir: VBTS tedbirinin başlığı ('' başlıksız tedbir, None tedbir yok). bedelli: şirketin süren bedelli kararı."""
    var = bool(analiz) and analiz.get("durum") == "tamam"
    maddeler = [*bilanco_maddeleri, *oran_maddeleri]
    # Analistin iki yandan birinde söz ettiği ya da ölçtüğü konu, eski maddeden ters yönde yeniden gelmesin
    konular = ANALIST_KONULARI | {g["konu"] for g in analiz["arti"] + analiz["eksi"]} | (
        {"roe"} & set(analiz["olculer"])) if var else set()

    def eski(durum: str) -> list[dict]:
        return [g for g in madde_gerekceleri(maddeler, durum) if g["konu"] not in konular]
    alma = (list(analiz["arti"]) if var else []) + eski("iyi")
    if geri_alim:
        alma.insert(2, _g("geri_alim", f"kendi payını geri alıyor ({geri_alim})"))
    almama = []
    if tedbir is not None:
        almama.append(_g("tedbir", "borsa tedbiri (VBTS) var" + (f": {tedbir}" if tedbir else "")))
    if elendi:
        elendi = elendi[:1].lower() + elendi[1:]
        almama.append(_g("on_eleme", elendi, f"Ön elemeden geçmedi: {elendi}"))
    if dusen_bicak:
        almama.append(_g("bicak", "düşen bıçak: fiyatı ve kârı birlikte geriliyor"))
    for i, u in enumerate(uyarilar):
        if var and ("nakde" in u or "nakit" in u):   # nakit konusunu analist daha yeni bilançoyla anlatır
            continue
        u = u.rstrip(".")
        kisa = u.removeprefix("Kırmızı bayrak: ").split(" (")[0]
        almama.append(_g(f"uyari{i}", kisa[:1].lower() + kisa[1:], u))
    almama += (list(analiz["eksi"]) if var else []) + eski("zayif")
    almama.sort(key=lambda g: not g["kisa"].startswith("özkaynağı eksi"))      # borcu varlığını aşan şirkette önce bu yazar
    if bedelli:
        almama.insert(0, _g("bedelli", bedelli))      # alandan yakında para istenecek: en başta
    return _tekil(alma), _tekil(almama)


def _tekil(l: list[dict]) -> list[dict]:
    gorulen, out = set(), []
    for g in l:
        if g["konu"] not in gorulen:
            gorulen.add(g["konu"])
            out.append(g)
    return out


def sec(l: list[dict], n: int = EN_COK) -> list[dict]:
    """İlk n gerekçe; ucuzluk/pahalılık varsa üçüncü sırada yer bulur (yalnız bilanço konuşmasın)."""
    if len(l) <= n:
        return l
    deger = next((g for g in l[n:] if g["konu"] == "deger"), None)
    if deger and not any(g["konu"] == "deger" for g in l[:n]):
        return l[: n - 1] + [deger]
    return l[:n]


# ---------------------------------------------------------------- fikir değiştiren sınırlar

def _pct(v: float) -> str:
    return f"%{v * 100:.0f}"


def _pct1(v: float) -> str:
    return ("−" if v < 0 else "") + f"%{abs(v) * 100:.1f}".replace(".", ",")


def sinirlar(analiz: dict | None, aralik: dict | None = None, fiyat: float | None = None, kar_yazildi: bool = False) -> list[dict]:
    """[{olcu, simdi, sinir, yon}]: ölçülebilir eşikler ve bugünkü değerleri, en çok 3.

    yon 'zayiflatir': gerçekleşirse alma nedeni zayıflar; 'guclendirir': gerçekleşirse almama nedeni zayıflar.
    kar_yazildi: ana iş kârının toparlanması üstteki tabloda yazıyor (src/toparlanma.py), marjın düzelmesi yinelenmez."""
    out = []

    def ekle(yon: str, olcu: str, simdi: str, sinir: str) -> None:
        out.append({"yon": yon, "olcu": olcu, "simdi": simdi, "sinir": sinir})
    o = analiz["olculer"] if analiz and analiz.get("durum") == "tamam" else {}
    bf, nb = o.get("borc_favok"), o.get("net_borc")
    if bf is not None and nb and nb > 0:
        yuksek = bf >= ba.BORC_YUKSEK
        ekle("guclendirir" if yuksek else "zayiflatir", "Net borç/FAVÖK", ba.kat(bf),
             f"{ba.kat(ba.BORC_YUKSEK)} {'altına inerse' if yuksek else 'üstüne çıkarsa'}")
    elif nb is not None and nb <= 0:
        ekle("zayiflatir", "Net nakit", ba.tl_kisa(-nb), "biterse")
    m, m0 = o.get("marj"), o.get("marj0")
    if m is not None and m0 is not None and not (kar_yazildi and (m <= 0 or m <= m0)):
        if m <= 0:
            ekle("guclendirir", "Ana iş kâr marjı", _pct1(m), "artıya geçerse")
        elif m > m0:
            ekle("zayiflatir", "Ana iş kâr marjı", _pct1(m), f"{_pct1(m0)} altına inerse" if m0 > 0 else "eksiye dönerse")
        else:
            ekle("guclendirir", "Ana iş kâr marjı", _pct1(m), f"{_pct1(m0)} üstüne çıkarsa")
    r, e = o.get("roe"), o.get("enflasyon")
    if r is not None and e is not None:
        ekle("zayiflatir" if r >= e else "guclendirir", "Özkaynak kârlılığı", ("" if r >= 0 else "−") + _pct(abs(r)),
             f"enflasyonun ({_pct(e)}) {'altına inerse' if r >= e else 'üstüne çıkarsa'}")
    n = o.get("nakit_orani")
    if n is not None:
        iyi = n >= ba.NAKIT_IYI
        ekle("zayiflatir" if iyi else "guclendirir", "Kasaya giren / net kâr", _pct(n) if n >= 0 else "eksi",
             f"{_pct(ba.NAKIT_IYI)} {'altına inerse' if iyi else 'üstüne çıkarsa'}")
    out = out[:EN_COK]
    alt, ust = (aralik or {}).get("alt"), (aralik or {}).get("ust")
    if fiyat and alt and ust:
        out = out[: EN_COK - 1]
        ekle("guclendirir" if fiyat > ust else "zayiflatir", "Fiyat (TL)", _tl(fiyat),
             f"{_tl(ust)} {'altına inerse' if fiyat > ust else 'üstüne çıkarsa'}")
    return out


# ---------------------------------------------------------------- KAP

def kap_oku(kod: str, kayit: dict | None = None, oku=None) -> dict:
    """{k: kap_bilanco.topla() çıktısı, ilk: son finansal raporun numarası, zaman}.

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
        if ilk and kayit and kayit.get("ilk") == ilk and kb.tam_mi(kayit.get("k")):
            k = kayit["k"]
        else:
            k = kb.topla(liste, oku or kb.indir)
    except Exception:
        if kayit:
            return kayit
        raise
    return {"k": k, "ilk": ilk, "zaman": datetime.now(ZoneInfo("Europe/Istanbul"))}
