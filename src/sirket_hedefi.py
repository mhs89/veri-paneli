"""Şirket sözünü tuttu mu? (28.12.2026): şirketin KAP'ta kendi açıkladığı yıllık hedef, yıl içindeki değişiklikler, gerçekleşen.

Yalnız bilgi (hisse sayfası): puanı, listeleri, sepeti etkilemez; hedefini tutanın hissesi daha çok kazanır denmez, ölçülmedi.
Hedefler serbest metin, tablo ya da resim olarak yayımlanıyor ve tabanları farklı (enflasyon muhasebesi, para birimi, kapsam):
otomatik okunursa yanlış eşleşir. Bu yüzden rakamlar elle okunup `config/sirket_hedefi.yaml`'a KAP bildirim numarasıyla yazılır,
gerçekleşen yalnız AYNI tabanda bulunursa yazılır. Günlük iş (`python -m src.sirket_hedefi`) yalnız yeni bildirimi bulur;
sayfada şirketin kendi cümlesi aynen görünür, hüküm verilmez.

Hüküm kuralı (28.12.2026; tablo doldurulmadan yazıldı, ama birkaç şirketin gerçekleşeni o sırada okunmuştu, kör sınav değildir):
- Kıyas şirketin o yıl için İLK açıkladığı hedefle yapılır; yıl içinde düşürülen hedefi tutturmak "tuttu" sayılmaz.
- Rakamlı aralıkta alt ucun altı "geride kaldı", üst ucun üstü "aştı", arası "tuttu". Pay: gerçekleşenin yazıldığı hanenin yarısı.
- "Yaklaşık X" = X'in %5 altı ve üstü; %5-10 arası sapmada hüküm yok ("sınırda").
- Sözle verilen aralıklar (KELIME) dar ve geniş okunur: darın içindeyse tuttu, genişin dışındaysa geride/aştı, arası sınırda.
- Yalnız yönü belli kalemler alınır (satış, hacim, kâr, marj, özkaynak kârlılığı); yatırım harcaması ve gider alınmaz.
- Şirket hükmü en az iki sonuçla verilir: hiçbiri geride değilse "Sözünü tuttu", yarıdan çoğu gerideyse "Sık sık geride kaldı",
  arası "Karışık". Sonucu bulunamayan ama yıl içinde düşürülmüş bir hedef varsa "Sözünü tuttu" denmez, "Karışık" denir.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
KAYIT = KOK / "config" / "sirket_hedefi.yaml"        # elle doğrulanmış hedef ve gerçekleşenler
DOSYA = KOK / "data" / "sirket_hedefi.json"          # gizli depo: KAYIT'tan sonra çıkan bildirimler (borc_yatirim.yml)
URL = "https://www.kap.org.tr/tr/Bildirim/{no}"
KONU = "Geleceğe Dönük Değerlendirmeler"
TUTTU, ASTI, GERIDE, SINIRDA = "tuttu", "aştı", "geride", "sınırda"
RENK = {TUTTU: "artis", ASTI: "artis", GERIDE: "dusus", SINIRDA: "sonuk"}

_TEK = {"düşük": (1, 3), "düşük-orta": (1, 6), "orta": (4, 6), "orta-yüksek": (4, 9), "yüksek": (7, 9)}
KELIME: dict[str, tuple[float, float, float, float]] = {"yatay": (-1, 1, -3, 3)}      # dar alt, dar üst, geniş alt, geniş üst
for _ad, (_a, _u) in _TEK.items():
    KELIME[f"{_ad} tek haneli"] = (_a, _u, _a - 1, _u + 1)
    for _on, _onad in ((10, "onlu"), (20, "yirmili"), (30, "otuzlu"), (40, "kırklı")):
        KELIME[f"{_ad} {_onad}"] = (_on + _a - 1, _on + _u, _on + _a - 2, _on + _u + 1)
for _ad in list(KELIME):
    if _ad.endswith("tek haneli"):
        a, u, ga, gu = KELIME[_ad]
        KELIME[f"{_ad} daralma"] = (-u, -a, -gu, -ga)


def sinir(h: dict) -> tuple[float | None, float | None, float | None, float | None]:
    """Hedefin (dar alt, dar üst, geniş alt, geniş üst) sınırı. h: {alt, ust} ya da {yaklasik} ya da {kelime} ya da {kelime: [a, b]}."""
    if "kelime" in h:
        k = h["kelime"] if isinstance(h["kelime"], list) else [h["kelime"]]
        s = [KELIME[x] for x in k]
        return min(x[0] for x in s), max(x[1] for x in s), min(x[2] for x in s), max(x[3] for x in s)
    if "yaklasik" in h:
        y = h["yaklasik"]
        return y * .95, y * 1.05, y * .9, y * 1.1
    a, u = h.get("alt"), h.get("ust")
    return a, u, a, u


def _pay(v) -> float:
    """Yazıldığı hanenin yarısı: 7.4 ve 6.0 -> 0,05; 604 -> 0,5 (kayıtta 6.0 bir basamaklı, 6 tam sayı demek)."""
    return 0.5 if isinstance(v, int) else 0.5 * 10 ** -len(str(float(v)).split(".")[1])


def hukum(h: dict, v: float) -> str:
    """Gerçekleşen v, hedef h'ye göre: tuttu | aştı | geride | sınırda."""
    a, u, ga, gu = sinir(h)
    p = _pay(v) + 1e-9
    if a is not None and v < a - p:
        return GERIDE if v < ga - p else SINIRDA
    if u is not None and v > u + p:
        return ASTI if v > gu + p else SINIRDA
    return TUTTU


def _orta(h: dict) -> tuple[float | None, float | None]:
    a, u, _, _ = sinir(h)
    return a, u


def yon(once: dict, sonra: dict) -> int:
    """Hedef yıl içinde nasıl değişti: 1 yükseldi, -1 düştü, 0 aynı ya da belirsiz (bir uç yukarı, öteki aşağı)."""
    (a0, u0), (a1, u1) = _orta(once), _orta(sonra)
    f = [0 if x is None or y is None else (y > x + 1e-9) - (y < x - 1e-9) for x, y in ((a0, a1), (u0, u1))]
    if (u0 is None) != (u1 is None) and f[0] == 0:
        return 0
    return 1 if max(f) > 0 and min(f) >= 0 else -1 if min(f) < 0 and max(f) <= 0 else 0


# ---------------------------------------------------------------- kayıt

def oku(yol: Path = KAYIT) -> dict:
    import yaml
    try:
        d = yaml.safe_load(yol.read_text(encoding="utf-8")) or {}
    except OSError:
        return {}
    return {"tarih": str(d.get("tarih") or ""), "hisse": d.get("hisse") or {}}


def yeniler(yol: Path = DOSYA) -> dict:
    """Günlük işin bulduğu, elle işlenmemiş bildirimler: {tarih, kayit: {kod: [{no, tarih, cumleler}]}}."""
    try:
        d = json.loads(yol.read_text(encoding="utf-8"))
        return d if isinstance(d.get("kayit"), dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def satis_buyumesi(rapor: dict | None, bitis: str) -> tuple[float, int] | None:
    """KAP raporundan konsolide satışın geçen yılın aynı dönemine göre değişimi (%): (değer, ay). Rapor iki dönemi aynı satın alma
    gücüyle verir. Yalnız bitis ile biten yılın raporuysa."""
    if not rapor:
        return None
    k, k0 = rapor.get("kum") or {}, rapor.get("kum0") or {}
    if not k.get("satis") or not k0.get("satis") or k0["satis"] <= 0:
        return None
    b, son = date.fromisoformat(bitis), date.fromisoformat(rapor["bitis"])
    kalan = (b.year - son.year) * 12 + b.month - son.month
    if not 0 <= kalan < 12 or rapor["ay"] != 12 - kalan:
        return None
    return round((k["satis"] / k0["satis"] - 1) * 100, 1), rapor["ay"]


def hesapla(kod: str, kayit: dict, yeni: dict | None = None, dosya: dict | None = None, bugun: date | None = None) -> dict | None:
    """{gecmis: [...], simdi: [...], yeni: [...]} ya da None (şirketin kayıtlı hedefi yok: sayfada hiç yer tutmaz).

    dosya: KAP rapor dosyası (kap_bilanco.topla); `oto: satis` kalemlerde bu yılın gidişi ve yıl sonu gerçekleşeni oradan gelir."""
    satirlar = (kayit.get("hisse") or {}).get(kod) or []
    yeni_l = [x for x in ((yeni or {}).get("kayit") or {}).get(kod, []) if x["tarih"] > (kayit.get("tarih") or "")]
    if not satirlar and not yeni_l:
        return None
    gecmis, simdi = [], []
    for x in satirlar:
        bitis = str(x.get("bitis") or f"{x['yil']}-12-31")
        h = x["hedef"]
        o = {"yil": x["yil"], "kalem": x["kalem"], "taban": x.get("taban") or "", "ilk": h[0], "son": h[-1], "adim": h,
             "yon": yon(h[0], h[-1]) if len(h) > 1 else 0, "sonuc": x.get("sonuc"), "gidis": None, "hukum": None}
        if x.get("oto") == "satis" and not o["sonuc"]:
            for r in ((dosya or {}).get("son"), (dosya or {}).get("yil")):
                if s := satis_buyumesi(r, bitis):
                    if s[1] == 12:
                        o["sonuc"] = {"deger": s[0], "kap": None}
                    else:
                        o["gidis"] = s
                    break
        if o["sonuc"] and o["sonuc"].get("deger") is not None and not x.get("kiyassiz"):
            o["hukum"] = hukum(h[0], o["sonuc"]["deger"])
        (gecmis if o["sonuc"] else simdi).append(o)
    if bugun is not None:      # yılı çoktan bitmiş ama gerçekleşeni bulunamamış hedef "bu yıl" gibi görünmez
        simdi = [o for o in simdi if o["yil"] >= bugun.year - 1]
    return {"gecmis": sorted(gecmis, key=lambda o: -o["yil"]), "simdi": sorted(simdi, key=lambda o: -o["yil"]), "yeni": yeni_l[:2]}


# ---------------------------------------------------------------- ekran metni (hesap yok)

def tr(v: float, basamak: int | None = None) -> str:
    s = f"{v:,.{basamak}f}" if basamak is not None else f"{v:,}"
    s = s.replace(",", "_").replace(".", ",").replace("_", ".")
    return "−" + s[1:] if s.startswith("-") else s


def _kucuk(s: str) -> str:
    """Cümle içinde kalem adı: baş harfi küçülür, FAVÖK olduğu gibi kalır."""
    s = s.split(" (")[0]
    return s if s[:2].isupper() else {"İ": "i", "I": "ı"}.get(s[0], s[0].lower()) + s[1:]


def _yillar(o: list[dict]) -> str:
    y = sorted({x["yil"] for x in o})
    return str(y[0]) if len(y) == 1 else " ve ".join([", ".join(map(str, y[:-1])), str(y[-1])])


def _ek(n: int) -> str:
    """Sayıya iyelik eki: 1'i 2'si 3'ü 4'ü 5'i 6'sı 7'si 8'i 9'u 10'u."""
    return f"{n}'" + {0: "u", 1: "i", 2: "si", 3: "ü", 4: "ü", 5: "i", 6: "sı", 7: "si", 8: "i", 9: "u"}[n % 10]


def _degisim(simdi: list[dict]) -> str:
    """Bu yılın hedefi yıl içinde değiştiyse tek cümle; düşen varsa yalnız düşen söylenir."""
    simdi = [x for x in simdi if x["yil"] == simdi[0]["yil"]]
    for yon_, fiil in ((-1, "düşürdü"), (1, "yükseltti")):
        o = [x for x in simdi if x["yon"] == yon_]
        if o:
            ne = "hedefini" if len(o) == len(simdi) else f"{_kucuk(o[0]['kalem'])} hedefini" if len(o) == 1 else f"için {len(simdi)} hedefinden {len(o)}'sini"      # yılda en çok 3 kalem: 2'sini
            return f" {simdi[0]['yil']} {ne} yıl içinde {fiil}."
    return ""


def yargi(s: dict) -> tuple[str, str, str]:
    """(kısa hüküm, renk, tek cümle)."""
    g = [o for o in s["gecmis"] if o["hukum"] in (TUTTU, ASTI, GERIDE)]
    say = {h: sum(o["hukum"] == h for o in g) for h in (TUTTU, ASTI, GERIDE)}
    ek = _degisim(s["simdi"])
    if len(g) < 2:
        if not s["simdi"] and not g:
            return ("", "", "")
        tek = (f"{g[0]['yil']} için kıyaslanabilen tek hedefi var." if g else "Geçmiş hedefleri aynı ölçüyle kıyaslanamadı."
               if s["gecmis"] else "Kıyaslanacak geçmiş yıl hedefi bulunamadı.")
        return "Hüküm için erken.", "sonuk", (tek + ek).strip()
    parca = [f"{_ek(say[h])} {fiil}" for h, fiil in ((TUTTU, "tuttu"), (ASTI, "aşıldı"), (GERIDE, "geride kaldı")) if say[h]]
    kac = f"{_yillar(g)} için ilk açıkladığı {len(g)} hedefin"
    if len(parca) == 1:
        tek_h = next(h for h in say if say[h])
        cumle = f"{kac} " + {TUTTU: "hepsi tuttu", ASTI: "hepsi aşıldı", GERIDE: "hepsinde geride kaldı"}[tek_h] + "."
    else:
        cumle = f"{kac} " + ", ".join(parca) + "."
    inen = [o for o in s["gecmis"] if o["hukum"] is None and o["yon"] < 0 and o["sonuc"].get("deger") is None]
    if inen:
        cumle += f" {inen[0]['yil']} {_kucuk(inen[0]['kalem'])} hedefini yıl içinde düşürdü, sonucu bulunamadı."
    if not say[GERIDE] and not inen:
        ad, renk = "Sözünü tuttu.", "artis"
    elif say[GERIDE] * 2 > len(g):
        ad, renk = "Sık sık geride kaldı.", "dusus"
    else:
        ad, renk = "Karışık.", "uyarirenk"
    return ad, renk, cumle + ek


def yazi(s: dict) -> dict:
    """{yargi, renk, ek, simdi: [[kalem, ilk, son, renk]], gidis: [cümle], gecmis: [[yıl kalem, hedef, gerçekleşen, renk, sözcük]], notlar, kaynak}"""
    ad, renk, ek = yargi(s)
    simdi, gidis = [], []
    for o in s["simdi"]:
        son = "değişmedi" if len(o["adim"]) == 1 or o["son"]["yazi"] == o["ilk"]["yazi"] else o["son"]["yazi"]
        ad_ = o["kalem"] if o["yil"] == s["simdi"][0]["yil"] else f"{o['kalem']}, {o['yil']}"     # yıl dönümü: iki yılın hedefi karışmasın
        simdi.append([ad_, o["ilk"]["yazi"], son, {1: "artis", -1: "dusus"}.get(o["yon"], "sonuk" if son == "değişmedi" else "")])
        if o["gidis"]:
            v, ay = o["gidis"]
            gidis.append(f"İlk {ay} ayda {_kucuk(o['kalem'])}: {'−' if v < 0 else '+'}%{tr(abs(v), 1)}.")
    gecmis = []
    for o in s["gecmis"]:
        r = o["sonuc"]
        yaz = r.get("yazi") or ("−" if r["deger"] < 0 else "") + f"%{tr(abs(r['deger']))}"
        hedef = o["ilk"]["yazi"] + (f"<br><small>sonra {o['son']['yazi']}</small>" if o["yon"] else "")
        gecmis.append([str(o["yil"]), o["kalem"], hedef, yaz, RENK.get(o["hukum"], ""), o["hukum"] or ""])
    taban = list(dict.fromkeys(o["taban"] for o in [*s["simdi"], *s["gecmis"]] if o["taban"]))
    nolar = [h["kap"] for o in [*s["simdi"], *s["gecmis"]] for h in o["adim"]] + [o["sonuc"]["kap"] for o in s["gecmis"] if o["sonuc"].get("kap")]
    return {"yargi": ad, "renk": renk, "ek": ek, "simdi": simdi, "gidis": gidis, "gecmis": gecmis, "taban": taban,
            "kaynak": sorted({int(n) for n in nolar}, reverse=True), "yil": s["simdi"][0]["yil"] if s["simdi"] else None}


UYARI = "Yalnız bilgi: puana girmez. Hedefini tutan şirketin hissesi daha çok kazanır denemez, ölçülmedi."
ACIKLAMA = (
    "**Hedef:** şirketin kendisinin KAP'ta açıkladığı rakam ya da aralık. Kurum tahmini ve haber kullanılmaz.",
    "**Kıyas ilk hedefle yapılır.** Şirket hedefini yıl içinde düşürdüyse düşürülmüş hedefi tutturması \"tuttu\" sayılmaz; son hedef "
    "altında küçük yazar.",
    "**Gerçekleşen** ancak aynı ölçüyle bulunduysa yazar: aynı para birimi, enflasyon muhasebesi aynı, kapsam aynı. FAVÖK şirketin kendi "
    "tanımıyla alınır; bu sayfadaki öteki FAVÖK rakamlarından farklı olabilir.",
    "**Sözle verilen hedefler:** düşük tek haneli %1-3, orta %4-6, yüksek %7-9, yatay −%1 ile +%1 arası okunur. Sonuç sınıra çok yakınsa "
    "\"sınırda\" yazar ve sayıma girmez. \"Yaklaşık\" denen rakamda %5'e kadar sapma tuttu sayılır.",
    "**Alınmayanlar:** yatırım harcaması ve gider hedefleri (yüksek mi düşük mü iyi, belli değil), yalnız şirketin sitesinde duran sunumlar.",
)


# ---------------------------------------------------------------- günlük iş

_SAYILI = re.compile(r"%|haneli|baz puan|milyar|milyon|yatay|paralel|\bbin\b|bps")
_HEDEF = re.compile(r"beklen|hedef|öngör|büyü|daral|marj|favök|satış|hasılat|ciro|kâr|kar\b|kârlılı")
_INGILIZCE = re.compile(r"\b(?:the|of|and|for|with|our|we|is|in|to)\b", re.I)


def cumleler(metin: str) -> list[str]:
    """Bildirimin Türkçe metninden rakamlı hedef cümleleri, aynen; en çok dört."""
    from src import kap_anlasma as ka, kap_yatirim as ky

    out = []
    for c in ky.cumleler(ka.aciklama(metin)):
        c = re.sub(r"\s+", " ", c.replace("\\t", " "))      # KAP metninde yazıyla duran "\\t"
        w, d = c.split(), ky.duz(c)
        if len(w) > 5 and len(_INGILIZCE.findall(c)) / len(w) > .16:
            continue
        if _SAYILI.search(d) and _HEDEF.search(d) and "tebliğ" not in d and c not in out:
            out.append(c if len(c) <= 260 else c[:257].rsplit(" ", 1)[0] + "…")
    return out[:4]


def guncelle(d: dict, bas: date, bugun: date, sor, getir) -> dict:
    """bas'tan bu yana çıkan hedef bildirimleri. Metni okunamayan bildirim yine kaydedilir (cümlesiz) ve sonraki koşuda yeniden denenir."""
    eski = {str(x["no"]): x for l in (d.get("kayit") or {}).values() for x in l}
    kayit: dict[str, list] = {}
    for x in sor(bas, bugun):
        kodlar = [k.strip() for k in str(x.get("stockCodes") or "").split(",") if k.strip()]
        if str(x.get("subject") or "").strip() != KONU or not kodlar:
            continue
        no, g = str(x["disclosureIndex"]), str(x["publishDate"])[:10].split(".")
        y = eski.get(no)
        if y is None or y.get("okunamadi"):
            y = {"no": no, "tarih": f"{g[2]}-{g[1]}-{g[0]}", "cumleler": []}
            try:
                y["cumleler"] = cumleler(getir(no))
                time.sleep(0.8)
            except Exception as e:
                y["okunamadi"] = True
                print(f"[uyari] KAP {no}: {type(e).__name__}", file=sys.stderr)
        for k in kodlar:
            kayit.setdefault(k, []).append(y)
    return {"tarih": bugun.isoformat(), "kayit": {k: sorted(v, key=lambda x: x["tarih"], reverse=True) for k, v in sorted(kayit.items())}}


def main() -> int:
    from src import kap_akisi, kap_anlasma as ka, kap_yatirim as ky

    bas = date.fromisoformat(oku()["tarih"]) + timedelta(days=1)
    bugun = date.today()
    d = guncelle(yeniler(), bas, bugun, lambda a, b: ky._sor(a, b, kap_akisi), lambda no: ka.bildirim_metni(ka._getir(no))) if bas <= bugun else {
        "tarih": bugun.isoformat(), "kayit": {}}
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    DOSYA.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    print(f"[hedef] yeni bildirimi olan hisse {len(d['kayit'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
