"""Bilanço analisti: son KAP bilançosunda ne değişti, kâr gerçek mi, borç nereye gidiyor (22.12.2026).

Mustafa: "Yapay zeka kullanımı zorunlu olmadan 1 ve 2 yi yap". Cümleleri buradaki kurallar yazar; hiçbir yapay zeka
servisi, anahtar ya da ücret gerekmez. Yalnız bilgi: puana, takip listesine, sepete, dağılıma girmez ve test edilmiş bir
al/sat sinyali değildir. Rakamlar src/kap_bilanco.py'den (KAP Finansal Rapor sayfası).

İlkeler
- Eksik rakamda cümle kurulmaz, eksik olduğu söylenir. Süresi geçmiş bilançoda hiç yorum yapılmaz.
- Çeyrek ve geçen yılın aynı çeyreği aynı KAP raporundan okunur. Enflasyon muhasebesi (TMS 29) uygulayan şirkette ikisi
  de aynı satın alma gücündedir (değişim enflasyondan arındırılmıştır); uygulamayanda TL değişimi ve ayrıca TÜFE
  düşülmüş değişim yazılır.
- Yıl sonu raporunda çeyrek sütunu yoktur: 4. çeyrek = 12 ay − 9 ay (9 ay TÜFE ile yıl sonu TL'sine taşınır), "yaklaşık".
- FAVÖK, borç ve nakit ölçüleri banka, sigorta, finansman, aracı kurum ve yatırım ortaklığında kullanılmaz; holding ve
  GYO'da FAVÖK çarpanı kullanılmaz.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import yaml

from src import kap_bilanco as kb

KOK = Path(__file__).resolve().parent.parent
LISTE = KOK / "config" / "enflasyon_muhasebesi_yok.yaml"

YATAY = 0.03            # ±%3 içindeki değişim "neredeyse aynı"
TEK_PAY = 0.30          # vergi öncesi kârın bu payı ve fazlası ana iş dışındaysa söylenir
TEK_YUKSEK = 0.50       # yarısı ve fazlası: zayıf yan
NAKIT_IYI = 0.80        # işletme nakdi / net kâr (sr.KAR_KALITESI_ESIK ile aynı)
BORC_IYI, BORC_YUKSEK = 1.5, 3.0      # net borç / FAVÖK (kat)
BORC_YON = 0.20         # borç/FAVÖK'te anlamlı değişim (kat)
OZK_IYI, OZK_YUKSEK = 0.30, 1.0       # net borç / özkaynak (GYO, holding)
FINANS_KOLU = 0.20      # brüt kârın bu payı finans kolundansa FAVÖK ölçüleri kullanılmaz (oranlar.FINANS_KOLU_PAYI)
CEKIRDEK_IYI = 0.80     # banka: (net faiz + komisyon) / faaliyet geliri
# Sonraki raporun son günü (dönem bitiminden gün) + 10 gün pay: yıl sonu 70, diğerleri 45-50 gün
_SURE = {3: 60, 6: 55, 9: 80, 12: 55}   # anahtar: eldeki raporun ayı; değer: sonraki dönemin süresi

FINANS_SEKTOR = ("Aracı kurum", "Yatırım ortaklığı")
NOT = ("Kurallarla yazılmış bilgidir; puana ve listelere girmez, geçmişte denenmiş bir al ya da sat sinyali değildir. "
       "Yatırım tavsiyesi değildir.")
BEKLENTI_YOK = "beklenti verisi yok"


# ---------------------------------------------------------------- yazım

def tl(v: float) -> str:
    a = abs(v)
    if a >= 1e9:
        b = f"{v / 1e9:,.1f} milyar TL" if a < 1e11 else f"{v / 1e9:,.0f} milyar TL"
    else:
        b = f"{v / 1e6:,.0f} milyon TL" if a >= 1e7 else f"{v / 1e6:,.1f} milyon TL"
    return b.replace(",", "X").replace(".", ",").replace("X", ".").replace("-", "−")


def yuzde(v: float) -> str:
    return f"%{abs(v) * 100:.0f}"


def kat(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


def _bas(m: str) -> str:
    """İlk harfi büyütür (Türkçe i/ı)."""
    return ({"i": "İ", "ı": "I"}.get(m[0], m[0].upper()) + m[1:]) if m else m


def _birlestir(p: list[str]) -> str:
    return p[0] if len(p) == 1 else ", ".join(p[:-1]) + " ve " + p[-1]


def degisim(simdi: float | None, once: float | None) -> float | None:
    """Oran; önceki tutar sıfır ya da eksiyse anlamsız: None."""
    if simdi is None or once is None or once <= 0:
        return None
    return simdi / once - 1


def degisim_metni(d: float | None) -> str:
    if d is None:
        return "kıyaslanamadı"
    if abs(d) < YATAY:
        return "neredeyse aynı"
    if d >= 2:
        return f"{kat(d + 1)} katına çıktı"
    return f"{yuzde(d)} {'arttı' if d > 0 else 'düştü'}"


def kar_metni(ad: str, simdi: float, once: float | None, d: float | None) -> tuple[str, str]:
    """(cümle, yön). Yön: artti | dustu | ayni | kara_gecti | zarara_dondu | zarar_kuculdu | zarar_buyudu | bilinmiyor.
    ad: 'net kâr' ya da 'ana iş kârı'. d: iki dönem de kârdayken değişim."""
    zarar_ad = ad.replace("kârı", "zararı").replace("kâr", "zarar")
    bas = f"{_bas(ad if simdi > 0 else zarar_ad)} {tl(abs(simdi))}"
    if once is None:
        return bas, "bilinmiyor"
    if simdi > 0 and once > 0:
        yon = "ayni" if d is not None and abs(d) < YATAY else "artti" if (d or 0) > 0 else "dustu"
        return f"{bas}, {degisim_metni(d)}", yon
    once_ad = "kâr" if once > 0 else "zarar"
    m = f"{bas}; geçen yıl {tl(abs(once))} {once_ad} vardı" if once else f"{bas}; geçen yıl sıfırdı"
    if simdi > 0:
        return m, "kara_gecti"
    if once > 0:
        return m, "zarara_dondu"
    return m, "zarar_kuculdu" if simdi > once else "zarar_buyudu"


def tl_kisa(v: float) -> str:
    """Tablo hücresi: '396 mr', '61,5 mr', '380 mn'."""
    return tl(v).replace(" milyar TL", " mr").replace(" milyon TL", " mn")


def fark_metni(simdi: float | None, once: float | None, d: float | None) -> tuple[str, bool | None]:
    """Tablonun fark hücresi ve yönü (True iyi, False kötü, None yansız). d: iki dönem de artıdayken (reel) değişim."""
    if simdi is None or once is None:
        return "–", None
    if d is not None and simdi > 0:
        return (f"{kat(d + 1)} katı" if d >= 2 else f"{'+' if d > 0 else '−'}{yuzde(d)}" if abs(d) >= 0.005 else "%0",
                None if abs(d) < YATAY else d > 0)
    if simdi > 0:
        return "kâra geçti", True
    if once > 0:
        return "zarara döndü", False
    return ("zarar küçüldü", True) if simdi > once else ("zarar büyüdü", False)


# ---------------------------------------------------------------- dönem ve birim

def _d(s: str) -> date:
    return date.fromisoformat(s)


def ceyrek_no(o: dict) -> tuple[int, int] | None:
    """Takvim yılı kullanan şirkette (yıl, çeyrek); özel hesap döneminde None."""
    b, s = _d(o["baslangic"]), _d(o["bitis"])
    return (s.year, s.month // 3) if b.month == 1 and s.month % 3 == 0 else None


def ceyrek_adi(o: dict) -> str:
    q = ceyrek_no(o)
    return f"{q[0]} {q[1]}. çeyrek" if q else f"{_d(o['bitis']):%d.%m.%Y}'de biten çeyrek"


def kum_adi(o: dict) -> str:
    """'2026'nın ilk 9 ayında' / '2026'da' biçimi yerine ek istemeyen söyleyiş."""
    q, ay = ceyrek_no(o), o["ay"]
    if ay == 12:
        return f"{q[0]} yılında" if q else "son 12 aylık hesap döneminde"
    return f"yılın ilk {ay} ayında" if q else f"hesap döneminin ilk {ay} ayında"


def suresi_gecti(o: dict, bugun: date) -> bool:
    """Bir sonraki dönemin raporu çoktan yayımlanmış olmalıydı."""
    s = _d(o["bitis"])
    ay = s.month + 3
    sonraki = date(s.year + (ay - 1) // 12, (ay - 1) % 12 + 1, 28)
    sonraki = (sonraki + timedelta(days=4)).replace(day=1) - timedelta(days=1)   # ay sonu
    return bugun > sonraki + timedelta(days=_SURE.get(o["ay"], 60))


def sonraki_ceyrek_adi(o: dict) -> str:
    q = ceyrek_no(o)
    return "Bir sonraki çeyrek" if not q else f"{q[0]} {q[1] + 1}. çeyrek" if q[1] < 4 else f"{q[0] + 1} 1. çeyrek"


def listede_mi(kod: str | None, yol: Path = LISTE) -> bool:
    try:
        return bool(kod) and kod in ((yaml.safe_load(yol.read_text(encoding="utf-8")) or {}).get("kodlar") or [])
    except (OSError, yaml.YAMLError):
        return False


def endeksleme(k: dict, kod: str | None = None) -> tuple[bool, float | None]:
    """(enflasyon muhasebesi uygulanıyor mu, yıl sonu raporundaki tutarları son raporun TL'sine çeviren çarpan).

    Son rapordaki önceki yıl sonu özkaynağı / yıl sonu raporundaki özkaynak: düzeltme yoksa 1, varsa TÜFE oranı."""
    son, yil = k["son"], k.get("yil")
    if son["bicim"] != kb.GENEL:
        return False, 1.0   # bankalar, sigorta ve finansman şirketleri TMS 29 uygulamıyor
    if yil and son.get("bil0") and yil.get("bil") and yil["bil"]["ozkaynak"]:
        c = son["bil0"]["ozkaynak"] / yil["bil"]["ozkaynak"]
        if abs(c - 1) < 0.02:
            return False, 1.0
        if 1.02 <= c < 1.8:
            return True, c
    return not listede_mi(kod), None


# ---------------------------------------------------------------- analiz

def _madde(baslik: str, durum: str, *cumleler: str) -> dict:
    return {"baslik": baslik, "durum": durum, "metin": " ".join(c.rstrip(".") + "." for c in cumleler if c)}


def ana_is(d: dict | None) -> float | None:
    """Ana iş kârı: brüt kâr − pazarlama − genel yönetim − Ar-Ge (diğer faaliyet, yatırım ve finansman kalemleri hariç)."""
    if not d or d.get("brut") is None:
        return None
    return d["brut"] - sum(abs(d.get(a) or 0.0) for a in ("pazarlama", "genel_yonetim", "arge"))


def favok(d: dict | None) -> float | None:
    e = ana_is(d)
    return None if e is None or d.get("amortisman") is None else e + abs(d["amortisman"])


def net_borc(b: dict | None) -> float | None:
    if not b or b.get("nakit") is None:
        return None
    return b["borc_kv"] + b["borc_uv_kv"] + b["borc_uv"] - b["nakit"] - b["fin_yatirim"]


def _ceyrekler(k: dict, tufe, tms: bool) -> tuple[dict | None, dict | None, bool]:
    """(bu çeyrek, geçen yılın aynı çeyreği, yaklaşık mı). Yıl sonunda 12 ay − 9 ay."""
    son = k["son"]
    if son["ceyrek"]:
        return son["ceyrek"], son["ceyrek0"], False
    dokuz, q = k.get("dokuz"), ceyrek_no(son)
    if son["ay"] != 12 or not dokuz or not dokuz.get("kum0") or not son.get("kum0") or not q:
        return None, None, False
    c = tufe((q[0], 4), (q[0], 3)) if tms else 1.0
    if not c:
        return None, None, False

    def fark(a: dict, b: dict) -> dict:
        return {x: None if a.get(x) is None or b.get(x) is None else a[x] - b[x] * c for x in a}
    return fark(son["kum"], dokuz["kum"]), fark(son["kum0"], dokuz["kum0"]), True


def _tufe_yok(hedef, kaynak):
    return None


def analiz(kod: str, k: dict | None, sektor: str | None = None, tufe=None, bugun: date | None = None) -> dict:
    """k: kap_bilanco.topla() çıktısı. tufe(hedef, kaynak): çeyrek sonu TL'leri arasında çarpan (tms29.carpan) ya da None.

    {durum: 'tamam'|'eski'|'yok', sonuc, tablo, tablo_notu, satirlar, maddeler, olculer, donem, notlar, arti, eksi, no, tarih}
    Ekranda sonuc + tablo [{ad, once, simdi, fark, iyi}] + satirlar [{ad, durum, metin}] durur; maddeler aynı şeyin tam
    cümleli açıklamasıdır (hesap dökümü, testler ve kıyas bunu denetler).
    arti / eksi: hisse dosyasının kullandığı gerekçeler [{konu, kisa, uzun}], önem sırasıyla."""
    bugun = bugun or date.today()
    tufe = tufe or _tufe_yok
    bos = {"kod": kod, "sonuc": "", "tablo": [], "tablo_notu": "", "satirlar": [], "maddeler": [], "olculer": {}, "donem": None, "notlar": [], "arti": [], "eksi": [],
           "no": (k or {}).get("no"), "tarih": (k or {}).get("tarih")}
    if not k or not k.get("son"):
        return bos | {"durum": "yok", "sonuc": "Son bilanço KAP'tan okunamadı; yorum yazılmadı."}
    son = k["son"]
    if suresi_gecti(son, bugun):
        return bos | {"durum": "eski", "donem": ceyrek_adi(son),
                      "sonuc": f"{sonraki_ceyrek_adi(son)} bilançosu KAP'ta görünmüyor. Son bilanço {ceyrek_adi(son)}; eski "
                               "rakamla yorum yazılmadı."}
    tms, carpan = endeksleme(k, kod)
    q = ceyrek_no(son)
    enf = tufe(q, (q[0] - 1, q[1])) if q else None
    s = {"kod": kod, "k": k, "son": son, "tms": tms, "carpan": carpan, "enf": enf - 1 if enf else None,
         "sektor": sektor or "", "tablo": [], "satirlar": [], "maddeler": [], "arti": [], "eksi": [], "olculer": {}, "notlar": []}
    s["c1"], s["c0"], s["yaklasik"] = _ceyrekler(k, tufe, tms)
    if son["bicim"] == kb.GENEL:
        _kar_genel(s)
        if sektor in FINANS_SEKTOR:
            s["maddeler"].append(_madde("Kâr gerçek mi ve borç", "bilinmiyor",
                                        f"{sektor} için nakit akışı, FAVÖK ve borç ölçüleri uygun değil: borç ve nakit işin "
                                        "kendisidir"))
            _satir(s, "Nakit, borç", "bilinmiyor", f"{sektor} için uygun ölçü değil")
        else:
            _kalite(s)
            _borc(s)
    else:
        _kar_finans(s)
        {kb.BANKA: _banka, kb.SIGORTA: _sigorta, kb.FINANSMAN: _finansman}[son["bicim"]](s)
    if son["nitelik"] != "Konsolide":
        s["notlar"].append("Rakamlar yalnız ana şirkete ait (konsolide olmayan rapor).")
    if s["yaklasik"]:
        s["notlar"].append("4. çeyrek, 12 aylık rapordan 9 aylık rapor düşülerek bulundu; yaklaşıktır.")
    return {"kod": kod, "durum": "tamam", "sonuc": _sonuc(s), "tablo": s["tablo"], "tablo_notu": _tablo_notu(s),
            "satirlar": s["satirlar"], "maddeler": s["maddeler"], "olculer": s["olculer"],
            "donem": ceyrek_adi(son), "notlar": s["notlar"], "arti": s["arti"], "eksi": s["eksi"], "no": k["no"],
            "tarih": k["tarih"]}


def _ekle(s: dict, yon: str, konu: str, kisa: str, uzun: str) -> None:
    s[yon].append({"konu": konu, "kisa": kisa, "uzun": uzun})


def _satir(s: dict, ad: str, durum: str, metin: str) -> None:
    """Ekrandaki tek satır: en çok yedi sekiz kelime."""
    s["satirlar"].append({"ad": ad, "durum": durum, "metin": metin})


def _tablo_satiri(s: dict, ad: str, simdi: float | None, once: float | None) -> None:
    """Fark, enflasyondan arındırılmıştır (TÜFE yoksa TL değişimi; _tablo_notu hangisi olduğunu yazar)."""
    if simdi is None:
        return
    d = degisim(simdi, once)
    fark, iyi = fark_metni(simdi, once, d if _reel(s, d) is None else _reel(s, d))
    s["tablo"].append({"ad": ad, "once": tl_kisa(once) if once is not None else "–", "simdi": tl_kisa(simdi), "fark": fark,
                       "iyi": iyi})


def _tablo_notu(s: dict) -> str:
    bas = _donemler(s)[2]
    if s["tms"]:
        return f"{bas}. Rakamlar enflasyondan arındırılmış"
    if s["enf"] is None:
        return f"{bas}. Farktan enflasyon düşülmedi (TÜFE alınamadı)"
    return f"{bas}. Farktan yıllık enflasyon ({yuzde(s['enf'])}) düşüldü"


def _reel(s: dict, d: float | None) -> float | None:
    """TL değişiminden TÜFE'yi düşer; enflasyon muhasebesi uygulanıyorsa zaten arınmıştır. TÜFE yoksa None."""
    if d is None or s["tms"]:
        return d
    return None if s["enf"] is None else (1 + d) / (1 + s["enf"]) - 1


def _birim_cumlesi(s: dict, kiyas: str) -> str:
    if s["tms"]:
        return f"Değişimler {kiyas} göre ve enflasyondan arındırılmış"
    if s["enf"] is None:
        return f"Değişimler {kiyas} göre; enflasyondan arındırılmamış"
    return f"Değişimler {kiyas} göre, TL olarak (enflasyondan arındırılmamış; yıllık enflasyon {yuzde(s['enf'])})"


def _donemler(s: dict) -> tuple[dict, dict | None, str, str]:
    """Kıyas için (bu dönem, geçen yıl, dönem adı, 'geçen yılın aynı …'): çeyrek varsa çeyrek, yoksa birikimli."""
    son = s["son"]
    if s["c1"] and s["c1"].get("net") is not None:
        return s["c1"], s["c0"], ceyrek_adi(son), "geçen yılın aynı çeyreğine"
    return son["kum"], son["kum0"], _bas(kum_adi(son)), "bir önceki yıla" if son["ay"] == 12 else "geçen yılın aynı dönemine"


def _yon_gerekcesi(s: dict, konu: str, ad: str, yon: str, cumle: str, d: float | None) -> None:
    """Kâr yönünü artı/eksi listesine yazar. konu: 'kar' (net kâr) ya da 'ana_is'. d: TL değişimi."""
    ana = konu == "ana_is"
    if yon in ("artti", "kara_gecti"):
        kisa = f"{ad} artıyor" if yon == "artti" else ("ana işi" if ana else "net kârda") + " zarardan kâra geçti"
        _ekle(s, "arti", konu, kisa.replace("net kârda ", ""), cumle)
        return
    kisa = {"zarar_kuculdu": "ana işi hâlâ zararda" if ana else "hâlâ net zararda",
            "zarara_dondu": "ana işi zarara döndü" if ana else "net zarara döndü",
            "zarar_buyudu": "ana iş zararı büyüyor" if ana else "net zararı büyüyor",
            "dustu": f"{ad} {'artışı enflasyonun altında' if d is not None and d >= YATAY else 'düşüyor'}"}.get(yon)
    if kisa:
        _ekle(s, "eksi", konu, kisa, cumle)


def _reel_yon(s: dict, yon: str, d: float | None) -> str:
    """Enflasyondan arındırılmamış artış, TÜFE düşülünce azalışsa yön azalıştır (ve tersi yoktur)."""
    r = _reel(s, d)
    if yon in ("artti", "dustu", "ayni") and r is not None:
        return "ayni" if abs(r) < YATAY else "artti" if r > 0 else "dustu"
    return yon


def _reel_ek(s: dict, d: float | None) -> str:
    r = _reel(s, d)
    if s["tms"] or r is None or d is None:
        return ""
    return f" (enflasyon düşülünce {degisim_metni(r).replace('neredeyse aynı', 'yerinde saydı')})"


def _kar_genel(s: dict) -> None:
    simdi, once, donem, gecen = _donemler(s)
    once = once or {}
    finans = s["sektor"] in FINANS_SEKTOR
    c = []
    satis, satis0 = simdi.get("satis"), once.get("satis")
    ds = degisim(satis, satis0)
    if finans:
        c.append(f"{s['sektor']} için satış tutarı alım satım hacmidir, yorumlanmadı")
    elif satis is not None and satis > 0:
        c.append(f"Satış {tl(satis)}, {degisim_metni(ds)}{_reel_ek(s, ds)}" if ds is not None
                 else f"Satış {tl(satis)}")
        s["olculer"]["satis_degisim"] = _reel(s, ds)
    e, e0 = ana_is(simdi), ana_is(once)
    ey = "bilinmiyor"
    if e is not None and not finans:
        de = degisim(e, e0)
        m, ey = kar_metni("ana iş kârı", e, e0, de)
        m += _reel_ek(s, de)
        ey = _reel_yon(s, ey, de)
        c.append(m)
        s["olculer"] |= {"ana_is": e, "ana_is0": e0, "ana_is_yon": ey}
        if satis and satis > 0:
            s["olculer"]["marj"] = e / satis
            if satis0 and satis0 > 0 and e0 is not None:
                s["olculer"]["marj0"] = e0 / satis0
        _yon_gerekcesi(s, "ana_is", "ana iş kârı", ey, m, de)
    n, n0 = simdi["net"], once.get("net")
    dn = degisim(n, n0)
    m, ny = kar_metni("net kâr", n, n0, dn)
    m += _reel_ek(s, dn)
    ny = _reel_yon(s, ny, dn)
    c.append(m)
    _yon_gerekcesi(s, "kar", "net kâr", ny, m, dn)
    s["olculer"] |= {"net": n, "net0": n0, "net_yon": ny}
    r = _reel(s, ds)
    if r is not None and abs(r) >= 0.10 and not finans:
        _ekle(s, "arti" if r > 0 else "eksi", "satis", f"satışı {'büyüyor' if r > 0 else 'küçülüyor'}",
              f"Satış enflasyon düşülünce {gecen} göre {degisim_metni(r)}")
    if not finans:
        _tablo_satiri(s, "Satış", satis, satis0)
        _tablo_satiri(s, "Ana iş kârı", e, e0)
    _tablo_satiri(s, "Net kâr", n, n0)
    kotu = {"dustu", "zarara_dondu", "zarar_buyudu", "zarar_kuculdu"}
    iyi = {"artti", "kara_gecti"}
    asil = ny if finans or ey == "bilinmiyor" else ey
    durum = ("bilinmiyor" if asil == "bilinmiyor" else "iyi" if asil in iyi and ny not in kotu else
             "zayif" if asil in kotu and ny not in iyi else "orta")
    s["maddeler"].append(_madde(f"Kâr ve satış · {donem}", durum, *c, _birim_cumlesi(s, gecen)))


def kar_adi(o: dict) -> str:
    """'9 aylık kârı' / 'yıllık kârı': kısa gerekçelerde hangi dönemin kârı olduğu belli olsun."""
    return "yıllık kârı" if o["ay"] == 12 else f"{o['ay']} aylık kârı"


def _kalite(s: dict) -> None:
    """Birikimli dönemde vergi öncesi kârın kaynağı ve nakit karşılığı."""
    son, d = s["son"], s["son"]["kum"]
    e, vo, nt, cfo = ana_is(d), d.get("vergi_oncesi"), d.get("net_toplam"), d.get("cfo")
    ad, kisa_ad = _bas(kum_adi(son)), kar_adi(son)
    c, zayif, iyi = [], 0, 0
    kar_, zarar_ = ("Yıllık kâr", "Yıllık zarar") if son["ay"] == 12 else (f"{son['ay']} ay kârı", f"{son['ay']} ay zararı")
    donem = "yılda" if son["ay"] == 12 else f"{son['ay']} ayda"
    if e is None or vo is None:
        c.append("Kârın kaynağı ayrıştırılamadı (raporda gerekli satırlar yok)")
        _satir(s, kar_, "bilinmiyor", "raporda gerekli satırlar yok")
    else:
        yat, par, fin = d["yat_gelir"] + d["yat_gider"], d["parasal"], d["fin_gelir"] + d["fin_gider"]
        s["olculer"] |= {"yatirim_pay": yat / vo if vo > 0 else None, "parasal_pay": par / vo if vo > 0 else None}
        ek = f"ana iş {'kârı' if e > 0 else 'zararı'} {tl(abs(e))}"
        c.append(f"{ad} vergi öncesi {'kâr' if vo > 0 else 'zarar'} {tl(abs(vo))}, {ek}")
        if vo > 0 and not (nt is not None and nt <= 0):   # vergiden sonra zarar varsa kârın kaynağı aranmaz
            def miktar(v: float) -> str:
                return f"{yuzde(v / vo)} kadarı" if v <= vo else "tamamından fazlası"
            def yargi(pay: float, konu: str, nereden: str, v: float, ne: str) -> None:
                nonlocal zayif
                zayif += 2 if pay >= TEK_YUKSEK else 1
                if pay >= TEK_YUKSEK:
                    _ekle(s, "eksi", konu, f"{kisa_ad}nın çoğu {nereden}" if v <= vo else f"{kisa_ad} {ne} olmasa zarardı",
                          f"{ad} vergi öncesi kârın {miktar(v)} {nereden} geldi")
            temiz = True
            kaynak = []
            if yat / vo >= TEK_PAY:
                c.append(f"Bu kârın {miktar(yat)} yatırım gelirlerinden ({tl(yat)}: faiz, menkul kıymet, varlık satışı ya da "
                         "değer artışı); her yıl tekrarlamayabilir")
                yargi(yat / vo, "yatirim", "yatırım gelirlerinden", yat, "yatırım geliri")
                kaynak.append(f"{miktar(yat)} yatırım gelirinden" if yat <= vo else "yatırım geliri olmasa zarardı")
                temiz = False
            if par / vo >= TEK_PAY:
                # Borçlu şirkette parasal kazanç, enflasyonun erittiği borçtur; önce finansman giderini karşılar.
                kalan = par + min(fin, 0.0)
                m = f"Bu kârın {miktar(par)} parasal kazanç ({tl(par)}: enflasyon muhasebesinin nakit getirmeyen kalemi)"
                if fin < 0:
                    m += (f"; {tl(-fin)} finansman gideri düşülünce {tl(kalan)} kalıyor" if kalan > 0 else
                          f", ama {tl(-fin)} finansman gideri bundan büyük")
                c.append(m)
                if kalan / vo >= TEK_PAY:
                    yargi(kalan / vo, "parasal", "parasal kazançtan", kalan, "parasal kazanç")
                    kaynak.append(f"{miktar(kalan)} nakit getirmeyen parasal kazançtan" if kalan <= vo else "parasal kazanç olmasa zarardı")
                    temiz = False
            if e > 0 and temiz:
                iyi += 1
            _satir(s, kar_, "zayif" if e <= 0 or zayif >= 2 else "orta" if kaynak else "iyi",
                   (_birlestir(kaynak) + (", ana iş zararda" if e <= 0 else "")) if kaynak else
                   "ana işten" if e > 0 else "ana iş dışı; ana iş zararda")
            for ad_, v in (("Parasal kayıp", par), ("Yatırım zararı", yat)):
                if v < 0 and -v >= TEK_PAY * vo:
                    c.append(f"{ad_} kârı {tl(-v)} azalttı")
        else:
            zayif += 1
            neden = ""
            if e > 0:
                v, neden = min((fin, "finansman gideri"), (par, "parasal kayıp"), (yat, "yatırım zararı"),
                              (nt - vo if nt is not None else 0.0, "vergi"))
                if v < 0:
                    c.append(f"Ana iş kârını en çok {neden} eritti ({tl(-v)})")
            _satir(s, zarar_, "zayif", "ana işten" if e <= 0 else f"ana iş kârda, {neden} götürdü")
        if e <= 0:
            zayif += 1
    if nt is None or cfo is None:
        c.append("İşletme nakit akışı okunamadı")
        _satir(s, "Kasaya giren", "bilinmiyor", "nakit akışı okunamadı")
    elif nt > 0:
        o = cfo / nt
        s["olculer"]["nakit_orani"] = o
        _satir(s, "Kasaya giren", "iyi" if o >= NAKIT_IYI else "zayif",
               f"{donem} {tl_kisa(cfo)}, net kârın {yuzde(o)} kadarı" if o >= 0 else f"{donem} {tl_kisa(-cfo)} nakit çıktı")
        if o >= NAKIT_IYI:
            c.append(f"İşletmeden {tl(cfo)} nakit girdi; {tl(nt)} net kârı destekliyor")
            iyi += 1
            _ekle(s, "arti", "nakit", f"{kisa_ad} nakitle destekleniyor",
                  f"{ad} {tl(nt)} net kâra karşılık işletmeden {tl(cfo)} nakit girdi")
        elif o >= 0:
            c.append(f"İşletmeden {tl(cfo)} nakit girdi: {tl(nt)} net kârın ancak {yuzde(o)} kadarı")
            zayif += 1
            _ekle(s, "eksi", "nakit", f"{kisa_ad}nın bir kısmı nakde dönmedi",
                  f"{ad} net kârın ancak {yuzde(o)} kadarı nakde döndü")
        else:
            c.append(f"Net kâr {tl(nt)} iken işletmeden {tl(-cfo)} nakit çıktı")
            zayif += 2
            _ekle(s, "eksi", "nakit", f"{kisa_ad} nakde dönmedi", f"{ad} net kâra rağmen işletmeden {tl(-cfo)} nakit çıktı")
    else:
        s["olculer"]["nakit_eksi"] = cfo < 0
        _satir(s, "Kasaya giren", "orta" if cfo > 0 else "zayif",
               f"{donem} {tl_kisa(cfo)}, zarara rağmen artı" if cfo > 0 else f"{donem} {tl_kisa(-cfo)} nakit çıktı")
        if cfo > 0:
            c.append(f"Net zarara rağmen işletmeden {tl(cfo)} nakit girdi")
        else:
            c.append(f"İşletmeden {tl(-cfo)} nakit çıktı")
            zayif += 1
            _ekle(s, "eksi", "nakit", "işletmesi nakit tüketiyor", f"{ad} işletmeden {tl(-cfo)} nakit çıktı")
    durum = "bilinmiyor" if e is None or vo is None else "zayif" if zayif >= 2 else "iyi" if iyi >= 2 and not zayif else "orta"
    s["maddeler"].append(_madde("Kâr gerçek mi", durum, *c))


def _favok_12ay(s: dict) -> tuple[float | None, float | None]:
    """(son 12 ay FAVÖK, önceki yıl sonu FAVÖK'ü), son raporun TL'sinde."""
    son, yil, c = s["son"], s["k"].get("yil"), s["carpan"]
    if son["ay"] == 12:
        return favok(son["kum"]), favok(son["kum0"])
    y = favok(yil["kum"]) if yil and yil["ay"] == 12 else None
    a, b = favok(son["kum"]), favok(son["kum0"])
    if None in (y, a, b) or not c:
        return None, None
    return a + y * c - b, y * c


def _borc(s: dict) -> None:
    son = s["son"]
    b, b0 = net_borc(son["bil"]), net_borc(son["bil0"])
    if b is None:
        s["maddeler"].append(_madde("Borç", "bilinmiyor", "Finansal borç ya da nakit okunamadı"))
        _satir(s, "Borç", "bilinmiyor", "finansal borç ya da nakit okunamadı")
        return
    s["olculer"]["net_borc"] = b
    if b0 is not None:   # borçta artış kötüdür; önceki sütun yıl sonudur, satır adı bunu söyler
        db = degisim(b, b0) if b > 0 else None
        s["tablo"].append({"ad": "Net borç (yıl sonuna göre)" if b > 0 else "Net nakit (yıl sonuna göre)", "once": tl_kisa(b0 if b > 0 else -b0),
                           "simdi": tl_kisa(abs(b)),
                           "fark": fark_metni(b, b0, db)[0] if db is not None else "borç bitti" if b <= 0 < b0 else
                           "borca geçti" if b0 <= 0 < b else "–",
                           "iyi": (b <= 0 < b0 or (None if b <= 0 else False)) if db is None else None if abs(db) < YATAY else db < 0})
    ekr = ", bugünkü parayla" if s["tms"] else ""
    if b <= 0:
        c = [f"Nakit ve yatırımlar finansal borçtan {tl(-b)} fazla"]
        if b0 is not None:
            c.append(f"Önceki yıl sonunda {'bu fazla' if b0 <= 0 else 'net borç'} {tl(abs(b0))} idi{ekr}")
        s["maddeler"].append(_madde("Borç", "iyi", *c))
        _satir(s, "Borç yükü", "iyi", "yok, nakdi borcundan fazla")
        _ekle(s, "arti", "borc", "nakdi borcundan fazla", c[0])
        return
    c = [f"Net borç {tl(b)}" + (f"; önceki yıl sonunda {tl(b0) if b0 > 0 else tl(-b0) + ' net nakit'}{ekr}"
                                if b0 is not None else "")]
    d = son["kum"]
    finans_kolu = bool(d.get("brut")) and abs(d["finans_brut"]) > FINANS_KOLU * abs(d["brut"])
    if s["sektor"] in ("Holding", "GYO") or finans_kolu:
        neden = ("finans kolu bilançoya karışıyor" if finans_kolu else
                 "gelirin çoğu iştiraklerden" if s["sektor"] == "Holding" else "gelir proje teslimine ve değerlemeye bağlı")
        c.append(f"Borç/FAVÖK bu şirkette uygun ölçü değil ({neden})")
        toplam = son["bil"].get("ozkaynak_toplam") or son["bil"]["ozkaynak"]
        if toplam and toplam > 0:
            o = b / toplam
            s["olculer"]["borc_ozkaynak"] = o
            c.append(f"Net borç özkaynağın {yuzde(o)} kadarı")
            durum = "iyi" if o < OZK_IYI else "orta" if o < OZK_YUKSEK else "zayif"
            if finans_kolu:
                durum = "orta" if durum != "iyi" else durum   # finans kolunun fonlaması borçla karışır: kötü denmez
            elif durum != "orta":
                _ekle(s, "arti" if durum == "iyi" else "eksi", "borc", f"borç yükü {'düşük' if durum == 'iyi' else 'yüksek'}",
                      f"Net borç özkaynağın {yuzde(o)} kadarı")
        else:
            durum = "bilinmiyor"
        _satir(s, "Borç yükü", durum, (f"özkaynağın {yuzde(o)} kadarı" if durum != "bilinmiyor" else "hesaplanamadı")
               + " (borç/FAVÖK burada uygun ölçü değil)")
        s["maddeler"].append(_madde("Borç", durum, *c))
        return
    f, f0 = _favok_12ay(s)
    if f is None:
        c.append("Borç/FAVÖK hesaplanamadı (önceki yıl sonu raporu okunamadı ya da amortisman satırı yok)")
        durum = "bilinmiyor"
    elif f <= 0:
        c.append("Son 12 ayda FAVÖK eksi: şirket borcunu ana işinden ödeyecek kazancı üretmiyor")
        durum = "zayif"
        _ekle(s, "eksi", "borc", "borcuna karşı FAVÖK'ü eksi", f"Net borç {tl(b)}, son 12 ay FAVÖK eksi")
    else:
        o = b / f
        o0 = b0 / f0 if b0 is not None and f0 and f0 > 0 else None
        s["olculer"] |= {"borc_favok": o, "borc_favok0": o0}
        yon = "" if o0 is None else ("artıyor" if o > o0 + BORC_YON else "azalıyor" if o < o0 - BORC_YON else "değişmedi")
        c.append(f"Son 12 ay FAVÖK'ünün {kat(o)} katı" + (f", yıl sonunda {kat(max(o0, 0))} kattı: borç yükü {yon}" if yon else ""))
        durum = "iyi" if o < BORC_IYI else "orta" if o < BORC_YUKSEK else "zayif"
        if durum == "iyi":
            _ekle(s, "arti", "borc", "borç yükü düşük", f"Net borç son 12 ay FAVÖK'ünün {kat(o)} katı")
        elif durum == "zayif":
            _ekle(s, "eksi", "borc", "borç yükü yüksek" + (" ve artıyor" if yon == "artıyor" else ""),
                  f"Net borç son 12 ay FAVÖK'ünün {kat(o)} katı")
        elif yon == "artıyor":
            _ekle(s, "eksi", "borc", "borç yükü artıyor", f"Net borç/FAVÖK yıl sonunda {kat(max(o0, 0))} iken {kat(o)} kat oldu")
        elif yon == "azalıyor":
            _ekle(s, "arti", "borc", "borç yükü azalıyor", f"Net borç/FAVÖK yıl sonunda {kat(max(o0, 0))} iken {kat(o)} kat oldu")
    _satir(s, "Borç yükü", durum, "hesaplanamadı (veri eksik)" if f is None else "FAVÖK eksi, borcu ana işinden ödeyemiyor"
           if f <= 0 else f"FAVÖK'ün {kat(o)} katı" + (f", yıl sonunda {kat(max(o0, 0))}" if o0 is not None else ""))
    s["maddeler"].append(_madde("Borç", durum, *c))


# ---------------------------------------------------------------- banka, sigorta, finansman

def _kar_finans(s: dict) -> None:
    simdi, once, donem, gecen = _donemler(s)
    once = once or {}
    n, n0 = simdi["net"], once.get("net")
    dn = degisim(n, n0)
    m, y = kar_metni("net kâr", n, n0, dn)
    m += _reel_ek(s, dn)
    y = _reel_yon(s, y, dn)
    _yon_gerekcesi(s, "kar", "net kâr", y, m, dn)
    c = [m]
    for ad, alan in (("Net faiz (kâr payı) geliri", "net_faiz"), ("Ücret ve komisyon geliri", "komisyon"),
                     ("Esas faaliyet geliri", "esas_gelir")):
        v, v0 = simdi.get(alan), once.get(alan)
        if v is not None:
            _tablo_satiri(s, ad, v, v0)
            d = degisim(v, v0)
            c.append(f"{ad} {tl(v)}" + (f", {degisim_metni(d)}{_reel_ek(s, d)}" if d is not None else ""))
    _tablo_satiri(s, "Net kâr", n, n0)
    s["olculer"] |= {"net": n, "net0": n0, "net_yon": y}
    durum = ("iyi" if y in ("artti", "kara_gecti") else "orta" if y == "ayni" else "bilinmiyor" if y == "bilinmiyor" else "zayif")
    s["maddeler"].append(_madde(f"Kâr · {donem}", durum, *c, _birim_cumlesi(s, gecen)))


def _ozkaynak_karliligi(s: dict) -> None:
    """Yıllıklandırılmış net kâr / ortalama özkaynak, TÜFE ile kıyas (nominal tablo kullanan finans şirketleri)."""
    son = s["son"]
    b, b0 = son["bil"], son["bil0"]
    if not b or not b0 or b["ozkaynak"] <= 0 or b0["ozkaynak"] <= 0:
        s["maddeler"].append(_madde("Özkaynak kârlılığı", "bilinmiyor", "Özkaynak okunamadı"))
        _satir(s, "Özkaynak kârlılığı", "bilinmiyor", "özkaynak okunamadı")
        return
    roe = son["kum"]["net"] * 12 / son["ay"] / ((b["ozkaynak"] + b0["ozkaynak"]) / 2)
    s["olculer"]["roe"] = roe
    m = f"{_bas(kum_adi(son))} kazanılan kâr yıla yayılınca yıllık {'' if roe >= 0 else 'eksi '}{yuzde(roe)} ediyor"
    if s["enf"] is None:
        s["maddeler"].append(_madde("Özkaynak kârlılığı", "bilinmiyor", m, "Enflasyon verisi alınamadı, kıyaslanmadı"))
        _satir(s, "Özkaynak kârlılığı", "bilinmiyor", f"yıllık {'' if roe >= 0 else 'eksi '}{yuzde(roe)}, enflasyon verisi yok")
        return
    s["olculer"]["enflasyon"] = s["enf"]
    ust = roe - s["enf"]
    durum = "iyi" if ust >= 0.05 else "orta" if ust >= -0.05 else "zayif"
    _satir(s, "Özkaynak kârlılığı", durum, f"yıllık {'' if roe >= 0 else 'eksi '}{yuzde(roe)}, enflasyon {yuzde(s['enf'])}")
    k2 = f"Yıllık enflasyon {yuzde(s['enf'])}: " + {
        "iyi": "özkaynağını enflasyonun üstünde büyütüyor", "orta": "ikisi birbirine yakın",
        "zayif": "kârı özkaynağını enflasyona karşı korumaya yetmiyor"}[durum]
    s["maddeler"].append(_madde("Özkaynak kârlılığı", durum, m, k2))
    if durum != "orta":
        _ekle(s, "arti" if durum == "iyi" else "eksi", "roe",
              "özkaynak kârlılığı enflasyonun " + ("üstünde" if durum == "iyi" else "altında"),
              f"Özkaynak kârlılığı {yuzde(roe)}, yıllık enflasyon {yuzde(s['enf'])}")


def _banka(s: dict) -> None:
    d, ad = s["son"]["kum"], _bas(kum_adi(s["son"]))
    nf, ko, top = d.get("net_faiz"), d.get("komisyon"), d.get("faaliyet_geliri")
    if None in (nf, ko, top) or top <= 0:
        s["maddeler"].append(_madde("Kâr gerçek mi", "bilinmiyor", "Bankanın gelir dağılımı okunamadı"))
        _satir(s, "Gelirin kaynağı", "bilinmiyor", "okunamadı")
    else:
        pay = (nf + ko) / top
        s["olculer"]["cekirdek_pay"] = pay
        _satir(s, "Gelirin kaynağı", "iyi" if pay >= CEKIRDEK_IYI else "orta" if pay >= TEK_YUKSEK else "zayif",
               f"{yuzde(pay) + ' kadarı' if pay <= 1 else 'tamamı'} faiz ve komisyondan")
        c = [f"{ad} faaliyet gelirinin {yuzde(min(pay, 1)) if pay <= 1 else 'tamamı'}"
             f"{' kadarı' if pay <= 1 else ''} faiz ve komisyondan ({tl(nf + ko)}); "
             + ("bu bankanın asıl işidir" if pay >= CEKIRDEK_IYI else "kalanı alım satım, kur ve diğer gelirler, her yıl tekrarlamayabilir")]
        if d["karsilik"]:
            kp = abs(d["karsilik"]) / top
            s["olculer"]["karsilik_pay"] = kp
            c.append(f"Batık kredi karşılığı gelirin {yuzde(kp)} kadarını götürdü")
        c.append("Nakit akışı ve FAVÖK bankada uygun ölçü değil")
        s["maddeler"].append(_madde("Kâr gerçek mi", "iyi" if pay >= CEKIRDEK_IYI else "orta" if pay >= TEK_YUKSEK else "zayif", *c))
        if pay < TEK_YUKSEK:
            _ekle(s, "eksi", "kalite", "gelirinin çoğu faiz ve komisyon dışından",
                  f"{ad} faiz ve komisyon, faaliyet gelirinin yalnız {yuzde(pay)} kadarı")
        elif pay >= CEKIRDEK_IYI:
            _ekle(s, "arti", "kalite", "geliri asıl işinden geliyor",
                  f"{ad} faaliyet gelirinin {yuzde(pay) if pay <= 1 else 'tamamı'} faiz ve komisyondan")
    _ozkaynak_karliligi(s)
    s["maddeler"].append(_madde("Borç", "bilinmiyor", "Bankada borç işin kendisidir; borç/FAVÖK burada uygun ölçü değil"))
    _satir(s, "Borç, nakit akışı", "bilinmiyor", "bankada uygun ölçü değil")


def _sigorta(s: dict) -> None:
    d, ad = s["son"]["kum"], _bas(kum_adi(s["son"]))
    t, ya = d.get("teknik"), d["yatirim_aktarilan"]
    if t is None:
        s["maddeler"].append(_madde("Kâr gerçek mi", "bilinmiyor", "Teknik kâr okunamadı"))
        _satir(s, "Sigortacılık", "bilinmiyor", "teknik kâr okunamadı")
    elif ya > 0:
        saf = t - ya
        s["olculer"]["saf_teknik"] = saf
        c = [f"{ad} teknik kâr {tl(t)}; bunun içinde {tl(ya)} yatırım geliri var" if t > 0 else
             f"{ad} teknik zarar {tl(-t)}, {tl(ya)} yatırım gelirine rağmen",
             f"Yatırım geliri çıkarılınca sigortacılık {'kârı' if saf > 0 else 'zararı'} {tl(abs(saf))}"
             + ("" if saf > 0 else ": kâr faize ve piyasaya bağlı")]
        s["maddeler"].append(_madde("Kâr gerçek mi", "iyi" if saf > 0 else "orta" if t > 0 else "zayif", *c))
        _satir(s, "Sigortacılık", "iyi" if saf > 0 else "orta" if t > 0 else "zayif",
               f"{tl_kisa(abs(saf))} {'kâr' if saf > 0 else 'zarar'} (yatırım geliri hariç)")
        _ekle(s, "arti" if saf > 0 else "eksi", "kalite",
              "sigortacılıktan da kazanıyor" if saf > 0 else "sigortacılıkta zararda, kârı yatırım gelirinden", c[1])
    else:
        s["maddeler"].append(_madde("Kâr gerçek mi", "iyi" if t > 0 else "zayif",
                                    f"{ad} teknik {'kâr' if t > 0 else 'zarar'} {tl(abs(t))}"))
        _satir(s, "Sigortacılık", "iyi" if t > 0 else "zayif", f"{tl_kisa(abs(t))} teknik {'kâr' if t > 0 else 'zarar'}")
    _ozkaynak_karliligi(s)
    s["maddeler"].append(_madde("Borç", "bilinmiyor", "Sigorta şirketinde borç/FAVÖK ve nakit akışı uygun ölçü değil"))
    _satir(s, "Borç, nakit akışı", "bilinmiyor", "sigortada uygun ölçü değil")


def _finansman(s: dict) -> None:
    d, ad = s["son"]["kum"], _bas(kum_adi(s["son"]))
    vo, spk, ek = d.get("vergi_oncesi"), d["spk_kar"], d.get("esas_kar")
    p = spk / vo if vo and vo > 0 else None
    _satir(s, "Kârın kaynağı", "bilinmiyor" if vo is None else "zayif" if p is None or p >= TEK_YUKSEK else "orta" if p >= TEK_PAY
           else "iyi", "okunamadı" if vo is None else "vergi öncesi zarar" if p is None else
           f"{yuzde(p) + ' kadarı' if p <= 1 else 'tamamından fazlası'} menkul kıymet işlemlerinden" if p >= TEK_PAY else "ana iş")
    if vo is None or vo <= 0:
        s["maddeler"].append(_madde("Kâr gerçek mi", "bilinmiyor" if vo is None else "zayif",
                                    "Vergi öncesi kâr okunamadı" if vo is None else f"{ad} vergi öncesi zarar {tl(-vo)}"))
    else:
        pay = spk / vo
        s["olculer"]["yatirim_pay"] = pay
        c = [f"{ad} vergi öncesi kâr {tl(vo)}" + (f", asıl işten gelen {tl(ek)}" if ek is not None else "")]
        if pay >= TEK_PAY:
            c.append(f"Kârın {yuzde(pay) + ' kadarı' if pay <= 1 else 'tamamından fazlası'} menkul kıymet işlemlerinden "
                     f"({tl(spk)}); tekrarlamayabilir")
            if pay >= TEK_YUKSEK:
                _ekle(s, "eksi", "kalite", "kârının çoğu menkul kıymet işlemlerinden", c[-1])
        s["maddeler"].append(_madde("Kâr gerçek mi", "zayif" if pay >= TEK_YUKSEK else "orta" if pay >= TEK_PAY else "iyi", *c))
    _ozkaynak_karliligi(s)
    s["maddeler"].append(_madde("Borç", "bilinmiyor", "Finansman şirketinde borç işin kaynağıdır; borç/FAVÖK uygun ölçü değil"))
    _satir(s, "Borç", "bilinmiyor", "finansman şirketinde uygun ölçü değil")


# ---------------------------------------------------------------- tek cümlelik sonuç

_SIRA = ("ana_is", "kar", "yatirim", "parasal", "kalite", "nakit", "borc", "roe", "satis")
_KALITE_KONU = {"yatirim", "parasal", "kalite", "nakit"}


def _sonuc(s: dict) -> str:
    """En çok ikişer artı ve eksi: 'X ve Y; ama Z.' Ana iş ile net kâr aynı yöndeyse yalnız ana iş, kâr kalitesinden de
    yalnız en önemlisi söylenir (aynı şeyi iki kez duymamak için)."""
    def sec(yon: str) -> list[str]:
        out, kalite = [], False
        l = sorted(s[yon], key=lambda g: _SIRA.index(g["konu"]) if g["konu"] in _SIRA else 99)
        ana = any(g["konu"] == "ana_is" for g in l)
        for g in l:
            if g["konu"] == "kar" and ana or g["konu"] in _KALITE_KONU and kalite:
                continue
            kalite = kalite or g["konu"] in _KALITE_KONU
            out.append(g["kisa"])
        return out[:2]
    a, e = sec("arti"), sec("eksi")
    if not a and not e:
        return "Belirgin bir değişiklik yok."
    if a and e:
        return _bas(_birlestir(a)) + "; ama " + _birlestir(e) + "."
    return _bas(_birlestir(a or e)) + "."
