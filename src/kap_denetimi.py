"""Oranlarda kullanılan rakamların KAP kontrolü (22.12.2026, Mustafa: "Hiçbir hatalı veri olmasın").

Oranlar İş Yatırım tablosundan hesaplanıyor (src/oranlar.py). Kaynak bazen konsolide olmayan raporu veriyor (EKGYO), bazen
tabloyu boş döndürüyor (AYGAZ, ALBTN). Burada aynı oranlar bir de şirketin KAP'taki finansal raporlarından, AYNI fonksiyonla
(oranlar.hesapla) hesaplanır ve satış, net kâr, FAVÖK, net borç, özkaynak karşılaştırılır.

Üç rapor yeter: son rapor (bu yıl ve geçen yıl aynı dönem), önceki yıl sonu raporu, geçen yılın aynı çeyreğinin raporu
(ROE'deki bir yıl önceki özkaynak ve reel büyüme için). Okunan özet bildirim numarasıyla saklanır, bir daha indirilmez.
"""
from __future__ import annotations

import gzip
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from src import kap_bilanco as kb

KOK = Path(__file__).resolve().parent.parent
DEPO = KOK / "data" / "kap_rapor.json"      # okunan rapor özetleri ve bildirim listesi (gizli depoda saklanır)
ILK = KOK / "config" / "kap_rapor_ilk.json.gz"   # ilk koşu 2.400 sayfa indirmesin: 22.12.2026 taramasının sonucu (herkese açık veri)
TUR = {kb.GENEL: "sanayi", kb.BANKA: "banka", kb.SIGORTA: "sigorta", kb.FINANSMAN: "finansman"}

# oranlar kalemi -> KAP özetindeki alan (kap_bilanco.AKIM / BAKIYE)
AKIM_ESLE = {"satis": "satis", "brut": "brut", "finans_brut": "finans_brut", "pazarlama": "pazarlama",
             "genel_yonetim": "genel_yonetim", "arge": "arge", "amortisman": "amortisman", "yat_gelir": "yat_gelir",
             "yat_gider": "yat_gider", "vergi_oncesi": "vergi_oncesi", "donem_kari": "net_toplam", "ana_net": "net",
             "cfo": "cfo", "fin_gelir": "fin_gelir", "fin_gider": "fin_gider", "vo_diger": "parasal", "spk_kar": "spk_kar"}
BAKIYE_ESLE = {"ozkaynak_ana": "ozkaynak", "ozkaynak": "ozkaynak_toplam", "nakit": "nakit", "fin_yatirim_kv": "fin_yatirim",
               "donen": "donen", "kvy": "kvy"}
BORC = ("borc_kv", "borc_uv_kv", "borc_uv")


# ---------------------------------------------------------------- KAP özetleri -> oranlar kalemleri

def _takvim(gun: str) -> tuple[int, int]:
    """Tarihe en yakın çeyrek sonu: TÜFE endeksi çeyrekliktir (hesap yılı Mayıs ya da Ocak'ta biten şirketler için)."""
    d = date.fromisoformat(gun)
    c = round(d.month / 3)
    return (d.year, c) if c else (d.year - 1, 4)


def etiket(o: dict) -> tuple[int, int]:
    """Raporun İş Yatırım'daki çeyrek adı: hesap yılının başladığı yıl + kaçıncı çeyrek (yılı Mart'ta bitende takvimden kayık)."""
    return date.fromisoformat(o["baslangic"]).year, max(1, min(4, round(o["ay"] / 3)))


def nominal_mi(r: dict) -> bool | None:
    """KAP'a göre şirket rakamlarını TÜFE ile taşımıyor mu? Son rapordaki önceki yıl sonu özkaynağı yıl sonu raporundakiyle
    aynıysa evet, TÜFE oranı kadar büyükse hayır; ikisi de değilse ya da rapor yoksa None."""
    from src import tms29

    son, yil = r.get("son") or {}, r.get("yil") or {}
    if son.get("bicim") not in (None, kb.GENEL):
        return True
    a, b = (son.get("bil0") or {}).get("ozkaynak_toplam"), (yil.get("bil") or {}).get("ozkaynak_toplam")
    k = tms29.carpan(_takvim(son["bitis"]), _takvim(yil["bitis"])) if a and b else None
    if not k:
        return None
    oran = a / b      # uygulamayanda rakam birebir aynıdır; binde birkaç fark düzeltilmiş rapordur (ZGYO), kanıt sayılmaz
    return True if abs(oran - 1) < 0.0005 else False if abs(oran / k - 1) < 0.004 else None


def _yil_carpani(r: dict) -> float | None:
    """Yıl sonu raporunun TL'sinden son raporun TL'sine çarpan: şirketin kendi çevirdiği yıl sonu özkaynağından ölçülür (hesap
    yılı çeyrekle bitmeyenlerde model kabadır); ölçülen modelden %3'ten fazla ayrılırsa (düzeltilmiş rapor) TÜFE modeli."""
    from src import tms29

    son, yil = r["son"], r.get("yil") or {}
    if not yil:
        return None
    model = tms29.carpan(_takvim(son["bitis"]), _takvim(yil["bitis"]))
    a, b = (son.get("bil0") or {}).get("ozkaynak_toplam"), (yil.get("bil") or {}).get("ozkaynak_toplam")
    olculen = a / b if a and b and a / b > 0 else None
    if olculen and (abs(olculen / model - 1) < 0.03 if model else 1.0 < olculen < 1.6):
        return olculen
    return model


def kalemler(r: dict, nominal: bool) -> dict[str, dict[str, float]]:
    """{son, yil, gecen} özetleri -> oranlar.hesapla'nın beklediği {kalem: {'2026Q3': değer}}.

    Her rakam raporunun kendi TL'sindedir; TMS 29 uygulayanda önce son raporun TL'sine, oradan hesapla'nın o sütunda
    beklediği birime (tms29.kayit_birimi) çevrilir. TÜFE yoksa eski dönemler boş kalır."""
    from src import oranlar, tms29

    son = r["son"]
    L = etiket(son)
    out: dict[str, dict[str, float]] = {}

    def koy(q, kaynak, veri, akim):
        if not veri:
            return
        if nominal:
            k = 1.0
        else:
            a = 1.0 if kaynak is son else yil_k if kaynak is r.get("yil") else tms29.carpan(_takvim(son["bitis"]), _takvim(kaynak["bitis"]))
            birim = oranlar.kayit_birimi("satis" if akim else "ozkaynak", q, L)
            b = tms29.carpan(L, birim) if birim != L else 1.0
            if not a or not b:
                return
            k = a / b
        ad = oranlar._anahtar(q)
        for kalem, alan in (AKIM_ESLE if akim else BAKIYE_ESLE).items():
            if veri.get(alan) is not None:
                out.setdefault(kalem, {}).setdefault(ad, veri[alan] * k)
        if not akim and son["bicim"] == kb.GENEL:
            out.setdefault("fin_borc", {}).setdefault(ad, sum(veri.get(x) or 0.0 for x in BORC) * k)

    once = lambda q: (q[0] - 1, q[1])
    yil_k = None if nominal else _yil_carpani(r)
    koy(L, son, son["kum"], True)
    koy(L, son, son["bil"], False)
    koy(once(L), son, son["kum0"], True)
    if yil := r.get("yil"):
        Y = etiket(yil)
        koy(Y, yil, yil["kum"], True)
        koy(Y, yil, yil["bil"], False)
        koy(once(Y), yil, yil["kum0"], True)
    if gecen := r.get("gecen"):
        koy(once(L), gecen, gecen["bil"], False)
        koy(once(once(L)), gecen, gecen["kum0"], True)
    return out


def hesapla(r: dict, piyasa_degeri: float | None, sektor: str | None, nominal: bool | None = None) -> dict | None:
    """KAP raporlarından oranlar (oranlar.hesapla ile aynı tanımlar). Son rapor okunamadıysa None."""
    from src import oranlar

    if not r or not r.get("son"):
        return None
    n = nominal_mi(r) if nominal is None else nominal
    tur = TUR[r["son"]["bicim"]]
    return oranlar.hesapla(kalemler(r, bool(n)), tur, piyasa_degeri, sektor, nominal=bool(n))


# ---------------------------------------------------------------- karşılaştırma

TUTUYOR, KISMEN, KAPTAN = "tutuyor", "kısmen", "kaptan"          # kullanılabilir
TUTMUYOR, BOS, OKUNAMADI = "tutmuyor", "boş", "okunamadı"        # listeye ve sepete girmez
KULLANILIR = (TUTUYOR, KISMEN, KAPTAN)
PAY = 0.02                 # göreli fark sınırı
PAY_GRUBU = {"KRDMA", "KRDMB", "KRDMD"}   # kaynak rakamı da piyasa değerini de o grubun payı kadar verir; oranlar tutarlı
BUYUKLUK = {"satis_soy": "satış", "net_soy": "net kâr", "favok_soy": "FAVÖK", "net_borc": "net borç", "ozkaynak": "özkaynak"}


def _sapma(a, b, taban: float) -> float | None:
    """a'nın b'den farkı; payda en az `taban` (sıfıra yakın kârda küçük fark büyümesin). Biri yoksa None."""
    if a is None or b is None:
        return None
    return (float(a) - float(b)) / max(abs(float(b)), taban, 1.0)


def farklar(h: dict, k: dict) -> dict[str, tuple]:
    """İki hesabın (İş Yatırım h, KAP k) son 12 ay ve bakiye büyüklüklerinde PAY'ı aşan farklar: {ad: (h, k)}.
    KAP'ta olup kaynakta olmayan büyüklük de farktır; KAP'ta olmayan karşılaştırılmaz."""
    if h.get("son_ceyrek") != k.get("son_ceyrek"):
        return {"dönem": (h.get("son_ceyrek"), k.get("son_ceyrek"))}
    oz, satis = abs(k.get("ozkaynak") or 0), abs(k.get("satis_soy") or 0)
    taban = {"net_soy": 0.02 * (min(oz, satis) if satis else oz), "favok_soy": 0.02 * satis, "net_borc": 0.05 * oz}
    out = {}
    for ad, metin in BUYUKLUK.items():
        a, b = h.get(ad), k.get(ad)
        if b is None or (a is None and abs(b) <= taban.get(ad, 0)):
            continue
        d = _sapma(a, b, taban.get(ad, 0))
        if d is None or abs(d) > PAY:
            out[metin] = (a, b)
    return out


def _tek_oran(f: dict) -> bool:
    """Bütün farklar aynı oranda mı (pay grubu: KRDMD her rakamın %68'i)? Net borç hariç bakılır (küçükse yuvarlanır)."""
    o = [a / b for ad, (a, b) in f.items() if ad != "net borç" and a is not None and b]
    return len(o) >= 3 and max(o) - min(o) < 0.01


def bilesen_farklari(ky: dict, r: dict) -> dict[str, tuple]:
    """Yıl sonu raporu KAP'ta yokken (yeni halka arz) yapılabilen karşılaştırma: son raporun iki dönemi ve bakiyesi."""
    son = r["son"]
    L = etiket(son)
    q, q0 = f"{L[0]}Q{L[1]}", f"{L[0] - 1}Q{L[1]}"
    ol = lambda d: abs((d or {}).get("satis") or 0) or abs((son["bil"] or {}).get("ozkaynak") or 0)
    out = {}
    for ad, donem, veri, kalem, alan in (
            ("satış", q, son["kum"], "satis", "satis"), ("net kâr", q, son["kum"], "ana_net", "net"),
            ("geçen yıl satış", q0, son["kum0"], "satis", "satis"), ("geçen yıl net kâr", q0, son["kum0"], "ana_net", "net"),
            ("özkaynak", q, son["bil"], "ozkaynak_ana", "ozkaynak")):
        b, a = (veri or {}).get(alan), (ky.get(kalem) or {}).get(donem)
        if b is None or (ad.startswith("geçen") and a is None):
            continue
        d = _sapma(a, b, 0.01 * ol(veri))
        if d is None or abs(d) > PAY:
            out[ad] = (a, b)
    return out


def gecen_yil_farki(ky: dict, r: dict) -> dict[str, tuple]:
    """ROE'ye giren bir yıl önceki özkaynak, o dönemin kendi KAP raporuyla (ikisi de kendi gününün TL'si; yıl sonu hariç)."""
    L = etiket(r["son"])
    if not r.get("gecen") or L[1] == 4:
        return {}
    a, b = (ky.get("ozkaynak_ana") or {}).get(f"{L[0] - 1}Q{L[1]}"), (r["gecen"].get("bil") or {}).get("ozkaynak")
    d = _sapma(a, b, 0.0)
    return {} if d is None or abs(d) <= PAY else {"geçen yılki özkaynak": (a, b)}


def _mn(v) -> str:
    return "yok" if v is None else str(v) if isinstance(v, str) else f"{v / 1e6:,.0f}".replace(",", ".")


def fark_metni(f: dict) -> str:
    return "; ".join(f"{ad} {_mn(a)} / KAP {_mn(b)}" for ad, (a, b) in f.items())


def tamam_mi(k: dict | None) -> bool:
    """KAP hesabı kaynağın yerine geçebilecek kadar dolu mu: son 12 ay kârı, özkaynak; sanayi şirketinde satış da."""
    return karsilastirilir_mi(k) and (k.get("finans_turu") != "sanayi" or k.get("satis_soy") is not None)


def karsilastirilir_mi(k: dict | None) -> bool:
    """Son 12 ay kârı ve özkaynak var. Satışı olmayan holdingde (ECZYT, TRCAS) raporda hasılat satırı bulunmaz: karşılaştırmaya
    engel değil, ama kaynağın yerine geçirilmez (okunamayan satır sıfır sanılmasın)."""
    return bool(k) and k.get("net_soy") is not None and k.get("ozkaynak") is not None


def bayraklar(r: dict) -> list[str]:
    """bilanco.kalite_ve_bayraklar'ın iki kuralı KAP rakamıyla (kaynağın tablosu kullanılamadığında)."""
    son, out = r["son"], []
    if son["bicim"] != kb.GENEL:
        return out
    marj = lambda d: d["brut"] / d["satis"] if d and d.get("brut") is not None and (d.get("satis") or 0) > 0 else None
    a, b = marj(son.get("ceyrek")), marj(son.get("ceyrek0"))
    if a is not None and b is not None and a < b - 0.05:
        out.append(f"Brüt marj kırılması (son çeyrek %{a * 100:.0f}, geçen yılın aynı çeyreği %{b * 100:.0f})")
    net, cfo = son["kum"].get("net_toplam"), son["kum"].get("cfo")
    if (son["kum"].get("istirak") or 0) > 0.3 * (net or 0) > 0:
        return []        # kârın %30'dan fazlası iştiraklerden: iki kural da uygulanmaz (bilanco.kalite_ve_bayraklar)
    if net and net > 0 and cfo is not None and cfo < 0.5 * net:
        out.append("Kâr nakde dönmüyor (faaliyet nakit akışı net kârın yarısından az)")
    return out


def _kar_degisimi(r: dict, nominal: bool) -> float | None:
    """Son 12 ay net kârın bir yıl önceki son 12 aya göre reel değişimi; tanım temel_test.reel_kar_degisim ile aynı."""
    from src import oranlar

    L, ky = etiket(r["son"]), kalemler(r, nominal)
    net, net0 = (oranlar.soy(ky, "ana_net", t, L, hedef=L, nominal=nominal) for t in (L, (L[0] - 1, L[1])))
    if net is None or net0 is None or net0 <= 0:
        return None
    return -1.0 if net <= 0 else round(net / net0 - 1, 4)


def kontrol(kod: str, h: dict, ky: dict, r: dict | None, piyasa_degeri, sektor, nominal: bool) -> tuple[dict, dict]:
    """Tek hisse: (kullanılacak oranlar, {veri_durumu, veri_notu, kap_no, kap_tarih, kap_bayrak}).

    h: İş Yatırım'dan oranlar.hesapla çıktısı (boş tabloda son_ceyrek yok), ky: kalemleri. r: rapor_sec çıktısı.
    Tutmuyorsa ya da boşsa KAP'tan hesaplanan oranlar kullanılır; KAP raporu yetmiyorsa hisse listeye giremez."""
    bos = not h.get("son_ceyrek") or (h.get("finans_turu") == "sanayi" and h.get("satis_soy") is None)
    ek = {"kap_no": (r or {}).get("no"), "kap_tarih": (r or {}).get("tarih"), "kap_bayrak": None, "veri_notu": ""}
    if not r or not r.get("son"):
        neden = "kaynağın mali tablosu boş geldi, KAP raporu da okunamadı" if bos else "KAP raporu okunamadı, rakamlar karşılaştırılamadı"
        return h, {**ek, "veri_durumu": BOS if bos else OKUNAMADI, "veri_notu": neden}
    ek["kap_bayrak"] = "; ".join(bayraklar(r))
    n = nominal_mi(r)
    n = bool(nominal) if n is None else n
    k = hesapla(r, piyasa_degeri, sektor, nominal=n)
    ceyrek = lambda x: tuple(map(int, str(x["son_ceyrek"]).split("Q")))
    if k and k.get("son_ceyrek") and not bos and ceyrek(k) < ceyrek(h):
        return h, {**ek, "veri_durumu": OKUNAMADI, "veri_notu": f"{h['son_ceyrek']} raporu KAP'tan okunamadı, rakamlar karşılaştırılamadı"}
    f = {} if bos or not karsilastirilir_mi(k) else farklar(h, k) | gecen_yil_farki(ky, r)
    if karsilastirilir_mi(k) and not tamam_mi(k) and not bos and not f:
        return h, {**ek, "veri_durumu": TUTUYOR, "veri_notu": "KAP raporunda satış satırı yok, satış karşılaştırılmadı"}
    if tamam_mi(k):
        if not bos and (not f or (kod in PAY_GRUBU and _tek_oran(f))):
            return h, {**ek, "veri_durumu": TUTUYOR}
        if kod in PAY_GRUBU:
            return h, {**ek, "veri_durumu": BOS if bos else TUTMUYOR, "veri_notu": fark_metni(f) or "mali tablo boş geldi"}
        return k, {**ek, "veri_durumu": KAPTAN, "kap_kar_degisim": _kar_degisimi(r, n),
                   "veri_notu": "kaynağın mali tablosu boş geldi, rakamlar KAP raporundan" if bos else f"rakamlar KAP raporundan ({fark_metni(f)})"}
    if bos:
        return h, {**ek, "veri_durumu": BOS, "veri_notu": "kaynağın mali tablosu boş geldi, KAP raporları son 12 aya yetmiyor"}
    f = bilesen_farklari(ky, r)
    if f:
        return h, {**ek, "veri_durumu": TUTMUYOR, "veri_notu": fark_metni(f)}
    return h, {**ek, "veri_durumu": KISMEN, "veri_notu": "son rapor KAP ile aynı; önceki yıl sonu raporu KAP'ta yok ya da eksik, 12 aylık toplam karşılaştırılamadı"}


# ---------------------------------------------------------------- liste ve sepet kapısı

def kullanilir_mi(durum) -> bool:
    """Hisse takip listesine ve sepete girebilir mi? Kontrol edilmemiş hisse (boş durum) giremez."""
    return isinstance(durum, str) and durum in KULLANILIR


def engelliler(df=None) -> dict[str, str]:
    """{kod: neden}: son oran hesabında rakamı KAP ile tutmayan, boş gelen ya da okunamayan hisseler. Hesap yoksa ya da
    eskiyse boş döner (dondurulmuş liste kurulurken zaten süzülmüştür)."""
    from src import oranlar

    df = oranlar.oku() if df is None else df
    if df is None or "veri_durumu" not in df:
        return {}
    kotu = df[~df["veri_durumu"].map(kullanilir_mi)]
    return {str(k): str(n) if isinstance(n, str) and n else OKUNAMADI for k, n in kotu["veri_notu"].items()}


_KILITLI = [False]


@contextmanager
def kilitli_kural():
    """2027 ileri kaydındaki kilitli kurallar (L2, Q) verisini eskisi gibi kaynaktan okur: KAP düzeltmesi onlara ayrı karardır."""
    onceki, _KILITLI[0] = _KILITLI[0], True
    try:
        yield
    finally:
        _KILITLI[0] = onceki


def kar_degisimi(kod: str) -> tuple[bool, float | None]:
    """(rakamı KAP'tan mı, reel kâr değişimi): kaynağın tablosu kullanılamayan hissede düşen bıçak kontrolü de KAP kârıyla."""
    from src import oranlar

    df = None if _KILITLI[0] else oranlar.oku()
    if df is None or "veri_durumu" not in df or kod not in df.index or df.at[kod, "veri_durumu"] != KAPTAN:
        return False, None
    v = df.at[kod, "kap_kar_degisim"] if "kap_kar_degisim" in df else None
    return True, None if v is None or v != v else float(v)


# ---------------------------------------------------------------- KAP'tan alma

LISTE_URL = "https://www.kap.org.tr/tr/api/disclosure/members/byCriteria"
PENCERE = 12           # gün; KAP bir sorguda en çok 2000 bildirim veriyor (yoğun günde 650), dolarsa pencere ikiye bölünür
ARA_SN = 1.0           # istekler arası bekleme: aralıksız sorguda KAP bağlantıyı kapatıyor
GERIYE = 500           # gün: geçen yılın aynı çeyreği ve önceki yıl sonu


def dene(fn, kez: int = 5, bekle: float = 3.0):
    """KAP arada bağlantıyı kapatıyor: aralığı açarak yeniden dener, son hatayı yükseltir."""
    for i in range(kez):
        try:
            return fn()
        except Exception as e:
            son = e
            if i < kez - 1:
                time.sleep(bekle * (i + 1))
    raise son


def _liste_sor(bas: date, bit: date, ara: float = ARA_SN) -> list[dict]:
    import httpx

    from src import kap_anlasma as ka

    def al():
        r = httpx.post(LISTE_URL, timeout=60, headers={**ka.BASLIK, "Content-Type": "application/json", "Accept": "application/json",
                                                       "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"},
                       json={"fromDate": bas.isoformat(), "toDate": bit.isoformat(), "mkkMemberOidList": [],
                             "disclosureClass": "FR", "subjectList": []})
        r.raise_for_status()
        j = r.json()
        if not isinstance(j, list):
            raise ValueError(f"KAP listesi beklenmeyen yanıt: {str(j)[:80]}")
        return j
    time.sleep(ara)
    j = dene(al, kez=7, bekle=6)
    if len(j) >= 2000 and bit > bas:
        orta = bas + (bit - bas) // 2
        return _liste_sor(bas, orta) + _liste_sor(orta + timedelta(days=1), bit)
    return j


def liste_guncelle(liste: dict, bas: date, bit: date, sor=_liste_sor) -> dict:
    """Bütün şirketlerin "Finansal Rapor" bildirimleri: {kod: {no: [yıl, çeyrek, yayın günü]}}. Eldekine eklenir."""
    a = bas
    while a <= bit:
        b = min(a + timedelta(days=PENCERE - 1), bit)
        for x in sor(a, b):
            if str(x.get("subject") or "").strip().lower() != kb.BASLIK or not x.get("stockCodes"):
                continue
            g = str(x.get("publishDate") or "")[:10].split(".")
            for kod in str(x["stockCodes"]).replace(" ", "").split(","):
                liste.setdefault(kod, {})[str(x["disclosureIndex"])] = [x.get("year"), x.get("period"), "-".join(g[::-1])]
        a = b + timedelta(days=1)
    return liste


def _duzelt(o: dict | None) -> dict | None:
    """Raporun kendi içindeki boşluklar: ana ortaklık satırı 0/boş ama toplam doluysa ve azınlık yoksa toplam alınır; ana
    ortaklık özkaynağı ayrı verilmeyen formatta (finansman) toplamdan azınlık düşülür."""
    for d in ("kum", "kum0", "ceyrek", "ceyrek0"):
        a = (o or {}).get(d)
        if a and not a.get("net") and a.get("net_toplam"):
            b = o.get("bil") or {}
            a["net"] = a["net_toplam"] if abs(b.get("azinlik") or 0) < 0.01 * abs(b.get("ozkaynak_toplam") or 1) else None
    for d in ("bil", "bil0"):
        b = (o or {}).get(d)
        if b and b.get("azinlik") and b.get("ozkaynak") == b.get("ozkaynak_toplam"):
            b["ozkaynak"] = b["ozkaynak_toplam"] - b["azinlik"]
    return o


def _kisa(o: dict | None) -> dict | None:
    """Borç bölümünün nakit akış satırları burada kullanılmaz; saklanan dosya büyümesin."""
    return None if o is None else {a: v for a, v in o.items() if a not in ("nakit_akis", "ek")}


def _olcekle(o: dict, k: float) -> dict:
    return {a: ({x: (v * k if v is not None else None) for x, v in d.items()} if isinstance(d, dict) else d) for a, d in o.items()}


def _bagli(son: dict, o: dict, a, b) -> bool:
    """a: son rapordaki önceki dönem rakamı, b: o dönemin kendi raporundaki rakam. Aynı ya da yalnız TÜFE oranı kadar büyük mü?"""
    from src import tms29

    if not a or not b:
        return False
    k = tms29.carpan(_takvim(son["bitis"]), _takvim(o["bitis"]))
    return abs(a / b - 1) < 0.0005 or bool(k) and abs(a / b / k - 1) < 0.01


def rapor_sec(raporlar: dict, indir) -> dict | None:
    """Bir şirketin bildirimlerinden {no, tarih, son, yil, gecen}. raporlar: liste_guncelle'nin o koddaki kaydı.
    Aynı dönem için birden çok rapor varsa konsolide olan, aynı nitelikte ise en yenisi (düzeltilmiş rapor) alınır."""
    donem: dict = {}
    for no, (y, c, gun) in raporlar.items():
        if y and c:
            donem.setdefault((int(y), int(c)), []).append((gun, int(no)))
    if not donem:
        return None

    def bul(q, son=None, bitis=None, ayni=None):
        """son verilmişse: aynı nitelikteki rapor; yoksa rakamları son rapora bağlanan (ayni) başka nitelikteki rapor."""
        ilk = None
        for gun, no in sorted(donem.get(q, []), reverse=True)[:kb.EN_COK + 1]:
            o = _duzelt(indir(str(no)))
            if o is None or (bitis and o["bitis"] != bitis):
                continue
            if o["nitelik"] == (son["nitelik"] if son else "Konsolide"):
                return str(no), gun, o
            if ilk is None and (son is None or ayni(o)):
                ilk = str(no), gun, o
        return ilk

    q = max(donem)
    x = bul(q)
    if x is None:
        return {"donem": list(q), "no": str(max(donem[q])[1]), "tarih": max(donem[q])[0], "son": None, "yil": None, "gecen": None}
    no, gun, son = x
    d = date.fromisoformat(son["bitis"])
    once = date(d.year - 1, d.month, 29 if (d.month, d.year % 4) == (2, 1) else min(d.day, 28) if d.month == 2 else d.day).isoformat()
    # Şirket "Konsolide Olmayan" iken konsolideye geçmiş ya da etiketi değiştirmiş olabilir (TRALT, JANTS): son raporun
    # önceki dönem sütunu o raporun rakamıyla aynıysa (ya da TÜFE oranı kadar büyükse) aynı tabandır.
    yil = bul((q[0] - 1, 4), son, son["bil0_tarih"], lambda o: _bagli(son, o, (son.get("bil0") or {}).get("ozkaynak_toplam"), (o.get("bil") or {}).get("ozkaynak_toplam")))
    gecen = bul((q[0] - 1, q[1]), son, once, lambda o: _bagli(son, o, (son.get("kum0") or {}).get("net_toplam"), (o.get("kum") or {}).get("net_toplam"))) if q[1] != 4 else yil
    yil, gecen = (z[2] if z else None for z in (yil, gecen))
    a, b = ((son.get("bil0") or {}).get("ozkaynak_toplam"), ((yil or {}).get("bil") or {}).get("ozkaynak_toplam"))
    if a and b and 500 < a / b < 2000:   # VAKFN 2025 raporu "bin TL" yerine "TL" diye yüklenmiş: rakamlar 1000 kat küçük
        yil = _olcekle(yil, 1000.0)
        gecen = yil if q[1] == 4 else gecen
    return {"donem": list(q), "no": no, "tarih": gun, "son": son, "yil": yil, "gecen": gecen}


# ---------------------------------------------------------------- depo ve toplu alma

def depo_oku(yol: Path = DEPO) -> dict:
    """Saklanan raporlar; canlı depo yoksa ya da bozuksa depodaki ilk tarama (ILK)."""
    for y in (yol, ILK) if yol == DEPO else (yol,):
        try:
            ham = y.read_bytes()
            d = json.loads(gzip.decompress(ham) if y.suffix == ".gz" else ham)
            if isinstance(d, dict) and isinstance(d.get("rapor"), dict):
                return d
        except (OSError, ValueError, EOFError):
            continue
    return {}


def topla(kodlar: list[str], yol: Path = DEPO, bugun: date | None = None, sure_sn: float = 900, es_zamanli: int = 2,
          sor=_liste_sor, indir=None) -> dict[str, dict]:
    """Bütün hisselerin KAP raporları: {kod: rapor_sec çıktısı}. Yalnız yeni bildirimi olan hisse indirilir, kalanı depodan.

    KAP'a ulaşılamazsa depodaki raporlarla devam edilir (kontrol sürer). Süre dolarsa kalanlar sonraki koşuya kalır; yeni
    çeyreği okunamayan hisse kontrol()'de "okunamadı" olur, eski rapor yeni rakamın yerine geçmez."""
    from src import tms29

    bugun = bugun or date.today()
    indir = indir or (lambda no: _kisa(dene(lambda: kb.indir(no))))
    depo = depo_oku(yol)
    liste, rapor = depo.get("liste") or {}, depo.get("rapor") or {}
    try:
        bas = date.fromisoformat(depo["tarih"]) - timedelta(days=3) if depo.get("tarih") else bugun - timedelta(days=GERIYE)
        liste = liste_guncelle(json.loads(json.dumps(liste)), bas, bugun, sor)
        depo["tarih"] = bugun.isoformat()
    except Exception as e:
        print(f"[uyari] KAP rapor listesi: {type(e).__name__}: {e}", file=sys.stderr)
    sinir = (bugun - timedelta(days=GERIYE + 60)).isoformat()
    liste = {k: {no: v for no, v in d.items() if str(v[2]) >= sinir} for k, d in liste.items()}
    yeni = [k for k in kodlar if liste.get(k) and (not (rapor.get(k) or {}).get("son") or rapor[k].get("imza") != _imza(liste[k]))]
    if yeni and not tms29.yuklu_mu() and not tms29.yukle():
        print("[uyari] TÜFE yüklenemedi, yeni KAP raporları bu koşuda okunmuyor", file=sys.stderr)   # yanlış eşleşme saklanmasın
        yeni = []
    bitis, hata = time.monotonic() + sure_sn, [0]

    def bir(k):
        if time.monotonic() > bitis or hata[0] >= 5:      # KAP bağlantıyı kesiyorsa (bir adresten ~200 sayfa) kalanı yarına
            return k, None
        try:
            r = rapor_sec(liste[k], indir)
            hata[0] = 0
            return k, {**r, "imza": _imza(liste[k])} if r else None
        except Exception as e:
            hata[0] += 1
            print(f"[uyari] {k} KAP raporu: {type(e).__name__}: {e}", file=sys.stderr)
            return k, None
    with ThreadPoolExecutor(es_zamanli) as h:
        for k, r in h.map(bir, yeni):
            if r and (r.get("son") or not (rapor.get(k) or {}).get("son")):
                rapor[k] = r
    depo.update(liste={k: d for k, d in liste.items() if d}, rapor=rapor)
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(depo, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    print(f"[kap] {len(kodlar)} hisse, yeni bildirimi olan {len(yeni)}, raporu olan {sum(bool(v.get('son')) for v in depo['rapor'].values())}", flush=True)
    return rapor


def _imza(raporlar: dict) -> str:
    """Hissenin son bildirimleri değişti mi? En yeni bildirim no + sayısı."""
    return f"{max(map(int, raporlar))}-{len(raporlar)}"
