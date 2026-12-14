"""'Neden düştü / yükseldi?' ayrıştırması (kurallarla; yapay zekâ yok). Yalnızca bilgi; kararı ETKİLEMEZ.

Hissenin seçilen dönemdeki getirisi üç parçaya ayrılır:
    piyasa  = beta × BIST 100 getirisi            (beta: son 1 yıl günlük getirilerden)
    sektör  = sektördeki diğer hisselerin ortanca (medyan) getirisi − BIST 100 getirisi
              (ortanca: tek bir aşırı hareketli emsal sektör payını çarpıtmasın)
    emtia/makro = sektöre özgü emtia ve makro serilerinin ölçülen katkısı (src/faktor_ayristirma.py; ör. TUPRS için
                  Brent ve dizel marjı, havayolları için Brent). Haftalık regresyonla ölçülür; ilişki zayıfsa
                  "açıklanamadı" denir ve katkı sayılmaz. Günlük dönemde ölçülmez.
    şirkete özel = toplam − piyasa − sektör − emtia/makro
Yanına dış etkenler (petrol, dolar, altın; sektöre göre yönüyle), hacim (dönem ortalaması / önceki 50 gün)
ve dönemdeki olaylar (KAP, haber başlıkları, kurum hedef değişiklikleri) eklenir; tek satırlık özet üretilir.

    from src import hareket_analizi as ha
    ha.analiz(hisse_df, endeks_df, emsal_kapanislari, dis_etkenler, olaylar, gun=1, sektor="Ulaştırma")
"""
from __future__ import annotations

import math

import pandas as pd

DONEMLER = {"Günlük": 1, "Haftalık": 5, "Aylık": 21, "3 Aylık": 63, "6 Aylık": 126, "1 Yıllık": 250}
# Dönem uzunluğuna göre "belirgin hareket" eşiği
ESIK = {1: 0.015, 5: 0.03, 21: 0.06, 63: 0.10, 126: 0.15, 250: 0.20}

# Sektörün dış etkene duyarlılığı: +1 aynı yönde, -1 ters yönde etkilenir
SEKTOR_DIS_ETKEN = {
    "Ulaştırma": {"Brent petrol": -1, "Dolar/TL": +1},
    "Turizm": {"Dolar/TL": +1},
    # "Kimya, petrol, plastik" bilinçli olarak yok: petrol pahalanınca rafineri kazanabilir ama PETKM, SASA ve
    # lastik şirketlerinin hammadde maliyeti artar; tek yön yazmak yanıltır (sistematik hata denetimi 08.12.2026).
    "Metal ana": {"Dolar/TL": +1},
    "Metal eşya, makine": {"Dolar/TL": +1},
    "Tekstil": {"Dolar/TL": +1},
    "Taş, toprak (çimento)": {"Dolar/TL": +1},
    "Kağıt, basım": {"Dolar/TL": +1},
    "Banka": {"Dolar/TL": -1},
    "Finansal kiralama/faktoring": {"Dolar/TL": -1},
    "GYO": {"Dolar/TL": -1},
}

# Dış etkenin şirkete neden olumlu/olumsuz olduğu, kısa ve sade: (etken, duyarlılık) -> (artınca, düşünce)
DIS_ETKEN_NEDENI = {
    ("Brent petrol", -1): ("yakıt maliyeti artar", "yakıt maliyeti düşer"),
    ("Dolar/TL", +1): ("döviz gelirleri TL'de büyür", "döviz gelirleri TL'de küçülür"),
    ("Dolar/TL", -1): ("kur artışı finansman maliyetini artırır", "kur yatıştı, finansman baskısı azalır"),
}


def dis_etken_metni(d: dict) -> str:
    """'Brent petrol -%18,3 (şirkete olumlu: yakıt maliyeti düşer)' biçiminde."""
    metin = f"{d['ad']} {_yuzde(d['degisim'])}"
    if d.get("etki"):
        metin += f" (şirkete {d['etki']}" + (f": {d['neden']}" if d.get("neden") else "") + ")"
    return metin


# Olayların önemi (genel kural, tüm hisseler ve dönemler için). Başlıkta geçen ifadeye göre; ilk eşleşen geçerli.
# Yüksek puan = fiyatı açıklayabilecek şirket haberi. "sonuc": fiyat hareketinin SONUCU olan otomatik
# bildirimler (devre kesici vb.); neden sayılmaz, yalnızca kaç kez olduğu söylenir.
OLAY_KURALLARI = [  # (başlıkta aranan ifadeler, önem, kısa ad); sıra önemli: ilk eşleşen geçerli
    (("esas sözleşme",), 45, "Esas sözleşme değişikliği"),
    (("borçlanma aracı", "tahvil", "bono", "kira sertifikası", "ihraç tavanı", "itfa", "kupon"), 42,
     "Borçlanma aracı"),
    (("kurumsal yönetim",), 30, "Kurumsal yönetim"),
    (("finansal rapor", "faaliyet raporu", "finansal tablo", "bilanço"), 100, "Finansal rapor"),
    (("geri alım", "geri alim", "geri alın", "geri alin"), 92, "Pay geri alımı"),
    (("sermaye artırım", "sermaye artirim", "bedelsiz", "bedelli", "sermayenin artırılması"), 88, "Sermaye artırımı"),
    (("kar payı", "kâr payı", "kar dağıtım", "kâr dağıtım", "temettü", "nakit ödeme"), 82, "Kâr payı"),
    (("birleşme", "devralma", "bölünme", "satın alma", "pay satın", "iştirak"), 80, "Birleşme / devralma"),
    (("tedbir", "brüt takas", "kredili işlem", "açığa satış", "vbts", "tek fiyat"), 76, "Borsa tedbiri"),
    (("yeni iş ilişkisi", "sözleşme", "ihale", "sipariş", "yeni yatırım", "yatırım teşvik"), 72, "Yeni iş / sözleşme"),
    (("özel durum",), 66, "Özel durum açıklaması"),
    (("pay alım satım", "ortaklık yapısı", "pay satış", "payların satışı", "hissedar"), 60, "Ortak / yönetici işlemi"),
    (("kredi derecelendirme", "derecelendirme notu"), 55, "Kredi notu"),
    (("genel kurul",), 50, "Genel kurul"),
]
# Fiyat hareketinin sonucu olan ya da birçok şirkete aynı gün giden genel duyurular: neden sayılmaz
SONUC_IFADELERI = ("devre kesici",)
GENEL_DUYURULAR = ("işlem yasağı nedeniyle pay duyurusu", "viop", "işlem iptali", "ek süre talep", "işlem gören tipe dönüşüm", "bistech",
                   "kamuyu aydınlatma platformu duyurusu", "fiili dolaşım", "endekslerde kullanılan",
                   "pay piyasası alım satım sistemi")
TUR_ONEM = {"haber": 30}
# Kurum hedef fiyatı güncellemeleri çoğu zaman fiyatı İZLER (fiyat yükselince hedef de yükseltilir); hareketin
# nedeni sayılmaz, "önemli olaylar"a girmez, yalnızca kaç kez güncellendiği söylenir (kullanıcı geri bildirimi, 09.12.2026).
KURUM_ONEM = 20
# Sektör payı için en az bu kadar benzer hisse gerekir; daha azında ortanca tek tük şirkete bağlı kalır
MIN_EMSAL = 3


def _kucuk(metin: str) -> str:
    return str(metin or "").replace("İ", "i").replace("I", "ı").lower()


# Haber değil, sıradan fiyat/grafik/yorum sayfası başlıkları (Mustafa 14.12.2026, KTLEV "hisse fiyatı bugün |
# KTLEV/TRY canlı grafik ve haberler" olay sayılıyordu). Küçük harfle aranır; eşleşen haber olaya girmez.
FIYAT_SAYFASI = ("fiyatı bugün", "fiyati bugün", "canlı grafik", "canli grafik", "hisse yorum",
                 "hisse senedi fiyatı", "fiyat ve grafik", "fiyatı ve grafiği", "anlık fiyat", "fiyatı ne kadar",
                 "hisse analizi ve yorum", "teknik analiz ve yorum", "stock price today", "live chart")


def fiyat_sayfasi_mi(baslik: str | None) -> bool:
    b = _kucuk(baslik) + " "
    return any(i in b for i in FIYAT_SAYFASI)


# Aracı kurum akışı başlıkları (Mustafa 14.12.2026): "BofA aldı", "en çok alan kurum" gibi haberlerle gelen
# yükseliş kısa vadeli işlem olabilir. Yalnız etiket; AKD verisi lisanslı olduğu için geçmiş testi yapılmadı.
ARACI_KURUMLAR = ("bofa", "bank of america", "merrill", "citi", "morgan stanley", "jp morgan", "jpmorgan", "goldman",
                  "deutsche", "hsbc", "ubs", "barclays", "wood", "yabancı kurum", "yabancı aracı", "aracı kurum")
ALIM_IFADELERI = ("aldı", "alım", "topladı", "net alıcı", "alıcı oldu", "alıcı tarafta", "ekledi")
ARACI_KALIP = ("en çok alan", "en çok alım yapan", "en fazla alan", "akd", "aracı kurum dağılımı", "takas analizi",
               "net alıcı kurum")
KISA_VADE_NOTU = "kısa vadeli işlem olabilir"


def araci_kurum_basligi_mi(baslik: str | None) -> bool:
    b = " " + _kucuk(baslik) + " "
    if any(k in b for k in ARACI_KALIP):
        return True
    return any(k in b for k in ARACI_KURUMLAR) and any(a in b for a in ALIM_IFADELERI)


def olay_siniflandir(o: dict) -> dict:
    """Olaya önem puanı, kısa ad ve 'sonuç' (otomatik bildirim) işareti ekler."""
    baslik = _kucuk(o.get("baslik"))
    if o.get("tur") != "kap" and fiyat_sayfasi_mi(o.get("baslik")):
        return {**o, "onem": 0, "etiket": "Fiyat sayfası", "sonuc": True}
    if o.get("tur") == "haber" and araci_kurum_basligi_mi(o.get("baslik")):
        return {**o, "onem": TUR_ONEM["haber"], "etiket": None, "sonuc": False, "kisa_vade": True}
    if o.get("tur") == "kap":
        if any(i in baslik for i in SONUC_IFADELERI):
            return {**o, "onem": 0, "etiket": "Devre kesici", "sonuc": True}
        if any(i in baslik for i in GENEL_DUYURULAR):
            return {**o, "onem": 1, "etiket": "Genel duyuru", "sonuc": True}
        for ifadeler, onem, ad in OLAY_KURALLARI:
            if any(i in baslik for i in ifadeler):
                return {**o, "onem": onem, "etiket": ad, "sonuc": False}
        return {**o, "onem": 35, "etiket": "KAP bildirimi", "sonuc": False}
    if o.get("tur") == "kurum":
        return {**o, "onem": KURUM_ONEM, "etiket": "Kurum hedefi", "sonuc": False, "takip": True}
    return {**o, "onem": TUR_ONEM.get(o.get("tur"), 30), "etiket": None, "sonuc": False}


def _zaman(o: dict) -> float:
    return pd.Timestamp(o["tarih"]).timestamp() if o.get("tarih") is not None else 0.0


def onemli_olaylar(olaylar: list[dict], adet: int = 3) -> list[dict]:
    """Neden olabilecek en önemli olaylar (aynı türden yalnızca en yenisi), önem sonra yenilik sırasıyla."""
    secilen, gorulen = [], set()
    for o in olaylar:
        if o.get("sonuc") or o.get("takip") or o.get("tur") == "kurum":
            continue
        anahtar = o.get("etiket") or o.get("baslik")
        if anahtar in gorulen:
            continue
        gorulen.add(anahtar)
        secilen.append(o)
        if len(secilen) == adet:
            break
    return secilen


def _olay_metni(o: dict) -> str:
    t = o.get("tarih")
    tarih = f"{pd.Timestamp(t):%d.%m} " if t is not None else ""
    baslik = str(o.get("baslik", "")).rstrip(".")
    if baslik.startswith("KAP: "):
        baslik = baslik[5:]
    return f"{tarih}{baslik}" + (f" ({KISA_VADE_NOTU})" if o.get("kisa_vade") else "")


def kisa_vade_notu(olaylar: list[dict], toplam: float) -> str:
    """Yükselişte aracı kurum alımı başlığı varsa tek cümlelik uyarı (bilgi, test edilmedi)."""
    if toplam <= 0 or not any(o.get("kisa_vade") for o in olaylar):
        return ""
    return (" Dönemde aracı kurum alımı haberi var; bu tür alımlarla gelen yükseliş kısa vadeli işlem olabilir "
            "(geçmişte ölçülmedi, yalnız bilgi).")


def _getiri(kapanis: pd.Series, gun: int) -> float | None:
    k = kapanis.dropna()
    if len(k) <= gun:
        # 1 yıllık veride işlem günü sayısı tatillerle biraz eksik kalabilir: %95'i varsa ilk gün kullanılır
        if gun < 100 or len(k) < gun * 0.95:
            return None
        return _getiri(k, len(k) - 1)
    v = float(k.iloc[-1] / k.iloc[-1 - gun] - 1)
    return None if math.isnan(v) or math.isinf(v) else v


def beta(hisse: pd.Series, endeks: pd.Series, gun: int = 250) -> float | None:
    birlesik = pd.concat([hisse.pct_change(), endeks.pct_change()], axis=1, join="inner").dropna().tail(gun)
    if len(birlesik) < 40:
        return None
    var = birlesik.iloc[:, 1].var()
    if not var:
        return None
    b = float(birlesik.iloc[:, 0].cov(birlesik.iloc[:, 1]) / var)
    return max(min(b, 3.0), -1.0)


def hacim_orani(gunluk: pd.DataFrame, gun: int) -> float | None:
    if "Volume" not in gunluk:
        return None
    h = gunluk["Volume"].dropna()
    if len(h) < gun + 20:
        return None
    once = h.iloc[-gun - 50:-gun] if len(h) >= gun + 50 else h.iloc[:-gun]
    ort = once.mean()
    return float(h.iloc[-gun:].mean() / ort) if ort else None


def _yuzde(v: float | None) -> str:
    return "–" if v is None else f"%{v * 100:+.1f}".replace(".", ",").replace("%+", "+%").replace("%-", "-%")


def reel_getiri(toplam: float | None, enflasyon: float | None, gun: int) -> float | None:
    """6 ay ve üstü dönemlerde enflasyondan arındırılmış getiri (yıllık TÜFE dönem uzunluğuna oranlanır)."""
    if toplam is None or enflasyon is None or gun < 126:
        return None
    return (1 + toplam) / (1 + enflasyon) ** (gun / 250) - 1


def _oran(v: float) -> str:
    """İşaretsiz yüzde: '%26,5'."""
    return f"%{abs(v) * 100:.1f}".replace(".", ",")


def emtia_payi(hisse_kapanis: pd.Series, endeks: pd.DataFrame | None, faktorler: dict[str, dict] | None,
               gun: int, kontrol: pd.Series | None = None) -> tuple[dict | None, dict | None]:
    """(emtia parçası, ayrıştırma sonucu). Faktör tanımlı değilse (None, None)."""
    from src import faktor_ayristirma as fa
    if not faktorler:
        return None, None
    if gun < 5:
        return ({"ad": "Emtia/makro", "deger": None, "kisa": "",
                 "aciklama": "Günlük dönemde ölçülmez: Borsa İstanbul ile emtia piyasaları farklı saatlerde kapanır."},
                None)
    k = hisse_kapanis.dropna()
    bit = k.index[-1]
    bas = k.index[max(len(k) - 1 - gun, 0)]
    try:
        sonuc = fa.ayristir(k, endeks["Close"] if endeks is not None and not endeks.empty else None,
                            faktorler, pd.Timestamp(bas), pd.Timestamp(bit), kontrol=kontrol)
    except Exception as e:
        import sys
        print(f"[uyari] emtia/makro ayrıştırma: {type(e).__name__}: {e}", file=sys.stderr)
        sonuc = None
    deger = sonuc["toplam_katki"] if sonuc and sonuc["anlamli"] else None
    return ({"ad": "Emtia/makro", "deger": deger, "kisa": fa.kisa_metin(sonuc),
             "aciklama": fa.ozet_metni(sonuc)}, sonuc)


def analiz(hisse: pd.DataFrame, endeks: pd.DataFrame | None, emsaller: dict[str, pd.Series] | None = None,
           dis_etkenler: dict[str, pd.Series] | None = None, olaylar: list[dict] | None = None,
           gun: int = 1, sektor: str | None = None, enflasyon: float | None = None,
           faktorler: dict[str, dict] | None = None, emsal_notu: str | None = None) -> dict:
    k = hisse["Close"]
    toplam = _getiri(k, gun)
    if toplam is None:
        return {"ozet": "Bu dönem için yeterli fiyat verisi yok.", "toplam": None, "parcalar": [], "dis": [],
                "olaylar": [], "hacim": None}
    r_m = _getiri(endeks["Close"], gun) if endeks is not None and not endeks.empty else None
    b = beta(k, endeks["Close"]) if r_m is not None else None
    piyasa = (b if b is not None else 1.0) * r_m if r_m is not None else 0.0

    emsaller = {e: s for e, s in (emsaller or {}).items() if s is not None}
    emsal_getirileri = [g for g in (_getiri(s, gun) for s in emsaller.values()) if g is not None]
    yeterli = len(emsal_getirileri) >= MIN_EMSAL
    r_s = float(pd.Series(emsal_getirileri).median()) if yeterli else None
    sektor_payi = (r_s - (r_m or 0.0)) if r_s is not None else 0.0
    kontrol = None
    if yeterli and faktorler:
        from src import faktor_ayristirma as fa
        try:
            kontrol = fa.emsal_ortanca_endeksi(emsaller)
        except Exception:
            kontrol = None
    emtia, emtia_sonuc = emtia_payi(k, endeks, faktorler, gun, kontrol)
    emtia_deger = (emtia or {}).get("deger") or 0.0
    ozel = toplam - piyasa - sektor_payi - emtia_deger

    parcalar = [
        {"ad": "Piyasa", "deger": piyasa,
         "aciklama": (f"BIST 100 {_yuzde(r_m)}" + (f", beta {b:.2f}".replace(".", ",") if b is not None else ""))
         if r_m is not None else "Endeks verisi yok"},
        {"ad": "Sektör", "deger": sektor_payi,
         "aciklama": f"{len(emsal_getirileri)} benzer hissenin ortancası {_yuzde(r_s)}" if r_s is not None
         else emsal_notu or (f"Yalnızca {len(emsal_getirileri)} benzer büyüklükte hisse var; sektör payı hesaplanmadı"
                             if emsal_getirileri else "Benzer büyüklükte emsal yok; sektör payı hesaplanmadı")},
    ]
    if emtia:
        parcalar.append(emtia)
    parcalar.append({"ad": "Şirkete özel", "deger": ozel,
                     "aciklama": "Piyasa, sektör ve ölçülen emtia/makro etkisiyle açıklanamayan kısım" if emtia
                     else "Piyasa ve sektörle açıklanamayan kısım"})

    dis = []
    duyarlilik = SEKTOR_DIS_ETKEN.get(sektor or "", {})
    for ad, seri in (dis_etkenler or {}).items():
        g = _getiri(seri, gun)
        if g is None:
            continue
        yon = duyarlilik.get(ad)
        etki = neden = None
        if yon and abs(g) >= ESIK[gun] / 2:
            etki = "olumlu" if g * yon > 0 else "olumsuz"
            nedenler = DIS_ETKEN_NEDENI.get((ad, yon))
            neden = (nedenler[0] if g > 0 else nedenler[1]) if nedenler else None
        dis.append({"ad": ad, "degisim": g, "etki": etki, "neden": neden})

    hacim = hacim_orani(hisse, gun)
    # Önem sırası (finansal rapor, geri alım, sermaye artırımı ... ; devre kesici gibi otomatik bildirimler
    # en sonda), aynı önemde yeniden eskiye
    olaylar = sorted((olay_siniflandir(o) for o in olaylar or []), key=lambda o: (-o["onem"], -_zaman(o)))
    baglam = zirve_baglami(k, toplam)
    return {"toplam": toplam, "parcalar": parcalar, "dis": dis, "hacim": hacim, "olaylar": olaylar,
            "onemli": onemli_olaylar(olaylar), "baglam": baglam, "emtia": emtia_sonuc,
            "ozet": ozet_cumlesi(toplam, parcalar, dis, hacim, olaylar, gun, baglam, r_m, enflasyon)
            + (f" {makro}" if (makro := makro_duyarlilik(k, endeks["Close"] if endeks is not None and not endeks.empty
                                                          else None, dis_etkenler)) else ""),
            "reel": reel_getiri(toplam, enflasyon, gun)}


# Makro duyarlılık cümlesi: (etken, varsayılan şok, cümledeki ifade). Türkiye faizi için haftalık geçmiş seri yok,
# bu yüzden şimdilik eklenmedi (12.12.2026).
MAKRO_SOK = (("Brent petrol", -0.10, "Brent %10 düşünce"), ("Dolar/TL", 0.10, "dolar %10 artınca"))
MAKRO_MIN_HAFTA = 40


def makro_duyarlilik(kapanis: pd.Series, endeks: pd.Series | None, dis_etkenler: dict[str, pd.Series] | None
                     ) -> str | None:
    """Tek cümle, yalnız bilgi: haftalık getirilerle (piyasa etkisi ayrılarak) hisse Brent ve dolar hareketine
    geçmişte ortalama ne kadar tepki verdi. Yalnız |t| >= 2 olan etken yazılır; hiçbiri değilse None."""
    from src import faktor_ayristirma as fa
    if not dis_etkenler or kapanis is None or kapanis.dropna().empty:
        return None
    try:
        y = fa.haftalik(kapanis).pct_change()
        m = fa.haftalik(endeks).pct_change() if endeks is not None and not endeks.dropna().empty else None
    except Exception:
        return None
    parcalar = []
    for ad, sok, ifade in MAKRO_SOK:
        seri = dis_etkenler.get(ad)
        if seri is None or seri.dropna().empty:
            continue
        try:
            f = fa.haftalik(seri).pct_change()
        except Exception:
            continue
        df = pd.concat([y, f] + ([m] if m is not None else []), axis=1, join="inner").dropna()
        df = df[~df.isin([float("inf"), float("-inf")]).any(axis=1)]
        if len(df) < MAKRO_MIN_HAFTA:
            continue
        sonuc = fa._ols(df.iloc[:, 0].to_numpy(), df.iloc[:, 1:].to_numpy())
        b, t = float(sonuc["beta"][0]), float(sonuc["t"][0])
        if math.isnan(t) or abs(t) < fa.T_ESIK:
            continue
        parcalar.append(f"{ifade} ortalama {_yuzde(b * sok)}")
    if not parcalar:
        return None
    ayrim = ", piyasa etkisi ayrılınca" if m is not None else ""
    return (f"Makro duyarlılık: son 1 yılın haftalık hareketlerine göre{ayrim} hisse " + " ve ".join(parcalar)
            + " hareket etti (geçmiş ilişki, yalnız bilgi).")


def zirve_baglami(kapanis: pd.Series, toplam: float | None, gun: int = 126) -> str | None:
    """Yükselişte: son 6 ayın zirvesinin çok altındaysa 'toparlanma' bağlamı (sert düşüşten dönüş)."""
    k = kapanis.dropna().tail(gun)
    if toplam is None or toplam <= 0 or len(k) < 40:
        return None
    zirve, son = float(k.max()), float(k.iloc[-1])
    uzaklik = son / zirve - 1
    if uzaklik > -0.30:
        return None
    dip = float(k[k.index >= k.idxmax()].min())
    zirve_tr = f"{zirve:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return (f"Sert düşüşten toparlanma: 6 ayın zirvesinden ({zirve_tr}) dibe {_yuzde(dip / zirve - 1)} indi, "
            f"dipten {_yuzde(son / dip - 1)} döndü; zirveye göre hâlâ {_yuzde(uzaklik)}.")


def kurum_notu(olaylar: list[dict], toplam: float) -> str:
    """Kurum hedef güncellemelerini neden saymadan, kaç kez ve hangi yönde olduklarıyla anar."""
    kurum = [o for o in olaylar if o.get("tur") == "kurum"]
    if not kurum:
        return ""
    yon = "yükselişin" if toplam > 0 else "düşüşün"
    return (f" Kurumlar bu dönemde {len(kurum)} hedef fiyat yayımladı; hedefler çoğu zaman fiyatı izler, "
            f"{yon} nedeni değil sonucu olabilir.")


def ozet_cumlesi(toplam: float, parcalar: list[dict], dis: list[dict], hacim: float | None,
                 olaylar: list[dict], gun: int, baglam: str | None = None,
                 piyasa_getiri: float | None = None, enflasyon: float | None = None) -> str:
    hareketin = "Düşüşün" if toplam < 0 else "Yükselişin"
    esik = ESIK.get(gun, 0.02)
    fark = (toplam - piyasa_getiri) if piyasa_getiri is not None else None
    ozel = next((p["deger"] for p in parcalar if p["ad"] == "Şirkete özel"), None)
    emtia = next((p for p in parcalar if p["ad"] == "Emtia/makro"), None)
    parcalar = [p for p in parcalar if p.get("deger") is not None]
    if abs(toplam) < esik and fark is not None and abs(piyasa_getiri) >= esik and abs(fark) >= esik:
        # Hisse yerinde ama piyasa belirgin hareket etmiş: asıl haber göreli performans
        hisse_metni = f"yerinde durdu ({_yuzde(toplam)})" if gun < 126 else f"yalnızca {_yuzde(toplam)} değişti"
        if piyasa_getiri < 0:
            cumle = (f"Piyasa {_oran(piyasa_getiri)} düşerken hisse {hisse_metni}; "
                     f"piyasadan {_oran(fark)} daha iyi.")
        else:
            cumle = (f"Piyasa {_oran(piyasa_getiri)} yükselirken hisse "
                     f"{f'yerinde saydı ({_yuzde(toplam)})' if gun < 126 else f'yalnızca {_yuzde(toplam)} değişti'}; "
                     f"piyasanın {_oran(fark)} gerisinde.")
        if ozel is not None and ozel * fark > 0 and abs(ozel) >= esik:
            cumle += (f" Şirkete özel güç {_yuzde(ozel)}." if ozel > 0
                      else f" Şirkete özel zayıflık {_yuzde(ozel)}.")
            onemli = onemli_olaylar([o if "onem" in o else olay_siniflandir(o) for o in olaylar])
            if onemli:
                cumle += " Dönemdeki önemli olaylar: " + "; ".join(_olay_metni(o) for o in onemli) + "."
        etkili = [d for d in dis if d["etki"] and (d["etki"] == "olumlu") == (fark > 0)]
        if etkili:
            cumle += " Dış etken: " + ", ".join(dis_etken_metni(d) for d in etkili) + "."
    elif abs(toplam) < esik:
        cumle = (f"Belirgin bir hareket yok ({_yuzde(toplam)})." if gun < 126 else
                 f"Dönem getirisi {_yuzde(toplam)}; bu süre için sınırlı bir hareket.")
        if emtia and emtia.get("deger") is not None and abs(emtia["deger"]) >= esik / 2:
            cumle += f" Emtia/makro payı {_yuzde(emtia['deger'])} ({emtia['kisa']}); fark diğer etkenlerle dengelendi."
    else:
        # Toplamla aynı yöndeki en büyük parça
        ayni_yon = [p for p in parcalar if p["deger"] * toplam > 0]
        baskin = max(ayni_yon or parcalar, key=lambda p: abs(p["deger"]))
        pay = abs(baskin["deger"]) / abs(toplam) if toplam else 0
        nicelik = "çoğu" if pay >= 0.6 else "önemli kısmı"
        if baskin["ad"] == "Şirkete özel":
            onemli = onemli_olaylar([o if "onem" in o else olay_siniflandir(o) for o in olaylar])
            if onemli:
                cumle = (f"{hareketin} ({_yuzde(toplam)}) {nicelik} şirkete özel. Dönemdeki önemli olaylar: "
                         + "; ".join(_olay_metni(o) for o in onemli) + ".")
            else:
                cumle = (f"{hareketin} ({_yuzde(toplam)}) {nicelik} şirkete özel; bu dönemde hareketi açıklayan "
                         "KAP bildirimi veya haber bulunamadı.")
            cumle += kurum_notu(olaylar, toplam)
            if not any(o.get("kisa_vade") for o in onemli):
                cumle += kisa_vade_notu([o if "onem" in o else olay_siniflandir(o) for o in olaylar], toplam)
        elif baskin["ad"] == "Emtia/makro":
            cumle = f"{hareketin} ({_yuzde(toplam)}) {nicelik} emtia/makro kaynaklı ({baskin['kisa']})."
        elif baskin["ad"] == "Piyasa":
            cumle = f"{hareketin} ({_yuzde(toplam)}) {nicelik} piyasa kaynaklı ({baskin['aciklama']})."
        else:
            cumle = f"{hareketin} ({_yuzde(toplam)}) {nicelik} sektör kaynaklı ({baskin['aciklama']})."
        if emtia and baskin["ad"] != "Emtia/makro":
            if emtia.get("deger") is not None and abs(emtia["deger"]) >= esik / 2:
                cumle += f" Emtia/makro payı {_yuzde(emtia['deger'])} ({emtia['kisa']})."
            elif emtia.get("deger") is None and gun >= 5:
                cumle += " Emtia/makro etkisi bu dönem için açıklanamadı (ilişki zayıf)."
        etkili = [d for d in dis if d["etki"] and (d["etki"] == "olumsuz") == (toplam < 0)]
        if etkili and not emtia:
            cumle += " Dış etken: " + ", ".join(dis_etken_metni(d) for d in etkili) + "."
        if fark is not None and abs(fark) >= 2 * esik and fark * toplam < 0:
            cumle += (f" Yine de piyasadan {_oran(fark)} daha iyi." if fark > 0
                      else f" Yine de piyasanın {_oran(fark)} gerisinde.")
    reel = reel_getiri(toplam, enflasyon, gun)
    if reel is not None:
        cumle += (f" Enflasyondan arındırınca yaklaşık {_yuzde(reel)} (yıllık TÜFE {_oran(enflasyon)} varsayımıyla).")
    if baglam:
        cumle += " " + baglam
    devre = sum(1 for o in olaylar if o.get("etiket") == "Devre kesici"
                or "devre kesici" in _kucuk(o.get("baslik")))
    if devre:
        cumle += f" İşlemler {devre} kez devre kesiciyle durdu (sert fiyat hareketinin sonucu, nedeni değil)."
    if hacim is not None and hacim >= 1.5:
        cumle += f" Hacim ortalamanın {hacim:.1f} katı.".replace(".", ",", 1)
    return cumle
