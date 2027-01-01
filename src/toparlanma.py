"""Kâr ve borç düzeliyor mu? Hisse sayfası, "Fikrimi ne değiştirir" (02.01.2027).

Mustafa 02.01.2027: "Fikrini değiştirecek şeyi de yap". Söz edilen iki koşul: faaliyet kârı iki çeyrek üst üste toparlansın,
borç azalsın. Burada ikisinin bugün olup olmadığı yazar. Yalnız bilgi: puana, listelere, sepete girmez; geçmişte denenmiş bir
al/sat işareti değildir. Yapay zeka yok, rakamlar KAP finansal raporundan.

Kurallar (hisselerin sonucu görülmeden yazıldı):
  kâr    Ana iş kârı (bilanco_analisti.ana_is) her çeyrekte GEÇEN YILIN AYNI ÇEYREĞİYLE kıyaslanır: mevsim etkisi elenir. Enflasyon
         muhasebesinde iki rakam aynı raporda ve aynı paradadır; uygulamayan şirkette farktan TÜFE düşülür. Son iki çeyreğin
         ikisi de arttıysa (±%3 içi artış sayılmaz) ve son çeyrek kârdaysa "evet"; ikisi de iyileşti ama son çeyrek zararda ya da
         yalnız son çeyrek arttıysa "kısmen"; kalanı "hayır".
  borç   Net borç bir yıl önceki AYNI TARİHLE kıyaslanır (yıl sonuna göre kıyas mevsimliktir). Hem TL olarak hem enflasyon
         düşülünce en az %5 azaldıysa ya da net borç yoksa "evet"; yalnız enflasyon düşülünce azaldıysa "kısmen" (borç
         ödenmeden de olabilir); kalanı "hayır".
Banka, sigorta, finansman, aracı kurum ve yatırım ortaklığında uygulanmaz; içinde finans kolu olan grupta yalnız borç ölçülmez.
Eksik rapor varsa o satır "ölçülemedi" olur, tahmin yapılmaz.

Önceki çeyreğin rakamı o çeyreğin kendi KAP raporundan gelir. Uygulama açılırken o rapor indirilmesin diye her hissenin
çeyrekleri `data/toparlanma.json`'da birikir (toparlanma.yml, hafta içi 18:30); ilk hali config/toparlanma_ilk.json.gz.
"""
from __future__ import annotations

import gzip
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from src import bilanco_analisti as ba, kap_bilanco as kb

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "data" / "toparlanma.json"
ILK = KOK / "config" / "toparlanma_ilk.json.gz"
BORC_ESIK = 0.05        # net borçta anlamlı değişim (borc_kaynagi.YON ile aynı)
SAYFA = 80              # bir koşuda KAP'tan indirilecek en çok rapor (bir adresten ~100 sayfadan sonra yanıt kesiliyor)
SAKLA = 9               # hisse başına saklanan çeyrek
BOS = {"a": None, "a0": None, "b": None}
EVET, KISMEN, HAYIR, YOK = "evet", "kısmen", "hayır", "ölçülemedi"


# ---------------------------------------------------------------- çeyrek kaydı

def once(bitis: str, ay: int) -> str:
    """Dönem sonundan `ay` ay önceki ay sonu."""
    d = date.fromisoformat(bitis)
    n = d.year * 12 + d.month - ay       # istenen ayın ertesi ayının sıra numarası
    return (date(n // 12, n % 12 + 1, 1) - timedelta(days=1)).isoformat()


def olcum(o: dict | None, dokuz: dict | None, tufe, tms: bool) -> dict | None:
    """Bir raporun çeyreği -> {a: ana iş kârı, a0: geçen yıl aynı çeyrek, t: enflasyon muhasebesi, y: yaklaşık, b: net borç}.
    a ve a0 raporun kendi parasındadır. 4. çeyrek 12 ay − 9 aydır: dokuz yoksa a yazılmaz."""
    if not o or o["bicim"] != kb.GENEL:
        return None
    c1, c0, y = ba._ceyrekler({"son": o, "dokuz": dokuz}, tufe, tms)
    r = {"a": ba.ana_is(c1), "a0": ba.ana_is(c0), "t": tms, "b": ba.net_borc(o.get("bil"))}
    return r | ({"y": True} if y else {})


def oku(yol: Path | None = None) -> dict:
    """{tarih, c: {kod: {dönem sonu: olcum()}}}; canlı kayıt yoksa depodaki ilk kayıt, o da yoksa boş."""
    for p in (yol,) if yol else (DOSYA, ILK):
        try:
            ham = p.read_bytes()
            d = json.loads(gzip.decompress(ham) if p.suffix == ".gz" else ham)
            if isinstance(d.get("c"), dict):
                return d
        except (OSError, ValueError, EOFError, AttributeError):
            continue
    return {}


# ---------------------------------------------------------------- iki soru

def _kisa_ceyrek(bitis: str) -> str:
    return f"{int(bitis[5:7]) // 3}. çeyrek" if int(bitis[5:7]) % 3 == 0 else f"{bitis[5:7]}.{bitis[:4]}'de biten çeyrek"


def _takvim(bitis: str) -> tuple[int, int] | None:
    return (int(bitis[:4]), int(bitis[5:7]) // 3) if int(bitis[5:7]) % 3 == 0 else None


def _tufe_yil(bitis: str, tufe) -> float | None:
    q = _takvim(bitis)
    return tufe(q, (q[0] - 1, q[1])) if q else None


def ceyrek_farki(bitis: str, r: dict | None, tufe) -> dict | None:
    """{ad, metin, iyi: True|False|None, kar: bool}: çeyreğin geçen yılın aynı çeyreğine göre değişimi, enflasyon düşülmüş."""
    if not r or r.get("a") is None or r.get("a0") is None:
        return None
    a, a0 = r["a"], r["a0"]
    if not r["t"]:
        e = _tufe_yil(bitis, tufe)
        if not e:
            return None
        a0 = a0 * e
    d = ba.degisim(a, a0)
    metin, iyi = ba.fark_metni(a, a0, d)
    return {"ad": _kisa_ceyrek(bitis), "metin": metin, "iyi": iyi, "kar": a > 0, "a": a, "a0": a0}


def kar_sorusu(son: dict | None, onceki: dict | None) -> dict:
    """{durum, metin}. son, onceki: ceyrek_farki() çıktıları."""
    parca = [f"{x['ad']} {x['metin']}" for x in (onceki, son) if x]
    if not son or not onceki:
        neden = "son çeyreğin" if not son else "önceki çeyreğin"
        return {"durum": YOK, "metin": ", ".join(parca + [f"{neden} rakamı yok"])}
    durum = (HAYIR if son["iyi"] is not True else KISMEN if onceki["iyi"] is not True or not son["kar"] else EVET)
    return {"durum": durum, "metin": ", ".join(parca)}


def borc_sorusu(b: float | None, b0: float | None, enf: float | None) -> dict:
    """Tutar yazılmaz, yeri borç bölümüdür. b: bugünkü net borç, b0: bir yıl önceki (o günün parasıyla), enf: aradaki TÜFE çarpanı."""
    if b is None:
        return {"durum": YOK, "metin": "net borç okunamadı"}
    if b <= 0:
        return {"durum": EVET, "metin": "net borcu yok"}
    if b0 is None or not enf:
        return {"durum": YOK, "metin": "bir yıl önceki rakam yok"}
    if b0 <= 0:
        return {"durum": HAYIR, "metin": "bir yıl önce net borcu yoktu"}
    nom, reel = b / b0 - 1, b / (b0 * enf) - 1
    durum = EVET if max(nom, reel) <= -BORC_ESIK else KISMEN if reel <= -BORC_ESIK else HAYIR

    def yon(v: float) -> str:
        return "neredeyse aynı" if abs(v) < BORC_ESIK else f"{ba.kat(v + 1)} katı" if v >= 2 else f"{'+' if v > 0 else '−'}{ba.yuzde(v)}"
    return {"durum": durum, "metin": f"TL olarak {yon(nom)}, enflasyon düşülünce {yon(reel)}"}


def _yargi(kar: str, borc: str | None, borcsuz: bool) -> tuple[str, str]:
    """(tek cümle, renk sınıfı)."""
    if kar == YOK and borc in (None, YOK):
        return "Ölçülemedi", "sonuk"
    k = {EVET: "ana iş kârı iki çeyrektir artıyor", KISMEN: "ana iş kârında ilk iyileşme var", HAYIR: "ana iş kârı artmıyor", YOK: "ana iş kârı ölçülemedi"}[kar]
    if borc is None:
        return ba._bas(k), {EVET: "artis", KISMEN: "uyarirenk", HAYIR: "dusus"}.get(kar, "sonuk")
    b = "net borcu yok" if borcsuz else {EVET: "borcu azalıyor", KISMEN: "borcu yalnız enflasyona göre azaldı", HAYIR: "borcu azalmıyor",
                                         YOK: "borcu ölçülemedi"}[borc]
    ikisi = {kar, borc}
    bag = " ama " if EVET in ikisi and HAYIR in ikisi else ", "
    if kar == HAYIR and borcsuz:
        return ba._bas(f"{k}, {b}"), "dusus"
    renk = "sonuk" if YOK in ikisi else "artis" if ikisi == {EVET} else "dusus" if ikisi == {HAYIR} else "uyarirenk"
    return ba._bas(k + bag + b), renk


def hesapla(kod: str, k: dict | None, sektor: str | None = None, tufe=None, kayit: dict | None = None, bugun: date | None = None) -> dict:
    """{durum: tamam|uygulanmaz|yok, neden, yargi, renk, satirlar: [{ad, metin, durum}], notlar}. kayit: oku() çıktısı."""
    son = (k or {}).get("son")
    bos = {"durum": "yok", "neden": "", "yargi": "", "renk": "sonuk", "satirlar": [], "notlar": []}
    if not son or ba.suresi_gecti(son, bugun or date.today()):
        return bos       # bunu sayfa zaten söylüyor
    if son["bicim"] != kb.GENEL or sektor in ba.FINANS_SEKTOR:
        return bos | {"durum": "uygulanmaz", "neden": "Kâr ve borç düzeliyor mu: bankada, sigortada ve finans şirketinde uygulanmaz; borç işin kendisidir."}
    tufe = tufe or ba._tufe_yok
    tms = ba.endeksleme(k, kod)[0]
    gecmis = ((kayit or {}).get("c") or {}).get(kod) or {}
    bitis = son["bitis"]
    r1 = olcum(son, k.get("dokuz"), tufe, tms)
    on = once(bitis, 3)
    dokuz = k.get("dokuz")
    r0 = gecmis.get(on) or (olcum(dokuz, None, tufe, tms) if dokuz and dokuz["bitis"] == on else None)
    kar = kar_sorusu(ceyrek_farki(bitis, r1, tufe), ceyrek_farki(on, r0, tufe))
    satir = [{"ad": "Ana iş kârı, iki çeyrek üst üste (geçen yıla göre)"} | kar]
    d = son["kum"]
    finans_kolu = bool(d.get("brut")) and abs(d["finans_brut"]) > ba.FINANS_KOLU * abs(d["brut"])
    borc, notlar = None, []
    if finans_kolu:
        notlar.append("Grubun içinde finans şirketi olduğu için borcuna bakılmadı.")
    else:
        enf = _tufe_yil(bitis, tufe)
        b0 = (gecmis.get(once(bitis, 12)) or {}).get("b")
        if son["ay"] == 12:        # önceki yıl sonu aynı raporda; enflasyon muhasebesinde bugünün parasıyla gelir
            b0 = ba.net_borc(son.get("bil0"))
            b0 = b0 / enf if b0 is not None and tms and enf else b0 if not tms else None
        borc = borc_sorusu(r1["b"], b0, enf)
        satir.append({"ad": "Net borç, bir yıl öncesine göre"} | borc)
    if sektor == "Holding":
        notlar.append("Holdingde kazancın çoğu iştiraklerden gelir, ana iş kârı onu göstermez.")
    elif sektor == "GYO":
        notlar.append("GYO'da kâr proje teslimine bağlı olduğu için çeyrekten çeyreğe oynar.")
    if any((x or {}).get("y") for x in (r0, r1)):
        notlar.append("4. çeyrek, 12 aydan 9 ay düşülerek bulundu; yaklaşıktır.")
    yargi, renk = _yargi(kar["durum"], borc and borc["durum"], bool(borc) and r1["b"] is not None and r1["b"] <= 0)
    return bos | {"durum": "tamam", "yargi": yargi, "renk": renk, "satirlar": satir, "notlar": notlar}


ACIKLAMA = (
    "**Ana iş kârı:** brüt kârdan pazarlama, genel yönetim ve Ar-Ge giderleri düşülür; kur farkı, faiz ve diğer faaliyet gelirleri "
    "girmez. Bu yüzden haberlerde geçen esas faaliyet kârından farklı çıkabilir. Mevsim yanıltmasın diye her çeyrek geçen yılın "
    "aynı çeyreğiyle, enflasyon düşülerek kıyaslanır. Son iki çeyrek de arttıysa ve son çeyrek kârdaysa evet; yalnız son çeyrek "
    "arttıysa ya da zarar küçülüp sürüyorsa kısmen.",
    "**Net borç:** bir yıl önceki aynı tarihle kıyaslanır. TL olarak da en az %5 azaldıysa ya da net borç yoksa evet; yalnız "
    "enflasyon düşülünce azaldıysa kısmen, çünkü bu, borç ödenmeden de olabilir.",
    "İkisinin birden evet olması almak için yeterli değildir; geçmişte işe yarayıp yaramadığı denenmedi. Puana girmez.",
)


# ---------------------------------------------------------------- günlük yenileme

def _bagli(son: dict, o: dict) -> bool:
    """Önceki çeyreğin raporu son raporla aynı tabanda mı (konsolide / değil)? Etiket farklıysa yıl başı özkaynağına bakılır."""
    from src import kap_denetimi as kd
    if o["nitelik"] == son["nitelik"]:
        return True
    return kd._bagli(son, o, (son.get("bil0") or {}).get("ozkaynak_toplam"), (o.get("bil0") or {}).get("ozkaynak_toplam"))


def guncelle(depo: dict, kap: dict, indir, tufe, kodlar: list[str] | None = None, sayfa: int = SAYFA, es: int = 2) -> dict:
    """kap: kap_denetimi.depo_oku() (raporlar ve bildirim listesi). Eldeki raporlardan gelen çeyrekler hemen yazılır; önceki
    çeyrek eksikse raporu, 4. çeyrek için 9 aylık rapor indirilir. indir(no) -> özet ya da None; hata yükselirse yarın denenir."""
    from concurrent.futures import ThreadPoolExecutor

    from src import kap_denetimi as kd
    c = {k: dict(v) for k, v in (depo.get("c") or {}).items()}
    raporlar, liste = kap.get("rapor") or {}, kap.get("liste") or {}
    sayac = {"sayfa": 0, "hata": 0, "indirilen": 0}

    def bul(kod: str, son: dict, bitis: str) -> dict | None:
        """bitis tarihli dönemin, son raporla aynı tabandaki raporu."""
        d = date.fromisoformat(bitis)
        gunler = sorted(((v[2], int(no)) for no, v in (liste.get(kod) or {}).items() if 10 <= (date.fromisoformat(str(v[2])) - d).days <= 130), reverse=True)
        sira = {(g, no): (liste[kod][str(no)][1] or 0) for g, no in gunler}
        q = _takvim(bitis)
        gunler.sort(key=lambda x: sira[x] != (q[1] if q else 0))      # aynı çeyrek numaralı bildirim önce
        for g, no in gunler[:kb.EN_COK + 1]:
            if sayac["sayfa"] >= sayfa or sayac["hata"] >= 5:
                raise RuntimeError("sıra sonraki koşuda")
            sayac["sayfa"] += 1
            try:
                o = indir(str(no))
                sayac["hata"] = 0
            except Exception:
                sayac["hata"] += 1
                raise
            if o and o["bitis"] == bitis and _bagli(son, o):
                return o
        return None

    def bir(kod: str) -> None:
        r = raporlar.get(kod) or {}
        son = r.get("son")
        if not son or son["bicim"] != kb.GENEL:
            return
        tms = not kd.nominal_mi(r) if kd.nominal_mi(r) is not None else not ba.listede_mi(kod)
        k = c.setdefault(kod, {})

        def yaz(o: dict | None, dokuz: dict | None = None) -> None:
            if o and (m := olcum(o, dokuz, tufe, tms)) and not (k.get(o["bitis"]) or {}).get("a") and (m["a"] is not None or m["b"] is not None):
                k[o["bitis"]] = m
        yaz(r.get("gecen"))
        yaz(r.get("yil"))
        if son["ay"] != 12:
            yaz(son)
        try:
            x = k.get(son["bitis"]) or {}
            if son["ay"] == 12 and x.get("a") is None and not x.get("yok"):
                yaz(son, bul(kod, son, once(son["bitis"], 3)))
                if (k.get(son["bitis"]) or {}).get("a") is None:
                    k[son["bitis"]] = {**(k.get(son["bitis"]) or BOS | {"t": tms}), "yok": True}
            on = once(son["bitis"], 3)
            if (k.get(on) or {}).get("a") is None and not (k.get(on) or {}).get("yok"):
                o = bul(kod, son, on)
                yaz(o, bul(kod, son, once(on, 3)) if o and o["ay"] == 12 else None)
                if (k.get(on) or {}).get("a") is None:
                    k[on] = {**(k.get(on) or BOS | {"t": tms}), "yok": True}      # raporu yok: her gün yeniden aranmasın
        except Exception as e:
            print(f"[uyari] toparlanma {kod}: {type(e).__name__}: {str(e)[:80]}", file=sys.stderr)
        for b in sorted(k)[:-SAKLA]:
            del k[b]
    with ThreadPoolExecutor(es) as h:
        list(h.map(bir, kodlar if kodlar is not None else sorted(raporlar)))
    return {"tarih": datetime.now(ZoneInfo("Europe/Istanbul")).date().isoformat(), "c": {k: v for k, v in c.items() if v}}


def main() -> int:
    from src import kap_denetimi as kd, tms29
    if not tms29.yukle():
        print("[hata] TÜFE yüklenemedi, kayıt yenilenmedi", file=sys.stderr)
        return 1

    def indir(no: str):
        time.sleep(0.5)
        return kd._duzelt(kb.indir(no))
    d = guncelle(oku(), kd.depo_oku(), indir, tms29.carpan)
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    DOSYA.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    print(f"[toparlanma] {len(d['c'])} hisse, kayıt günü {d['tarih']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
