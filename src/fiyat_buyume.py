"""Bugünkü fiyat hangi kâr büyümesini istiyor, şirket gerçekte ne kadar büyüdü? (28.12.2026, Mustafa "Bunu öne al")

Yalnız bilgi: puanı, listeleri, sepeti etkilemez; alım sinyali olarak sınanmadı. Kural config/on_kayit.yaml `fiyat_buyume`.

GEREKEN BÜYÜME (g, enflasyonun üstünde, yılda, 10 yıl):
  F/K = toplam(t=1..10) ((1+g)/(1+k))^t + ((1+g)/(1+k))^10 x (1+s)/(k-s)
  k: reel getiri beklentisi, alt uç %10, üst uç %15; s: 10 yıldan sonraki reel büyüme %2.
Bütün kârın ortağa kaldığı varsayılır. Büyümek için kârını yatırıma ayıran şirkette gereken büyüme daha yüksektir, bu
yüzden aralık "en az" diye okunur. Uygun olmayan hissede sayı yok, neden yazılır.
GERÇEKLEŞEN: 2022 net kârından son 12 aya, bugünkü TL ile. 2022, enflasyon muhasebesinin ilk kıyaslanabilir yılıdır.
Rakamlar KAP raporlarından; 2022 ve 2023 `config/kar_2022.json`'da sabittir (gecmis_kur, 28.12.2026 taraması). 2023 kârı iki
ayrı raporda tutmayan hissede gerçekleşen yazılmaz. Kıyas cümlesi başlangıç 2022 yerine 2022-23 ortalaması olunca değişiyorsa
"net değil" denir.
"""
from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

GECMIS = Path(__file__).resolve().parent.parent / "config" / "kar_2022.json"
SURE, SON_BUYUME = 10, 0.02
K_ALT, K_UST = 0.10, 0.15
FK_TAVAN = 50.0
TUTMA = 0.05            # 2023 kârı ve satışı iki raporda en çok bu kadar oynar (kârda payda en az satışın %1'i)
YAN_GELIR = 0.30        # kârın bu kadarı ana iş dışındansa uyarı (oranlar.TEK_SEFERLIK_ESIK ile aynı)
KAPSAM_DISI = {"GYO": "gayrimenkul ortaklığının kârı çoğunlukla değer artışıdır", "Holding": "holdingin fiyatını kârı değil, elindeki şirketler belirler"}
FINANS = {"Banka", "Sigorta", "Finansal kiralama/faktoring", "Aracı kurum", "Yatırım ortaklığı"}


def carpan(g: float, k: float, sure: int = SURE, s: float = SON_BUYUME, r: float | None = None) -> float:
    """g büyümesi olan şirketin hak ettiği F/K. r: yeni yatırımın reel getirisi (verilirse büyümenin yatırımı kârdan düşülür)."""
    a = (1 + g) / (1 + k)
    pay, pay_son = (1 - max(g, 0.0) / r, 1 - max(s, 0.0) / r) if r else (1.0, 1.0)
    return pay * sum(a ** t for t in range(1, sure + 1)) + pay_son * a ** sure * (1 + s) / (k - s)


def gereken(fk: float | None, k: float, sure: int = SURE, s: float = SON_BUYUME, r: float | None = None) -> float | None:
    """F/K'yı tam karşılayan yıllık reel büyüme. r ile çözüm yoksa None (büyüme o fiyatı hiç karşılamıyor)."""
    if not fk or fk <= 0:
        return None
    alt, ust = -0.95, 1.0
    if r:       # büyüme arttıkça dağıtılan pay azalır: değer bir tepeden sonra düşer, çözüm tepenin solunda
        ust = max((x / 500 for x in range(0, int(r * 500) + 1)), key=lambda g: carpan(g, k, sure, s, r))
    if carpan(ust, k, sure, s, r) < fk:
        return None
    for _ in range(60):
        orta = (alt + ust) / 2
        alt, ust = (orta, ust) if carpan(orta, k, sure, s, r) < fk else (alt, orta)
    return (alt + ust) / 2


# ---------------------------------------------------------------- gerçekleşen büyüme (KAP)

def _tasi(tufe, tms: bool, hedef: tuple[int, int], q: tuple[int, int]) -> float | None:
    """Bir yıllık tutarı hedef dönemin TL'sine çevirir. Enflasyon muhasebesi uygulayanda tutar raporun dönem sonu TL'sindedir;
    uygulamayanda yıla yayılmıştır, yılın ortası alınır."""
    if tms:
        return tufe(hedef, q)
    orta = lambda a: (a[0], a[1] - 2) if a[1] > 2 else (a[0] - 1, a[1] + 2)
    return tufe(orta(hedef), orta(q))


def gecmis_kur(o23: dict | None, o24: dict | None, tms: bool, tufe) -> dict | None:
    """2023 ve 2024 yıl sonu KAP özetlerinden (kap_bilanco.ozetle) sabit kayıt: 2022 ve 2023 kârı, satışı, 2023 raporunun TL'siyle
    (uygulamayanda kendi yılının TL'si). 2023 iki raporda tutmuyorsa durum 'tutmuyor'."""
    from src import kap_denetimi as kd

    if not o23 or not o24 or any(o["ay"] != 12 or not o.get("kum") or not o.get("kum0") for o in (o23, o24)):
        return None
    q23, q24 = kd._takvim(o23["bitis"]), kd._takvim(o24["bitis"])
    c = tufe(q24, q23) if tms else 1.0
    if q24 != (q23[0] + 1, q23[1]) or not c:
        return None
    a, b, a0 = o23["kum"], o24["kum0"], o23["kum0"]
    sa, sb = a.get("satis") or 0.0, (b.get("satis") or 0.0) / c
    kar = abs(a["net"] - b["net"] / c) <= TUTMA * max(abs(b["net"] / c), 0.01 * abs(sb), 1.0)
    satis = sb > 0 and abs(sa / sb - 1) <= TUTMA and (a0.get("satis") or 0) > 0
    return {"bitis": o23["bitis"], "net22": a0["net"], "net23": a["net"], "satis22": a0["satis"] if satis else None,
            "durum": "" if kar else "tutmuyor"}


@lru_cache(maxsize=1)
def gecmis_oku() -> dict:
    try:
        return json.loads(GECMIS.read_text(encoding="utf-8"))["hisse"]
    except (OSError, ValueError, KeyError):
        return {}


def _yillik(ilk: float | None, son: float | None, yil: float) -> float | None:
    return (son / ilk) ** (1 / yil) - 1 if ilk and son and ilk > 0 and son > 0 and yil > 0 else None


def gerceklesen(kod: str, k: dict | None, tufe, gecmis: dict | None = None) -> dict:
    """KAP raporlarından (hisse_dosyasi.kap_oku) son 12 ay ve 2022'ye göre yıllık reel büyüme.

    {net: son 12 ay net kâr, neden: gerçekleşen yoksa niye, kar, kar2: 2022-23 ortalamasından, satis, net22, net23}"""
    from src import bilanco_analisti as ba, borc_kaynagi as bk, kap_bilanco as kb, kap_denetimi as kd

    out = {"net": None, "neden": "", "kar": None, "kar2": None, "satis": None, "net22": None, "net23": None}
    son = (k or {}).get("son")
    if not son or son["bicim"] != kb.GENEL:
        return out | {"neden": "son rapor okunamadı"}
    tms, c = ba.endeksleme(k, kod)
    h = kd._takvim(son["bitis"])
    if tms and k.get("yil") and (model := tufe(h, kd._takvim(k["yil"]["bitis"]))) and not (c and abs(c / model - 1) < 0.03):
        c = model       # yıl sonu özkaynağı sonradan değişmiş (LOGO): oran TÜFE'yi göstermiyor (kap_denetimi._yil_carpani ile aynı)
    al = lambda ad: bk._on_iki_ay(k, c, lambda o, d: ((o or {}).get(d) or {}).get(ad))
    out["net"] = net = al("net")
    g = (gecmis_oku() if gecmis is None else gecmis).get(kod)
    if not g:
        return out | {"neden": "2022 raporu yok"}
    if g["durum"]:
        return out | {"neden": "2023 kârı iki yılın raporunda tutmuyor, eski yıllarla kıyaslanmadı"}
    q = kd._takvim(g["bitis"])
    c22, c23 = _tasi(tufe, tms, h, q if tms else (q[0] - 1, q[1])), _tasi(tufe, tms, h, q)
    if net is None or not c22 or not c23:
        return out | {"neden": "son 12 ay kârı ya da enflasyon verisi eksik"}
    a = date.fromisoformat(g["bitis"])
    yil = (date.fromisoformat(son["bitis"]) - a).days / 365.25 + 1
    out |= {"net22": g["net22"] * c22, "net23": g["net23"] * c23}
    out["satis"] = _yillik((g["satis22"] or 0) * c22, al("satis"), yil)
    if out["net22"] <= 0:
        return out | {"neden": "şirket 2022'de zarardaydı"}
    out["kar"] = _yillik(out["net22"], net, yil)
    out["kar2"] = _yillik((out["net22"] + out["net23"]) / 2, net, yil - 0.5)
    return out


# ---------------------------------------------------------------- hisse sayfası

HIZLI, YAVAS, YAKIN, DEGISKEN, YOK = "hızlı", "yavaş", "yakın", "değişken", "yok"


def _sinif(alt: float, ust: float, g: float | None) -> str | None:
    return None if g is None else HIZLI if alt > g else YAVAS if ust < g else YAKIN


def _sayi(r, ad: str) -> float | None:
    try:
        v = float(r.get(ad))
    except (TypeError, ValueError, AttributeError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def hesapla(satir, fiyat: float | None, sektor: str | None, ger: dict | None) -> dict:
    """{neden} (sayı yok) ya da {alt, ust, sinif, yan, ger}. satir: evren satırı (kendi oranlarımız), ger: gerceklesen()."""
    from src import fiyat_olcek, kap_denetimi as kd

    sektor = sektor or (satir.get("sektor") if satir is not None and isinstance(satir.get("sektor"), str) else None)
    if sektor in FINANS:
        return {"neden": "finans şirketinin kârı bu hesaba uymuyor"}
    if sektor in KAPSAM_DISI:
        return {"neden": KAPSAM_DISI[sektor]}
    if satir is None or satir.get("oran_kaynak") != "hesap" or not kd.kullanilir_mi(satir.get("veri_durumu")):
        return {"neden": "son 12 ay kârı doğrulanamadı"}
    fk, net, pay = _sayi(satir, "fk"), _sayi(satir, "net_soy"), _sayi(satir, "tek_seferlik_pay")
    if net is None or fk is None:
        return {"neden": "son 12 ayın kârı kurulamadı (yeni halka açılan şirkette eski raporlar eksik)"}
    if net <= 0 or fk <= 0:
        return {"neden": "şirket son 12 ayda zararda, büyüyecek kâr yok"}
    if pay is not None and pay >= 1:
        return {"neden": "yatırım gelirleri çıkınca son 12 ayda kâr kalmıyor"}
    fk *= fiyat_olcek.olcekler(satir, fiyat)[0]
    if fk > FK_TAVAN:
        return {"neden": "son 12 ayın kârı fiyata göre sıfıra yakın"}
    alt, ust = gereken(fk, K_ALT), gereken(fk, K_UST)
    g = dict(ger or {"neden": "KAP raporları okunamadı", "kar": None})
    # Oranlar sabah, KAP dosyası gün içinde yenilenir: yeni bilanço gününde ikisi ayrı döneme bakar. Pay grubunda kaynak kârın payını yazar.
    if g.get("kar") is not None and str(satir.name) not in kd.PAY_GRUBU and abs(g["net"] / net - 1) > 0.05:
        g |= {"kar": None, "satis": None, "neden": "yeni bilanço henüz oranlara işlenmedi"}
    a, b = _sinif(alt, ust, g["kar"]), _sinif(alt, ust, g.get("kar2"))
    return {"neden": "", "alt": alt, "ust": ust, "ger": g, "yan": pay if pay is not None and pay >= YAN_GELIR else None,
            "sinif": YOK if a is None else a if a == b or a == YAKIN else DEGISKEN}


def yargi(s: dict) -> tuple[str, str]:
    """(tek cümle, renk). Yeşil yok: düşük beklenti alım sinyali değildir."""
    g, sinif = s["ger"]["kar"], s["sinif"]
    if sinif == HIZLI:
        return ("Fiyat, şirketin geçmişte yaptığından hızlı büyüme istiyor." if g >= 0 else
                "Kâr 2022'den beri küçüldü, fiyat ise büyüme istiyor." if s["alt"] >= 0 else
                "Fiyat, kârdaki düşüşün en azından yavaşlamasını istiyor."), "uyarirenk"
    if sinif == YAVAS:
        return ("Fiyat, şirketin geçmişte yaptığından yavaş büyümeyle yetiniyor." if s["ust"] >= 0 else
                "Fiyat kârın küçüleceğini varsayıyor, şirket ise geçmişte büyüdü." if g >= 0 else
                "Fiyat, kârın geçmiştekinden hızlı küçüleceğini varsayıyor."), ""
    if sinif == YAKIN:
        return "Fiyatın istediği, şirketin geçmişte yaptığına yakın.", ""
    if sinif == DEGISKEN:
        return "Geçmişle kıyas net değil: sonuç başlangıç yılına göre değişiyor.", "sonuk"
    return f"Geçmişle kıyas yok: {s['ger']['neden']}.", "sonuk"


def yuzde(v: float) -> str:
    n = round(abs(v) * 100)
    return "%0" if not n else f"{'−' if v < 0 else '+'}\u2060%{n}"      # işaret satır sonunda kalmasın


def yazi(s: dict) -> dict:
    """{yargi, renk, ek, satirlar: [[ad, değer]], notlar} hisse sayfası için; hesap yok."""
    from src import bilanco_analisti as ba

    g, (cumle, renk) = s["ger"], yargi(s)
    aralik = yuzde(s["alt"]) if yuzde(s["alt"]) == yuzde(s["ust"]) else f"{yuzde(s['alt'])} ile {yuzde(s['ust'])} arası"
    satirlar = [["Fiyatın istediği, en az", aralik]]
    if g["kar"] is not None:
        satirlar.append(["Kârın 2022'den beri yaptığı", yuzde(g["kar"])])
    if g.get("satis") is not None:
        satirlar.append(["Satışların 2022'den beri yaptığı", yuzde(g["satis"])])
    notlar, ek = [], ""
    if s["alt"] >= 0.005:
        ek = (f"{'Yine de kârın' if s['sinif'] == YAVAS else 'Kârın'} 10 yılda, enflasyon düşülünce, en az "
              f"{ba.kat((1 + s['alt']) ** SURE)} katına çıkması gerekiyor.")
    if g["kar"] is not None:
        kar = lambda v: ba.tl_kisa(v) if v >= 0 else f"{ba.tl_kisa(-v)} zarar"
        notlar.append(f"Bugünkü TL ile net kâr: 2022'de {kar(g['net22'])}, 2023'te {kar(g['net23'])}, son 12 ayda {kar(g['net'])}.")
    if s["yan"]:
        notlar.append(f"Kârın {ba.yuzde(min(s['yan'], 1))} kadarı ana iş dışından geliyor; tekrarlanmazsa gereken büyüme daha yüksektir.")
    return {"yargi": cumle, "renk": renk, "ek": ek, "satirlar": satirlar, "notlar": notlar}


UYARI = "Yalnız bilgi: puana girmez, alım sinyali olarak denenmedi."
ACIKLAMA = (
    "**Fiyatın istediği:** bugünkü fiyat doğru sayılır ve şirketin kârı 10 yıl boyunca enflasyonun üstünde yılda ne kadar büyürse bu "
    "fiyatın karşılanacağı hesaplanır. Yatırımcının enflasyonun üstünde yılda %10 beklemesi alt ucu, %15 beklemesi üst ucu verir. 10 "
    "yıldan sonra büyüme %2 sayılır.",
    "**Neden \"en az\":** kârın hepsi ortağa kalıyor sayılır. Büyümek için kârını yatırıma ayıran şirkette gereken büyüme daha yüksektir.",
    "**Eksi değer:** kârı her yıl o kadar küçülse bile fiyat karşılanır. Ucuz olduğunu tek başına göstermez: piyasa kârın düşmesini "
    "bekliyor olabilir.",
    "**Şirketin yaptığı:** 2022 yılından son 12 aya, enflasyon düşülerek. 2021 ve öncesi enflasyon muhasebesinden önce olduğu için "
    "kıyaslanamaz. Kâr yıldan yıla çok oynar: başlangıç yılı değişince sonuç değişiyorsa kıyas yapılmaz.",
    "**Adil değerden farkı:** adil değer hisseyi benzer şirketlerle ve kendi geçmiş oranıyla kıyaslar, bu bölüm fiyatı şirketin kendi "
    "büyümesiyle. İkisi farklı söyleyebilir.",
)
