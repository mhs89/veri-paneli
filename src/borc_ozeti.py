"""Borç bölümünün başındaki kısa durum özeti: düzey, gidiş, ne olursa iyiye gider, ne olursa riske girer (28.12.2026).

Mustafa: "Buna bir durum değerlemesi mi yapsaydık bu kadar yazıya", "bir özet durumu işler kötü gidiyor, borçları alırsa iyiye
gider vs riske giriyor minvalinde orda yazanları özetleyen". Kurallarla yazılır, yapay zeka yok; koşuldur, tahmin değil.
Puana, listelere, sepete girmez.

Eşikler hisselerin dağılımına bakılmadan önce yazıldı. Üç ölçü, her biri 0 iyi, 1 orta, 2 kötü:
  yük    Bilanço'daki borç yükü düzeyi aynen (net borç/FAVÖK 1,5 ve 3; holding ve GYO'da net borç/özkaynak); FAVÖK eksiyse kötü
  vade   (kasa + son 12 ayda işten kazandığı) / bir yılda ödeyeceği borç: 1 ve üstü iyi, 0,5 altı kötü
  faiz   son 12 ay FAVÖK / kasadan çıkan net faiz: 3 ve üstü iyi, 1,5 altı kötü; rapor ödenen faizi yazmıyorsa ve FAVÖK'ün
         uygun ölçü olmadığı holding ve GYO'da ölçü yok
Riskli: özkaynak eksi, ya da üç ölçüden en az ikisi kötü. Rahat: net nakitte, ya da yük ve vade iyi, faiz kötü değil.
Kalanı İzlenmeli. Yük ya da vade hesaplanamıyorsa ve öteki veriler Riskli demeye yetmiyorsa düzey yazılmaz.
"""
from __future__ import annotations

from src import bilanco_analisti as ba

VADE_IYI, VADE_KOTU = 1.0, 0.5
FAIZ_IYI, FAIZ_KOTU = 3.0, 1.5
DOVIZ_YUKSEK = 0.50      # dövizli borcun payı: üstünde kur artışı risk cümlesi olabilir
KALEM_PAY = 0.25         # borcu büyüten kalem, nakit çıkışlarının bu payından küçükse "iyiye gider" cümlesine girmez

RAHAT, IZLE, RISKLI = "Rahat", "İzlenmeli", "Riskli"
IYI_YON, KOTU_YON = ("artti", "kara_gecti", "zarar_kuculdu"), ("dustu", "zarara_dondu", "zarar_buyudu")
ANA_IS = {"artti": "ana iş kârı artıyor", "dustu": "ana iş kârı düşüyor", "ayni": "ana iş kârı pek değişmiyor",
          "kara_gecti": "ana işi zarardan kâra geçti", "zarara_dondu": "ana işi zarara döndü",
          "zarar_kuculdu": "ana iş zararı küçülüyor", "zarar_buyudu": "ana iş zararı büyüyor"}


def _kademe(v: float | None, iyi: float, kotu: float) -> int | None:
    return None if v is None else 0 if v >= iyi else 2 if v < kotu else 1


def duzey(yuk: int | None, vade: int | None, faiz: int | None, net_nakit: bool = False, eksi: bool = False) -> str | None:
    if eksi or [yuk, vade, faiz].count(2) >= 2:
        return RISKLI
    if net_nakit:
        return RAHAT
    if yuk is None or vade is None:
        return None
    return RAHAT if yuk == vade == 0 and faiz != 2 else IZLE


def yuk_yonu(o: dict, b: float, b0: float | None) -> int | None:
    """1 borç yükü artıyor, -1 azalıyor, 0 değişmiyor. Bilanço'daki borç/FAVÖK yönüyle aynı sınır."""
    if o.get("borc_favok") is not None:
        f0 = o.get("borc_favok0")
        d = None if f0 is None else o["borc_favok"] - f0
        return None if d is None else 1 if d > ba.BORC_YON else -1 if d < -ba.BORC_YON else 0
    if o.get("borc_ozkaynak") is not None and b0 is not None:
        d = b - b0
        return 0 if abs(d) < ba.YATAY * max(abs(b), abs(b0)) else 1 if d > 0 else -1
    return None


def _bas_cumle(d: str, yon: int | None, ana: str) -> str:
    if yon == -1 and ana not in KOTU_YON:
        return {RISKLI: "Riskli ama toparlıyor", IZLE: "İzlenmeli ama toparlıyor", RAHAT: RAHAT}[d]
    if yon == 1 and ana not in IYI_YON:
        return {RISKLI: "Riskli ve kötüleşiyor", IZLE: "İzlenmeli, kötüleşiyor", RAHAT: "Rahat ama zayıflıyor"}[d]
    return d


def _iyi(g: dict) -> str | None:
    """Borcu en çok büyüten nakit kalemine bağlı koşul; belirgin kalem yoksa None."""
    t = g["t"]
    if not t:
        return None
    cikis = {x: -t[x] for x in ("is", "sermaye", "yatirim", "faiz", "ortak", "diger_yatirim") if t[x] < 0}
    top = sum(cikis.values())
    for x in sorted(cikis, key=cikis.get, reverse=True):
        if cikis[x] < KALEM_PAY * top:
            break
        if x == "is":
            return f"ana işi nakit kazanmaya başlarsa; {g['ilk']} beri {ba.tl(cikis[x])} nakit kaybetti"
        if x == "sermaye":
            if g["satis_mi"] and g["alacak"] > 0:
                return f"{ba.tl(g['alacak'])} alacağını tahsil ederse"
            if "stok" in g["sermaye_adi"] and g["stok"] > 0:
                return f"{ba.tl(g['stok'])} stokunu satıp paraya çevirirse"
        if x == "yatirim" and g["yatirim"]:
            return f"yatırımı kazanca dönüşürse; {g['yatirim'][0]} {ba.tl(g['yatirim'][1])} harcadı"
        if x == "faiz" and g["net_faiz"]:
            return f"faiz yükü hafiflerse; son 12 ayda net {ba.tl(g['net_faiz'])} faiz ödedi"
    return None


def _risk(g: dict, yuk: int | None, vade: int | None, faiz: int | None) -> str | None:
    o = g["olculer"]
    vadeli = f"bir yılda ödeyeceği {ba.tl(g['kisa'])} borcu yenileyemezse; kasada {ba.tl(g['kasa'])} var" if g["brut"] > 0 and g["kisa"] > 0 else None
    if vade == 2 and vadeli:
        return vadeli
    if g["favok"] is not None and g["favok"] <= 0:
        return "ana işi kazanca geçmeden borçlanmayı sürdürürse"
    if faiz == 2:
        return f"kazancı {'artmazsa' if g['faiz_kat'] < 1 else 'düşerse'}; FAVÖK'ü ödediği net faizin yalnız {ba.kat(g['faiz_kat'])} katı"
    if yuk == 2:
        return (f"FAVÖK'ü düşerse; net borcu zaten FAVÖK'ün {ba.kat(o['borc_favok'])} katı" if o.get("borc_favok") is not None else
                f"varlıkları değer kaybederse; net borcu özkaynağının {ba.yuzde(o['borc_ozkaynak'])} kadarı"
                if o.get("borc_ozkaynak") is not None else None)
    if vade == 1 and vadeli:
        return vadeli
    if (g["doviz_pay"] or 0) >= DOVIZ_YUKSEK:
        return f"TL hızla değer kaybederse; borcunun {ba.yuzde(g['doviz_pay'])} kadarı döviz"
    if faiz == 1:
        return f"kazancı düşerse; FAVÖK'ü ödediği net faizin {ba.kat(g['faiz_kat'])} katı"
    if g["eksi"]:
        return "zarar ederse; özkaynağı zaten eksi"
    return f"kazancı düşerse; net borcu FAVÖK'ün {ba.kat(o['borc_favok'])} katı" if yuk == 1 and o.get("borc_favok") is not None else None


def ozet(g: dict) -> dict:
    """{duzey, bas, gidis, iyi, risk, olcu}. g: borc_kaynagi'nın topladığı ham ölçüler."""
    o, b = g["olculer"], g["net_borc"]
    net_nakit = b <= 0
    yuk = 0 if net_nakit else {"iyi": 0, "orta": 1, "zayif": 2}.get(g["yuk_durum"])
    kaynak = None if g["is12"] is None else g["kasa"] + g["is12"]
    vade = (0 if g["kisa"] <= 0 or g["kasa"] >= g["kisa"] else _kademe(None if kaynak is None else kaynak / g["kisa"], VADE_IYI, VADE_KOTU))
    if o.get("borc_ozkaynak") is not None or g["favoksuz"]:
        g = g | {"favok": None}
    faiz = (None if g["net_faiz"] is None or g["favok"] is None else 0 if g["net_faiz"] <= 0 else
            _kademe(g["favok"] / g["net_faiz"], FAIZ_IYI, FAIZ_KOTU))
    g = g | {"faiz_kat": g["favok"] / g["net_faiz"] if faiz is not None and g["net_faiz"] > 0 else None}
    d = duzey(yuk, vade, faiz, net_nakit, g["eksi"])
    ana = o.get("ana_is_yon") or "bilinmiyor"
    yon = None if net_nakit else yuk_yonu(o, b, g["net_borc0"])
    parca = ["özkaynağı eksi"] if g["eksi"] else []
    parca += [ANA_IS[ana]] if ana in ANA_IS else []
    if net_nakit:
        parca.append("nakdi borcundan fazla")
    elif g["favok"] is not None and g["favok"] <= 0:
        parca.append("FAVÖK'ü eksi")
    elif yon is not None:
        parca.append(("borç yükü" if o.get("borc_favok") is not None else "net borcu") + {1: " artıyor", -1: " azalıyor", 0: " pek değişmiyor"}[yon])
    zit = (ana in IYI_YON and yon == 1) or (ana in KOTU_YON and (yon == -1 or net_nakit))      # biri iyiye biri kötüye: "ama"
    gidis = ", ".join(parca[:-1]) + (" ama " if zit else " ve ") + parca[-1] if len(parca) > 1 else "".join(parca)
    out = {"duzey": d, "gidis": ba._bas(gidis) + "." if parca else "", "iyi": None, "risk": None,
           "olcu": {"yuk": yuk, "vade": vade, "faiz": faiz}}
    if d is None:
        eksik = "borç yükü" if yuk is None else "bir yılda ödeyeceğini karşılama gücü"
        return out | {"bas": "Düzey yazılmadı", "gidis": f"Raporlardan {eksik} hesaplanamıyor. {out['gidis']}".strip()}
    if d != RAHAT:
        out["iyi"] = _iyi(g)
        out["risk"] = _risk(g, yuk, vade, faiz)
    return out | {"bas": _bas_cumle(d, yon, ana)}


def celisir(g: dict, o: dict | None) -> bool:
    """"Neden alınır" maddesi borç bölümünün söylediğinin tersini mi diyor? (daha eski kaynaktan gelen maddeler olabiliyor)"""
    if not o:
        return False
    kotu = {x for x, v in o["olcu"].items() if v == 2}
    return (g["konu"] == "borc" and o["duzey"] == RISKLI and "azalıyor" not in g["kisa"]
            or g["konu"] == "likidite" and "vade" in kotu or g["konu"] == "finansman" and "faiz" in kotu)
