"""Borcun kaynağı ve yatırımın durumu: hisse sayfası "Borç ve yatırım" bölümü (28.12.2026).

Mustafa: "Hisselerin borçları nerden geliyor bakabiliyor muyuz yatırımları ne zaman kara gececek gibi konuları koyabiliyor
muyuz". Yalnız bilgi: puana, listelere, sepete girmez. Rakamlar KAP finansal raporundan (src/kap_bilanco.py), yapay zeka yok.

Borcun kaynağı bir köprüdür: net borçtaki değişim = kasadan çıkan − kasaya giren + kasadan geçmeyen etki. Para izlenemediği
için "şu kredi şuna harcandı" denmez; hangi kalemin nakit istediği söylenir. Satırların toplamı net borç değişimine her zaman
eşittir; açıklanamayan kısım "Kasadan geçmeyen" satırında durur, saklanmaz.
"""
from __future__ import annotations

from src import bilanco_analisti as ba, borc_ozeti, kap_bilanco as kb

ANA_PAY = 0.25          # kasadan çıkanların bu payı ve fazlası cümlede adıyla söylenir (en çok iki kalem)
YON = 0.05              # net borçta ±%5 (özkaynak yerine ilk borca göre): "neredeyse aynı"
ISARET_PAYI = 0.02      # ters işaretli kalem, kasadan çıkanların bu payından büyükse rapor güvenilmez sayılır
KIRALIK = 0.25          # kullanım hakkı varlığı / maddi duran varlık: üstünde yatırım/amortisman yorumlanmaz
YENILEME = 1.0          # yatırım / amortisman: altı yalnız yıpranan kadar bile değil
BUYUME = 1.5            # üstü: kapasite büyüten yatırım
SATIS = "tahsil edilmeyen satışlar"
KASADAN_GECMEYEN = "kur farkı ve kiralama etkisi"      # tablodaki "Kasadan geçmeyen" satırı; açıklaması sayfada
YOK_SEKTOR = ("Aracı kurum", "Yatırım ortaklığı")

# Raporda yalnız eksi (ödeme) ya da yalnız artı (tahsilat) olabilen satırlar; şirket ters işaretle yüklemişse köprü kurulmaz
_CIKIS = ("yatirim", "gayrimenkul", "faiz_f", "faiz_o", "temettu", "geri_alim")
# (alınan faiz satırı eksi olabilir: bazı şirketler net faizi oraya yazıyor, toplam yine tutuyor)
_GIRIS = ("yatirim_satis", "gayrimenkul_satis", "sermaye", "geri_satis")

ADLAR = {"is": "İşten kazandığı", "alacak_stok": "Alacak ve stoka giden", "tedarik": "Tedarikçi ve avanslardan",
         "sermaye": "Alacak, stok, tedarikçi", "yatirim": "Yatırım harcaması", "faiz": "Faiz (net)",
         "ortak": "Temettü ve sermaye", "diger_yatirim": "İştirak ve diğer yatırım", "artik": "Kasadan geçmeyen"}


def _t(d: dict, *adlar: str) -> float:
    return sum(d.get(a) or 0.0 for a in adlar)


def _guvenilir(a: dict) -> bool:
    """Ana toplamlar var ve ödeme/tahsilat satırlarının işareti doğru mu?"""
    if any(a.get(x) is None for x in ("cfo", "cff", "sermaye_ihtiyaci")):
        return False
    olcek = sum(abs(a.get(x) or 0.0) for x in ("cfo", "cfi", "cff", "sermaye_ihtiyaci", "yatirim")) or 1.0
    ters = [abs(a[x]) for x in _CIKIS if (a.get(x) or 0) > 0] + [abs(a[x]) for x in _GIRIS if (a.get(x) or 0) < 0]
    return max(ters, default=0.0) <= ISARET_PAYI * olcek


def _satirlar(a: dict, bas: dict, son: dict, c: float = 1.0) -> dict[str, float | None]:
    """Bir dönemin köprüsü, c ile bugünkü TL'ye taşınmış (artı: borcu azaltır, eksi: borcu artırır). bas, son: bakiyeler.

    alacak_stok + tedarik = sermaye; ötekilerle birlikte toplam = net borçtaki azalış. Kısa vadeli menkul kıymet net borçtan
    düşülür: ona konan (ya da ondan gelen) para borcu değiştirmez, diğer yatırımlardan en çok sıfıra kadar geri çıkarılır."""
    faiz_is = _t(a, "faiz_o", "faiz_gelir_o")
    r = {"is": a["cfo"] - a["sermaye_ihtiyaci"] - faiz_is, "sermaye": a["sermaye_ihtiyaci"],
         "yatirim": _t(a, "yatirim", "yatirim_satis", "gayrimenkul", "gayrimenkul_satis"),
         "faiz": faiz_is + _t(a, "faiz_f", "faiz_gelir_f", "faiz_gelir_i"),
         "ortak": _t(a, "temettu", "sermaye", "avans", "geri_alim", "geri_satis")}
    dy, fy = (a.get("cfi") or 0.0) - r["yatirim"] - _t(a, "faiz_gelir_i"), son["fin_yatirim"] - bas["fin_yatirim"]
    r["diger_yatirim"] = min(0.0, dy + fy) if dy < 0 < fy else max(0.0, dy + fy) if fy < 0 < dy else dy
    r["artik"] = ba.net_borc(bas) - ba.net_borc(son) - sum(r.values())
    r = {x: v * c for x, v in r.items()}
    if any(a.get(x) is not None for x in ("alacak", "sozlesme", "stok")):
        r["alacak_stok"] = _t(a, "alacak", "sozlesme", "stok") * c
        r["tedarik"] = r["sermaye"] - r["alacak_stok"]
    return r


def _donem_adi(o: dict) -> str:
    q = ba.ceyrek_no(o)
    if not q:
        return f"{o['ay']} ay, {o['bitis'][8:]}.{o['bitis'][5:7]}.{o['bitis'][:4]}"
    return f"{q[0]}" if o["ay"] == 12 else f"{q[0]} ilk {o['ay']} ay"


def donemler(k: dict, c: float | None) -> tuple[list[dict], str]:
    """([{ad, bas, son, satir}] eskiden yeniye, neden). Tutarlar son raporun TL'sinde. Önceki yıl, raporu ve TL çarpanı
    varsa eklenir; son dönem kurulamıyorsa liste boştur."""
    son, yil, out = k["son"], k.get("yil"), []
    for o, x in ((yil, c), (son, 1.0)):
        if not o or not x or o.get("ay") is None or (o is yil and o["ay"] != 12):
            continue
        a = (o.get("nakit_akis") or {}).get("kum")
        b0, b1 = ba.net_borc(o.get("bil0")), ba.net_borc(o.get("bil"))
        if not a or b0 is None or b1 is None:
            neden = "nakit akışı ya da borç satırları raporda yok"
        elif not _guvenilir(a):
            neden = "nakit akış tablosunda eksik ya da ters işaretli satır var"
        else:
            out.append({"ad": _donem_adi(o), "bas": b0 * x, "son": b1 * x, "satir": _satirlar(a, o["bil0"], o["bil"], x)})
            continue
        if o is son:
            return [], neden
    return out, ""


# ---------------------------------------------------------------- cümle

def _nereye(ad: str, t: dict, sektor: str) -> str:
    if ad == "sermaye":
        al, st, te = t["_alacak"], t["_stok"], t.get("tedarik") or 0.0
        if min(al, st) < 0 and al + st <= te:
            return (("projeler ve stoklar" if sektor == "GYO" else "stoklar") if st < 1.5 * al else SATIS if al < 1.5 * st
                    else f"{SATIS} ve stoklar")
        return "tedarikçi borcunun ödenmesi" if te < 0 else "günlük işin döndürülmesi"
    return {"yatirim": "yatırım harcaması", "faiz": "faiz", "diger_yatirim": "iştirak, avans ve diğer yatırımlar",
            "ortak": "pay geri alımı" if t["_geri_alim"] < t["_temettu"] else "temettü", "is": "ana işin nakit açığı",
            "artik": KASADAN_GECMEYEN}[ad]


def _nereden(ad: str) -> str:
    return {"is": "işten kazanılan para", "sermaye": "alacak, stok ve tedarikçi tarafında açılan nakit",
            "ortak": "ortakların koyduğu sermaye", "yatirim": "varlık satışı", "faiz": "faiz geliri",
            "diger_yatirim": "iştirak ve diğer yatırım satışı",
            "artik": "kur ve enflasyon gibi kasadan geçmeyen etkiler"}[ad]


def _eritme(d: list[dict], tufe, uclar: list[tuple]) -> float | None:
    """Enflasyon muhasebesinde borcun satın alma gücü kaybı: dönem başı borcu x (1 − 1/TÜFE). TÜFE yoksa None."""
    top = 0.0
    for x, (once, sonra) in zip(d, uclar):
        e = tufe(sonra, once) if once and sonra else None
        if not e:
            return None
        top += max(x["bas"], x["son"], 0.0) * (1 - 1 / e)
    return top


def _nakit_payi(ana: dict) -> tuple[float, int]:
    """(borçlanma hariç kasaya giren − çıkan, işareti; başa başsa 0). Kasadan geçmeyen etki nakit açığı değildir (THYAO)."""
    nakit = {x: v for x, v in ana.items() if x != "artik"}
    top = sum(nakit.values())
    return top, 0 if abs(top) < 0.03 * sum(-v for v in nakit.values() if v < 0) else 1 if top > 0 else -1


def cumle(d: list[dict], t: dict, sektor: str, eritme: float | None = None) -> tuple[str, str]:
    """(net borcun yönü, onu en çok ne büyüttü ya da küçülttü). Kısa: tutarlar tabloda. Kasadan geçmeyen etki de sıralamaya girer."""
    b0, b1 = d[0]["bas"], d[-1]["son"]
    once = f"{int(d[0]['ad'][:4]) - 1} sonunda" if d[0]["ad"][:4].isdigit() else "dönem başında"
    fark = b1 - b0
    ilk = ba.tl(b0) if b0 > 0 else f"{ba.tl(-b0)} net nakit vardı"
    simdi = f"Net borç {ba.tl(b1)}" if b1 > 0 else f"Net borcu yok, {ba.tl(-b1)} net nakdi var"
    yon = f"{simdi} ({once} {'net borç ' if b1 <= 0 < b0 else ''}{ilk})."
    ana = {x: t[x] for x in ("is", "sermaye", "yatirim", "faiz", "ortak", "diger_yatirim", "artik")}
    esik = YON * max(abs(b0), abs(b1))
    if abs(fark) < esik:
        return yon, "Pek değişmedi."
    if fark > 0:
        if _nakit_payi(ana)[1] >= 0:        # nakit açığı yok: artışın tamamı kasadan geçmeyen etkiden (THYAO)
            return yon, f"Büyüten yalnız {KASADAN_GECMEYEN}; kasaya giren para çıkana yetti."
        cikan = sum(-v for v in ana.values() if v < 0)
        sec = sorted((x for x, v in ana.items() if v < 0 and -v >= ANA_PAY * cikan), key=lambda x: ana[x])[:2]
        return yon, f"Büyüten: {', sonra '.join(_nereye(x, t, sektor) for x in sec)}." if sec else ""
    en = max(ana, key=ana.get)
    if en == "artik" and eritme is not None and t["artik"] <= 1.15 * eritme:
        return yon, "En çok enflasyon eritti; bu, kasadan yapılan bir ödeme değil."
    return yon, f"Küçülten: {_nereden(en)}."


# ---------------------------------------------------------------- satırlar

def _isaretli(v: float) -> str:
    return ("+" if v > 0 else "") + ba.tl_kisa(v)


def _tablo(d: list[dict], t: dict) -> dict:
    """{basliklar, satirlar: [{ad, hucre: [(metin, iyi)]}]}; en büyük kalemin %3'ünü bulmayan satır yazılmaz."""
    sira = ["is"] + (["alacak_stok", "tedarik"] if all("alacak_stok" in x["satir"] for x in d) else ["sermaye"]) + [
        "yatirim", "faiz", "ortak", "diger_yatirim", "artik"]
    esik = 0.03 * max(abs(x["satir"][a]) for x in d for a in sira)
    satir = []
    for a in sira:
        v = [x["satir"][a] for x in d]
        if max(abs(x) for x in v) >= esik:
            satir.append({"ad": ADLAR[a], "hucre": [("–", None) if abs(x) < 0.5e5 else (_isaretli(x), None if a == "artik" else x > 0) for x in v]})
    son = [x["son"] for x in d]
    satir.append({"ad": "Dönem sonu net borç" if max(son) > 0 else "Dönem sonu net nakit", "son": True,
                  "hucre": [(ba.tl_kisa(x if max(son) > 0 else -x) if x > 0 or max(son) <= 0 else f"yok ({ba.tl_kisa(-x)} nakit)", None) for x in son]})
    return {"basliklar": [x["ad"] for x in d], "satirlar": satir}


def _on_iki_ay(k: dict, c: float | None, oku) -> float | None:
    """Son 12 ay = bu yılki birikim + önceki tam yıl − önceki yılın aynı dönemi (hepsi son raporun TL'sinde)."""
    son, yil = k["son"], k.get("yil")
    a = oku(son, "kum")
    if son["ay"] == 12:
        return a
    y, b = (oku(yil, "kum") if yil and yil["ay"] == 12 else None), oku(son, "kum0")
    return None if None in (a, y, b) or not c else a + y * c - b


def _harcama(o: dict | None, donem: str) -> float | None:
    a = ((o or {}).get("nakit_akis") or {}).get(donem)
    if not a or not _guvenilir(a):
        return None
    return -_t(a, "yatirim", "yatirim_satis", "gayrimenkul", "gayrimenkul_satis")      # tablodaki kalemle aynı: satılan varlık düşülür


def _borc_satirlari(k: dict, o: dict) -> list[dict]:
    """Özetin "riske girer" cümlesinde geçen vade satırı burada yinelenmez. o: borc_ozeti.ozet() çıktısı."""
    son, out = k["son"], []
    b = son["bil"]
    toplam = b["borc_kv"] + b["borc_uv_kv"] + b["borc_uv"]
    kisa = b["borc_kv"] + b["borc_uv_kv"]
    kasa = b["nakit"] + b["fin_yatirim"]
    if toplam > 0 and "bir yılda ödeyeceği" not in (o["risk"] or ""):
        out.append({"ad": "Bir yıl içinde ödenecek", "iyi": None,
                    "metin": f"borcun {ba.yuzde(kisa / toplam)} kadarı, {ba.tl_kisa(kisa)}; kasada {ba.tl_kisa(kasa)}"})
    ek = (son.get("ek") or {}).get("bil") or {}
    if ek.get("satici") and (ek.get("satici_grup") or 0) >= 0.5 * ek["satici"]:
        out.append({"ad": "Tedarikçiye borç", "iyi": None, "metin": f"{ba.tl_kisa(ek['satici'])}, {ba.yuzde(ek['satici_grup'] / ek['satici'])} kadarı "
                    "grup şirketlerine (net borca girmez)"})
    return out


_YATIRIM = {"buyume": "Büyüme yatırımı yapıyor", "yenileme": "Daha çok eskiyeni yeniliyor", "az": "Büyüme yatırımı görünmüyor"}


def _yatirim_ozeti(duzey: str | None, kazanc: str | None, yil: int | None) -> dict | None:
    """{metin, renk}. kazanc: artti | dustu | ayni (FAVÖK, enflasyon düşülmüş). Yan yana iki gözlem; biri ötekinin nedeni denmez."""
    if not duzey:
        return None
    b = duzey == "buyume"
    ek = {"artti": f", kazancı {'da ' if b else ''}{yil} yılına göre arttı", "ayni": f", kazancı {yil} yılına göre pek değişmedi",
          "dustu": f"{' ama' if b else ','} kazancı {yil} yılına göre düştü"}.get(kazanc, "")
    return {"metin": _YATIRIM[duzey] + ek + ".", "renk": {"artti": "artis", "dustu": "uyarirenk"}.get(kazanc, "") if b else ""}


def _yatirim_satirlari(k: dict, c: float | None, sektor: str, tufe) -> tuple[list[dict], dict | None]:
    """(satırlar, tek cümlelik özet). Ne kadar yatırım yapıyor, bu sürede ana iş kazancı ne oldu. Neden sonuç iddiası yok."""
    son, yil, out = k["son"], k.get("yil"), []
    h = _on_iki_ay(k, c, _harcama)
    am = _on_iki_ay(k, c, lambda o, d: ((o or {}).get(d) or {}).get("amortisman"))
    if h is None:
        h = _harcama(son, "kum")
        return [{"ad": "Yatırım", "iyi": None, "metin": "raporlardan okunamadı" if h is None else
                 f"{ba.kum_adi(son)} {ba.tl_kisa(h)}" if h > 0 else f"{ba.kum_adi(son)} net harcama yok"}], None
    if h <= 0:
        return [{"ad": "Son 12 ay yatırım", "iyi": None, "metin": "sattığı varlık, yeni yatırımından fazla" if h < 0 else
                 "raporda yatırım harcaması yok"}], None
    ay9 = _harcama(son, "kum") or 0.0
    if h < 0.98 * ay9:      # geçen yılın raporları birbirini tutmuyor ya da son çeyrekte satış var: 12 ay, bu yılın aylarından az çıkamaz
        am, adi, m = None, "Yatırım", f"{ba.kum_adi(son)} {ba.tl_kisa(ay9)}"
    else:
        adi, m = "Son 12 ay yatırım", ba.tl_kisa(h)
    ek, duzey = (son.get("ek") or {}).get("bil") or {}, None
    if (ek.get("kullanim") or 0.0) >= KIRALIK * (ek.get("duran") or 0.0) and ek.get("kullanim"):
        m += " (kiralamayla gelen varlıklar hariç)"      # kiralık varlığın payı amortismanı şişirir, kıyas yanıltır
    elif am and sektor != "GYO":
        oran = round(h / abs(am), 1)
        m += f", amortismanın {ba.kat(oran)} katı" if oran <= 20 else ", amortismanın 20 katından fazla"
        duzey = "buyume" if oran >= BUYUME else "yenileme" if oran >= YENILEME else "az"
    out.append({"ad": adi, "iyi": None, "metin": m})
    if sektor in ("GYO", "Holding") or not yil or yil["ay"] != 12 or not c:
        return out, _yatirim_ozeti(duzey, None, None)
    f1, f0 = ba._favok_12ay({"son": son, "k": k, "carpan": c})[0], ba.favok(yil.get("kum0"))
    q1, q0 = ba.ceyrek_no(son), ba.ceyrek_no(yil)
    if f1 is None or f0 is None or not q1 or not q0:
        return out, _yatirim_ozeti(duzey, None, None)
    tms = c != 1.0 or _tms(k)
    x = c if tms else tufe(q1, (q0[0] - 1, 4))      # uygulamayan şirkette de fark enflasyondan arındırılır
    if not x:
        return out, _yatirim_ozeti(duzey, None, None)
    d = ba.degisim(f1, f0 * x)
    metin, iyi = ba.fark_metni(f1, f0 * x, d)
    if d is not None and d >= 9:
        metin = "çok düşük bir düzeyden arttı"
    out.append({"ad": "Yıllık FAVÖK", "iyi": iyi, "metin": f"{q0[0] - 1} yılında {ba.tl_kisa(f0 * x)}, şimdi "
                f"{ba.tl_kisa(f1)}: " + ("değişmedi" if d is not None and abs(d) < ba.YATAY else metin) + " (enflasyon düşülmüş)"})
    kazanc = None if iyi is None and d is None else "ayni" if d is not None and abs(d) < ba.YATAY else "artti" if iyi else "dustu"
    return out, _yatirim_ozeti(duzey, kazanc, q0[0] - 1)


def _tms(k: dict) -> bool:
    return ba.endeksleme(k)[0]


def _doviz_satiri(tl: float | None, brut: float, tms: bool) -> list[dict]:
    """Raporunu dövizle tutan (enflasyon muhasebesi uygulamayan) şirkette dipnot tablosu TL'yi yabancı para sayar: yazılmaz."""
    if tl is None or brut <= 0 or not tms:
        return []
    pay = min(tl / brut, 1.0)
    return [{"ad": "Dövizli borç", "iyi": None, "metin": "yok denecek kadar az" if pay < 0.01 else
             "borcun neredeyse tamamı" if pay >= 0.97 else f"borcun {ba.yuzde(pay)} kadarı, {ba.tl_kisa(tl)}"}]


def _olculer(k: dict, c: float | None, sektor: str, tufe, t: dict | None, dl: list[dict], adi: str, brut: float, doviz: float | None,
             analiz: dict) -> dict:
    """borc_ozeti.ozet() girdisi. Borç yükü ve ana iş yönü Bilanço analizinden aynen gelir: iki bölüm çelişmesin."""
    son = k["son"]
    b, ek = son["bil"], (son.get("ek") or {}).get("bil") or {}
    alacak, stok = _t(ek, "alacak", "sozlesme"), ek.get("stok") or 0.0

    def kalem(ad: str):
        def oku(o, d):
            a = ((o or {}).get("nakit_akis") or {}).get(d)
            if not a or not _guvenilir(a) or (ad == "faiz" and a.get("faiz_f") is None and a.get("faiz_o") is None):
                return None
            faiz_is = _t(a, "faiz_o", "faiz_gelir_o")
            return a["cfo"] - a["sermaye_ihtiyaci"] - faiz_is if ad == "is" else -(faiz_is + _t(a, "faiz_f", "faiz_gelir_f", "faiz_gelir_i"))
        return oku
    h, ay9 = _on_iki_ay(k, c, _harcama), _harcama(son, "kum")
    yat = ("son 12 ayda", h) if h and h > 0 and h >= 0.98 * (ay9 or 0.0) else (ba.kum_adi(son), ay9) if ay9 and ay9 > 0 else None
    oz = b.get("ozkaynak_toplam") if b.get("ozkaynak_toplam") is not None else b.get("ozkaynak")
    yil0 = dl[0]["ad"][:4] if dl else ""
    return {"olculer": analiz.get("olculer") or {}, "net_borc": ba.net_borc(b), "net_borc0": ba.net_borc(son.get("bil0")),
            "yuk_durum": next((x["durum"] for x in analiz.get("satirlar") or [] if x["ad"] == "Borç yükü"), None),
            "favoksuz": sektor in ("GYO", "Holding"), "favok": ba._favok_12ay({"son": son, "k": k, "carpan": c})[0], "is12": _on_iki_ay(k, c, kalem("is")),
            "net_faiz": _on_iki_ay(k, c, kalem("faiz")), "kisa": b["borc_kv"] + b["borc_uv_kv"], "brut": brut,
            "kasa": b["nakit"] + b["fin_yatirim"], "eksi": oz is not None and oz < 0, "t": t, "satis_mi": SATIS in adi, "sermaye_adi": adi,
            "alacak": alacak, "stok": stok,
            "ilk": f"{int(yil0) - 1} sonundan" if yil0.isdigit() else "dönem başından", "yatirim": yat,
            "doviz_pay": min(doviz / brut, 1.0) if doviz is not None and brut > 0 else None}


def hesapla(kod: str, k: dict | None, sektor: str | None = None, tufe=None, bugun=None, doviz: float | None = None,
            takvim: list[dict] | None = None, analiz: dict | None = None) -> dict:
    """Bölümün içeriği: {durum, neden, yon, sonuc, tablo, borc, yatirim, notlar}. durum: tamam | yok | uygun_degil | eski |
    gizli (banka gibi: sayfada hiç yer tutmaz). doviz: dövizli finansal borç, TL (doviz_borcu.hisse); takvim: şirketin
    KAP'ta açıkladığı tarihler (kap_yatirim.hisse), okunamadıysa None."""
    from datetime import date

    sektor, tufe = sektor or "", tufe or ba._tufe_yok
    bos = {"durum": "yok", "neden": "", "yon": "", "sonuc": "", "tablo": None, "ozet": None, "borc": [], "yatirim": [],
           "yatirim_ozet": None, "takvim": [], "notlar": []}
    son = (k or {}).get("son")
    if not son:
        return bos | {"neden": "Son bilanço KAP'tan okunamadı."}
    d = son["kum"]
    if not kb.tam_mi(k):
        return bos | {"neden": "Nakit akış tablosu henüz okunmadı; KAP yanıt verince dolar."}
    if son["bicim"] != kb.GENEL or sektor in YOK_SEKTOR:
        return bos | {"durum": "gizli", "neden": "Bankada, sigortada ve finans şirketinde borç işin kendisidir; bu hesap yapılmaz."}
    if d.get("brut") and abs(d["finans_brut"]) > ba.FINANS_KOLU * abs(d["brut"]):
        return bos | {"durum": "uygun_degil", "neden": "Grubun içinde banka ya da finans şirketi var; onların borcu "
                                                       "karıştığı için kaynağı ayrılamıyor."}
    if ba.suresi_gecti(son, bugun or date.today()):
        return bos | {"durum": "eski", "neden": "Bilançonun süresi geçmiş; eski rakamla yazılmadı."}
    tms, c = ba.endeksleme(k, kod)
    dl, neden = donemler(k, c)
    out = bos | {"durum": "tamam", "neden": neden}
    b = son["bil"] or {}
    if ba.net_borc(b) is None:
        return bos | {"neden": "Raporda borç ya da nakit satırı okunamadı."}
    brut = b["borc_kv"] + b["borc_uv_kv"] + b["borc_uv"]
    t, adi = None, ""
    if dl:
        t = {x: sum(z["satir"].get(x) or 0.0 for z in dl) for x in ADLAR}
        akim = [((o.get("nakit_akis") or {}).get("kum") or {}, x) for o, x in ((k.get("yil") if len(dl) > 1 else None, c), (son, 1.0)) if o]
        for ad, alan in (("_alacak", ("alacak", "sozlesme")), ("_stok", ("stok",)), ("_temettu", ("temettu",)), ("_geri_alim", ("geri_alim",))):
            t[ad] = sum(_t(a, *alan) * (x or 1.0) for a, x in akim)
        adi = _nereye("sermaye", t, sektor)
    if brut <= 0:
        out["yon"] = "Finansal borcu yok."
    elif dl:
        qs = ba.ceyrek_no(son)
        uc = [((qs[0] - 2, 4), (qs[0] - 1, 4)), ((qs[0] - 1, 4), qs)][-len(dl):] if qs else [(None, None)] * len(dl)
        out["yon"], out["sonuc"] = cumle(dl, t, sektor, _eritme(dl, tufe, uc) if tms else None)
        if max(x["son"] for x in dl) > 0 or dl[0]["bas"] > 0:
            out["tablo"] = _tablo(dl, t)
        else:
            out["sonuc"] = ""      # baştan sona net nakitte: borcu büyüten bir şey aranmaz
        a = son["nakit_akis"]["kum"]
        if a.get("faiz_f") is None and a.get("faiz_o") is None and d["fin_gider"]:
            out["notlar"].append("Rapor ödenen faizi ayrı yazmıyor; işten kazandığının içinde.")
        out["notlar"].append("Tutarlar son bilanço tarihinin parasına çevrildi." if tms else
                             "Şirket enflasyon düzeltmesi yapmıyor, tutarlar kendi döneminin parasıyla.")
    else:
        out["yon"] = f"Net borç {ba.tl(ba.net_borc(b))}; kaynağı ayrılamadı: {neden}."
    out["yatirim"], yo = _yatirim_satirlari(k, c, sektor, tufe)
    out["yatirim_ozet"] = yo
    g = _olculer(k, c, sektor, tufe, t, dl, adi, brut, doviz if tms else None, analiz or {})
    if yo and yo["metin"].startswith(_YATIRIM["az"]):
        g["yatirim"] = None      # eskiyeni bile yenilemeyen harcama için "kazanca dönüşürse" denmez (SISE)
    out["ozet"] = borc_ozeti.ozet(g)
    out["borc"] = _doviz_satiri(doviz, brut, tms) + _borc_satirlari(k, out["ozet"])
    out["takvim"] = takvim or []
    if not takvim:
        out["yatirim"].append({"ad": "Devreye girme tarihi", "iyi": None, "metin": "KAP bildirimleri okunamadı" if takvim is None else
                               "şirketin son 14 aydaki KAP bildirimlerinde bulunamadı"})
    return out


TABLO_NOTU = "Artı borcu azaltır, eksi büyütür. Küçük kalemler yazılmadı."
ACIKLAMA = (
    "**Borcun kaynağı:** net borç (finansal borç eksi nakit ve kısa vadeli menkul kıymet) iki bilanço arasında neden değişmiş, "
    "şirketin nakit akış tablosundan çıkarılır. Satırların toplamı borçtaki değişime eşittir. Para izlenemez: hangi kredinin "
    "neye harcandığı değil, hangi kalemin nakit istediği görülür.",
    "**İşten kazandığı:** alacak, stok ve tedarikçi hareketi hariç işletme nakdi (vergi düşülmüş). **Alacak ve stoka giden:** satıp "
    "tahsil etmediği ya da stokta duran para. **Tedarikçi ve avanslardan:** satıcıya geç ödeyerek ve müşteriden peşin alarak bulunan para.",
    "**Kasadan geçmeyen:** kur farkı, enflasyon düzeltmesi, yeni kiralama, işleyen faiz ve menkul kıymetin değer değişimi. Raporlar "
    "bunları tek tek ayırmadığı için birlikte yazılır. **Kasaya giren para:** işten kazanılanın yanında alınan faizi, varlık satışını ve "
    "ortakların koyduğu sermayeyi de içerir.",
    "**Durum:** üç ölçüye bakar. Borç yükü (Bilanço'daki düzey), bir yılda ödeyeceğini kasası ve son 12 ayda işten kazandığıyla karşılama "
    "gücü (1 ve üstü iyi, 0,5 altı kötü), FAVÖK'ün ödediği net faize oranı (3 ve üstü iyi, 1,5 altı kötü). İkisi kötüyse ya da özkaynağı "
    "eksiyse riskli; yük ve vade iyiyse rahat; kalanı izlenmeli. İyiye ve riske girme cümleleri koşuldur, tahmin değildir.",
    "**Yatırımın durumu:** harcama, eskiyen varlıkların yıllık payıyla (amortisman) kıyaslanır; 1,5 katı ve üstü kapasite büyütme "
    "sayılır. FAVÖK'ün artması yatırımdan geldiğini kanıtlamaz.",
    "**Tarih:** şirketler yatırımın ne zaman kâra geçeceğini neredeyse hiç açıklamaz; burada devreye girme ya da üretime başlama "
    "tarihi, şirketin kendi cümlesiyle yazar. Tahmin üretilmez. Bulunamadı yazması yatırımın olmadığını göstermez.",
    "**Dövizli borç:** raporun dipnotundaki döviz tablosundan okunur; tablonun kendi toplamı tutmuyorsa yazılmaz.",
)
