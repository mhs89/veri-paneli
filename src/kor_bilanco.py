"""Kör bilanço alıştırması (29.12.2026, Mustafa): adı ve tarihi gizli gerçek bir yıl sonu bilançosuna karar verilir, sonra sonraki
12 ay açılır. Eğitim aracıdır; puana, listeye, sepete girmez, al-sat işareti değildir. Tanımlar config/on_kayit.yaml `kor_bilanco`.

Sorular `config/kor_bilanco.json`: `python -m src.kor_bilanco_kur` (test dalında, KAP + İş Yatırım + Yahoo) üretir; uygulama yalnız okur.
Bu dosyada: işaret eşikleri (`isaretler`), ekrandaki tablo (`tablo`), cevabın yargısı (`yargi`), biriken kararların özeti (`karne`),
kaydın okunup yazılması (`ayristir`, `metin`). Ağ yok, Streamlit yok.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import yaml

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "config" / "kor_bilanco.json"
KAYIT_YOL = "portfoy/kor_bilanco.yaml"      # gizli depoda (sahip); misafirde kendi klasöründe

# anahtar: (alırım derken, almam derken, + geçmiş cümlesi, - geçmiş cümlesi)
NEDENLER = {
    "satis": ("Satışlar büyüyor", "Satışlar küçülüyor", "Satışı büyüyen", "Satışı küçülen"),
    "marj": ("Kâr marjı artıyor", "Kâr marjı düşüyor", "Ana iş marjı artan", "Ana iş marjı düşen"),
    "kaynak": ("Kâr ana işten", "Kâr ana işten değil", "Kârı ana işten gelen", "Kârı ana işten gelmeyen"),
    "nakit": ("Kâr nakde dönüyor", "Kâr nakde dönmüyor", "Kârı nakde dönen", "Kârı nakde dönmeyen"),
    "borc": ("Borcu düşük", "Borcu yüksek", "Borcu düşük", "Borcu yüksek"),
    "ucuz": ("Fiyatı ucuz", "Fiyatı pahalı", "Fiyatı ucuz", "Fiyatı pahalı"),
    "gidis": ("Hisse güçlü gidiyor", "Hisse zayıf gidiyor", "Son bir yılda BIST 100'ü geçmiş", "Son bir yılda BIST 100'ün gerisinde kalmış"),
}
GENEL_AD = {"satis": "Satış büyümesi", "marj": "Kâr marjı", "kaynak": "Kârın kaynağı", "nakit": "Kârın nakde dönmesi", "borc": "Borç",
            "ucuz": "Fiyatın ucuzluğu", "gidis": "Hissenin gidişi"}
AL, ALMA = "al", "alma"
EN_AZ_SECIM, EN_AZ_RAPOR = 3, 100


# ---------------------------------------------------------------- işaretler (eşikler ön kayıtlı, değiştirilmez)

def _yon(iyi, kotu) -> int:
    return 1 if iyi else -1 if kotu else 0


def isaretler(o: dict) -> dict[str, int | None]:
    """o: satışın 100 sayıldığı ölçüler (bkz. kor_bilanco_kur.olcu). +1 iyi, -1 kötü, 0 belirsiz, None ölçülemedi."""
    ana, net, cfo = o["ana"], o["net"], o["cfo"]
    s = {"satis": _yon((d := 100 / o["satis0"] - 1) >= 0.05, d <= -0.05),
         "marj": _yon((m := ana - 100 * o["ana0"] / o["satis0"]) >= 1, m <= -1),
         "kaynak": _yon(net > 0 and ana > 0 and ana >= 0.75 * net, ana <= 0 or net > 0 and ana < 0.5 * net),
         "nakit": _yon(net > 0 and cfo >= 0.8 * net, cfo < 0 or net > 0 and cfo < 0.5 * net),
         "borc": _yon(o["net_borc"] <= 0 or o["favok"] > 0 and o["net_borc"] / o["favok"] <= 1.5,
                      o["net_borc"] > 0 and (o["favok"] <= 0 or o["net_borc"] / o["favok"] > 3.5)),
         "ucuz": None, "gidis": None}
    fk, pd_dd, fo, po = o.get("fk"), o.get("pddd"), o.get("fk_ort"), o.get("pddd_ort")
    if fo and po and o.get("pd_var"):
        s["ucuz"] = _yon(fk is not None and pd_dd is not None and fk <= 0.75 * fo and pd_dd <= po,
                         pd_dd is None or (pd_dd > po if fk is None else fk >= 1.5 * fo))
    if o.get("gidis") is not None:
        s["gidis"] = _yon(o["gidis"] >= 0.20, o["gidis"] <= -0.20)
    return s


# ---------------------------------------------------------------- veri

@lru_cache(maxsize=1)
def oku(yol: Path = DOSYA) -> dict:
    return json.loads(yol.read_text(encoding="utf-8"))


def soru_bul(veri: dict, no: str) -> dict | None:
    return next((s for s in veri["sorular"] if s["id"] == no), None)


# ---------------------------------------------------------------- ekran metni

def _s(v: float, basamak: int = 0) -> str:
    v = round(v, basamak) + 0.0
    return f"{abs(v):,.{basamak}f}".translate(str.maketrans(",.", ".,")).join(("−" if v < 0 else "", ""))


def yuzde(v: float) -> str:
    """0.123 -> +%12; -0.5 -> −%50."""
    return ("+" if round(v * 100) > 0 else "−" if round(v * 100) < 0 else "") + "%" + _s(abs(v) * 100)


def _tl(v: float) -> str:
    return _s(v, 0 if abs(v) >= 9.95 else 1)


def _ortancaya(v: float, ort: float) -> str:
    """O günlerin ortancası sayı olarak yazılmaz: piyasanın genel ucuzluğu yılı ele verir; cevapta yazar."""
    k = v / ort
    return "o günlerde ortancanın " + ("çok altında" if k <= 0.75 else "çok üstünde" if k >= 1.5 else "biraz altında" if k < 0.95 else "biraz üstünde" if k > 1.05 else "yakınında")


def tablo(s: dict) -> dict[str, list[tuple]]:
    """Soru ekranının rakamları: {'is': [(ad, bu yıl, geçen yıl)], 'bilanco': [(ad, değer, açıklama)]}. Yargı ve renk yok:
    okumayı kullanıcı yapar."""
    o = s["olcu"]
    is_ = [("Satış", "100", _tl(o["satis0"])), ("Brüt kâr", _tl(o["brut"]), _tl(o["brut0"])), ("Ana iş kârı", _tl(o["ana"]), _tl(o["ana0"])),
           ("Net kâr", _tl(o["net"]), _tl(o["net0"])), ("İşten kasaya giren", _tl(o["cfo"]), _tl(o["cfo0"]) if o.get("cfo0") is not None else "–")]
    nb, fv = o["net_borc"], o["favok"]
    borc = (("Net borç", "yok", "kasası borcundan büyük") if nb <= 0 else
            ("Net borç", _tl(nb), "100 TL satışa karşı; ana işten nakit üretmiyor") if fv <= 0 else
            ("Net borç", _tl(nb), f"100 TL satışa karşı; {_s(nb / fv, 1)} yıllık FAVÖK"))
    b = [borc, ("Dönen varlık / kısa borç", _s(o["cari"], 1), "1'in altı risklidir")]
    b.append(("F/K", _s(o["fk"], 1), _ortancaya(o["fk"], o["fk_ort"])) if o.get("fk") is not None else ("F/K", "yok", "şirket zararda"))
    b.append(("PD/DD", _s(o["pddd"], 1), _ortancaya(o["pddd"], o["pddd_ort"])) if o.get("pddd") is not None else ("PD/DD", "yok", "özkaynak eksi"))
    b.append(("Hisse, son 1 yıl", yuzde(o["gidis"]), "BIST 100'e göre"))
    return {"is": is_, "bilanco": b}


def neden_adi(neden: str, karar: str) -> str:
    return NEDENLER[neden][0 if karar == AL else 1]


def _yon_adi(neden: str, yon: int) -> str:
    return NEDENLER[neden][0 if yon > 0 else 1]


def gecti_mi(s: dict) -> bool:
    return s["cevap"]["getiri"] > s["cevap"]["bist"]


def saglam_mi(s: dict, karar: str, neden: str) -> bool:
    return s["isaret"].get(neden) == (1 if karar == AL else -1)


def gecmis_cumlesi(veri: dict, neden: str, karar: str) -> str:
    """Seçilen işaretin havuzda ne kadar tuttuğu: '… 812 raporda BIST 100'ü geçme payı %48, bütün raporlarda %44.'"""
    yon = "+" if karar == AL else "-"
    g, t = veri["gecmis"][neden][yon], veri["gecmis"]["taban"]
    if g["n"] < EN_AZ_RAPOR:
        return "Bu işaret geçmişte 100'den az raporda görülmüş, oran vermek yanıltır."
    pay, taban = (g["pay"], t["pay"]) if karar == AL else (1 - g["pay"], 1 - t["pay"])
    ek = "Bu işaret tek başına ayırmıyor." if not g["ayirir"] else \
        "Az da olsa ayırıyor." if (pay > taban) else "Beklenenin tersine çalışmış."
    return (f"{NEDENLER[neden][2 if karar == AL else 3]} {_s(g['n'])} raporda BIST 100'{'ü geçme' if karar == AL else 'ün gerisinde kalma'} payı "
            f"%{_s(pay * 100)}, bütün raporlarda %{_s(taban * 100)}. {ek}")


def sektor_adi(s: dict) -> str:
    return {"Taş, toprak (çimento)": "Cam, çimento, seramik"}.get(s["sektor"], s["sektor"])


def okuma(s: dict) -> list[tuple[str, str, str, int]]:
    """Cevaptaki 'Tablo ne diyordu' satırları: (neden, ad, dayandığı rakam, yön)."""
    o = s["olcu"]
    nb, fv = o["net_borc"], o["favok"]
    fk = f"F/K {_s(o['fk'], 1)}, ortanca {_s(o['fk_ort'], 1)}" if o.get("fk") is not None else "zararda, F/K yok"
    pd_dd = f"PD/DD {_s(o['pddd'], 1)}, ortanca {_s(o['pddd_ort'], 1)}" if o.get("pddd") is not None else "özkaynak eksi"
    metin_ = {"satis": f"geçen yıla göre reel {yuzde(100 / o['satis0'] - 1)}",
              "marj": f"100 TL satışta {_tl(100 * o['ana0'] / o['satis0'])} TL'den {_tl(o['ana'])} TL'ye",
              "kaynak": f"ana iş {_tl(o['ana'])}, net {_tl(o['net'])}", "nakit": f"net {_tl(o['net'])}, kasaya giren {_tl(o['cfo'])}",
              "borc": "net borç yok" if nb <= 0 else "ana işten nakit yok" if fv <= 0 else f"{_s(nb / fv, 1)} yıllık FAVÖK",
              "ucuz": f"{fk}; {pd_dd}", "gidis": f"son 1 yılda BIST 100'e göre {yuzde(o['gidis'])}"}
    return [(k, GENEL_AD[k], metin_[k], s["isaret"][k]) for k in NEDENLER]


def yargi(veri: dict, s: dict, karar: str, neden: str) -> dict:
    """Cevap ekranı: {baslik, renk, gerekce, gecmis}. Gerekçe sonuçtan bağımsız değerlendirilir."""
    tuttu, saglam = gecti_mi(s) == (karar == AL), saglam_mi(s, karar, neden)
    baslik, renk = {(True, True): ("Gerekçen sağlamdı, karar da tuttu", "artis"),
                    (True, False): ("Karar tuttu ama tablo gerekçeni desteklemiyordu", "uyarirenk"),
                    (False, True): ("Gerekçen sağlamdı, karar bu kez tutmadı", "uyarirenk"),
                    (False, False): ("Karar tutmadı, tablo da gerekçeni desteklemiyordu", "dusus")}[(tuttu, saglam)]
    yon, ist = s["isaret"].get(neden), 1 if karar == AL else -1
    gerekce = f"\"{neden_adi(neden, karar)}\": " + ("tablo bunu söylüyor." if saglam else "tabloda belirgin değildi." if not yon else
                                                    f"tablo tersini söylüyordu ({_yon_adi(neden, yon).lower()}).")
    return {"baslik": baslik, "renk": renk, "gerekce": gerekce, "gecmis": gecmis_cumlesi(veri, neden, karar),
            "tuttu": tuttu, "saglam": saglam}


def aciklama(veri: dict) -> list[str]:
    """'Nasıl hazırlandı' metni; eşikler isaretler() ile aynıdır."""
    h = veri["havuz"]
    return [
        f"**Sorular:** KAP'taki {h['yil0']}-{h['yil1']} yıl sonu raporlarından kurulan havuzdan ({_s(h['rapor'])} rapor, {_s(h['sirket'])} şirket; {h['cikan']} tanesi "
        "bugün borsada değil) sonuca bakılmadan rastgele çekildi. Banka, sigorta, GYO, holding ve yatırım ortaklıkları yok.",
        "**Rakamlar:** şirketin ilk açıkladığı rapordan. O gün bilinmeyen hiçbir bilgi soruda yer almaz. Alım, açıklamadan sonraki ilk işlem gününün kapanışıdır; "
        "sonuç temettü dahildir ve temettülü BIST 100'le kıyaslanır. İşlem bittiyse son fiyatta kalmış sayılır.",
        "**Tablo ne zaman iyi, ne zaman kötü sayılır:** satış reel olarak %5 büyüdü ya da küçüldü; ana iş marjı 1 puan arttı ya da düştü; ana iş kârı net kârın en az "
        "dörtte üçü ya da yarısından azı; işten kasaya giren, net kârın en az %80'i ya da yarısından azı; net borç FAVÖK'ün 1,5 katına kadar ya da 3,5 katından çok; "
        "F/K ortancanın dörtte üçünden az ve PD/DD ortancanın altında, ya da F/K ortancanın 1,5 katı ve üstü; hisse son bir yılda BIST 100'den %20 iyi ya da kötü. Arası belirsizdir.",
        "**FAVÖK:** ana iş kârı artı amortisman; işin kasaya bıraktığı paranın kaba ölçüsü. **F/K:** piyasa değeri kaç yıllık kâra eşit. **PD/DD:** piyasa değeri özkaynağın kaç katı.",
        "Geçmiş oranlar bütün havuzdan hesaplandı ve gelecek için söz vermez. Yalnız alıştırma, puana girmez. Yatırım tavsiyesi değildir."]


# ---------------------------------------------------------------- biriken kararlar

def karne(veri: dict, cevaplar: list[dict]) -> dict:
    """{n, tuttu, saglam, satirlar: [(neden, kez, sağlam, tuttu)], hukum}. 'Fazla güveniyorsun' şartı ön kayıtta."""
    say: dict[str, list[int]] = {}
    n = tuttu = saglam = 0
    for c in cevaplar:
        s = soru_bul(veri, c["soru"])
        if s is None:
            continue
        t, g = gecti_mi(s) == (c["karar"] == AL), saglam_mi(s, c["karar"], c["neden"])
        n, tuttu, saglam = n + 1, tuttu + t, saglam + g
        x = say.setdefault(c["neden"], [0, 0, 0])
        x[0] += 1
        x[1] += g
        x[2] += t
    sira = sorted(say.items(), key=lambda kv: (-kv[1][0], list(NEDENLER).index(kv[0])))
    return {"n": n, "tuttu": tuttu, "saglam": saglam, "satirlar": [(k, *v) for k, v in sira], "hukum": _hukum(veri, n, sira)}


def _hukum(veri: dict, n: int, sira: list) -> str:
    aday = [(k, v) for k, v in sira if v[0] >= EN_AZ_SECIM]
    if not aday:
        return "Hangi işarete fazla güvendiğini söylemek için aynı gerekçe en az 3 kez seçilmiş olmalı."
    for k, (kez, sag, _) in aday:
        if 2 * sag < kez:
            return f"{GENEL_AD[k]} işaretine fazla güveniyorsun: {kez} kararda seçtin, tablo {kez - sag} kez bunu desteklemiyordu."
    k, (kez, *_) = aday[0]
    g = veri["gecmis"][k]
    if 2 * kez > n and not (g["+"]["ayirir"] or g["-"]["ayirir"]):
        return f"{GENEL_AD[k]} işaretine fazla güveniyorsun: {n} kararın {kez} tanesi ona dayanıyor, oysa geçmişte tek başına ayırmamış."
    return "Tek bir işarete fazla yaslandığın görülmüyor."


# ---------------------------------------------------------------- kayıt (gizli depo)

def dogrula(c: dict) -> dict:
    if c.get("karar") not in (AL, ALMA) or c.get("neden") not in NEDENLER or not str(c.get("soru") or "").isalnum():
        raise ValueError("Geçersiz cevap kaydı")
    return {"soru": str(c["soru"]), "karar": c["karar"], "neden": c["neden"], "tarih": str(c.get("tarih") or "")[:10]}


def ayristir(metin_: str | None) -> list[dict]:
    """Soru başına ilk cevap geçerlidir: sonuç görüldükten sonraki ikinci cevap sayılmaz."""
    out: dict[str, dict] = {}
    for c in (yaml.safe_load(metin_ or "") or {}).get("cevaplar") or []:
        c = dogrula(c)
        out.setdefault(c["soru"], c)
    return list(out.values())


def metin(cevaplar: list[dict]) -> str:
    return ("# Kör bilanço alıştırması cevapları (uygulamadaki Diğer > Kör bilanço bölümünden yazılır)\n"
            + yaml.safe_dump({"cevaplar": [dogrula(c) for c in cevaplar]}, allow_unicode=True, sort_keys=False))
