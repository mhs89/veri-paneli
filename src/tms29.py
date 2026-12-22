"""Enflasyon muhasebesi (TMS 29) sonrası çeyreklik rakam türetme.

Sorun: İş Yatırım çeyrek rakamları yıl başından birikimlidir (Q2 = 6 aylık) ve 2023 yıl sonundan itibaren
her rapor KENDİ dönem sonunun satın alma gücüyle yazılır (6 aylık rapor Haziran TL'si, 9 aylık rapor
Eylül TL'si). Bu yüzden tek çeyrek "9 aylık − 6 aylık" diye basitçe çıkarılamaz: 6 aylık rakam önce
Eylül TL'sine taşınmalıdır (TÜFE endeksi oranıyla; TMS 29'un karşılaştırmalı rakamlara uyguladığı
yöntem budur). Aynı hata son 12 ay (TTM) toplamında da var: "bu yıl birikimli + geçen yıl yıllık −
geçen yıl aynı dönem" üç farklı birimde rakam toplar.

Bu tespit serhanyokus/kapsam (MIT) projesinden alındı; kod buradan bağımsız yazıldı.

Kayıt birimi (09.12.2026 bulgusu): İş Yatırım bir dönemi, sonradan o dönemi karşılaştırmalı olarak
yeniden sunan rapordaki rakamla günceller. Arşiv verisinde yıllık büyümeler ancak şu model ile tutarlı çıktı
(diğer modellerde 2023 ve 2026'da reel büyüme sıçrıyor):
  P döneminin rakamı, çekildiği gün P+4 (gelecek yılın aynı çeyreği, TMS 29 dönemi) açıklanmışsa P+4 sonu
  TL'sindedir; açıklanmamış ama P'den sonraki yılın bir raporu açıklanmışsa o son raporun TL'sindedir;
  yoksa kendi dönem sonu TL'sindedir. P+4 2023Q4'ten önceyse (nominal dönem) rakam kendi dönemindedir.
Bu yüzden her rakam önce bu "kayıt biriminden" hedef birime çevrilir. Model config'te değil, BIRIM_MODELI
ile seçilir ("son_rapor" veya eski varsayım "kendi"); src/birim_kesfi.py modelleri gerçek TÜFE ile kıyaslar.
Çekim tarihi bilinmiyorsa bugün varsayılır (canlı veri); arşivde "_cekim" alanı kullanılır.

Kural:
- Hedef çeyrek TMS 29 dönemindeyse (2023Q4 ve sonrası) her bileşen hedef çeyreğin sonundaki TL'ye
  çevrilir: değer × TÜFE(hedef çeyrek sonu) / TÜFE(bileşenin çeyrek sonu).
- Hedef çeyrek 2023Q4 öncesindeyse (nominal muhasebe) eski basit hesap kullanılır.
- Seride "_nominal" varsa (enflasyon muhasebesi uygulamayan şirket, src/nominal.py) hiçbir bileşen çevrilmez: tek
  çeyrek ve son 12 ay KAP'taki rakamların düz farkı ve toplamıdır.
- Geçiş dönemi (2023Q4 tek çeyreği, 2024Q1-Q3 son 12 ayı) nominal ile endekslenmiş rakamları karıştırır;
  sonuç yaklaşıktır (gecis_mi ile işaretlenir).
- TÜFE endeksi yüklenmemişse (ağ yok) eski basit hesaba düşülür ve `duzeltilmeyen` sayacı artar;
  raporlar bunu `durum_notu()` ile yazar.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

import pandas as pd

TMS29_BASLANGIC = (2023, 4)

_ENDEKS: dict[str, float] | None = None     # "2024Q3" -> çeyrek sonu TÜFE endeksi (herhangi bir taban)
_KAYNAK = ""
duzeltilmeyen = 0                            # TÜFE yokken basit hesaba düşülen TMS 29 dönemi hesap sayısı


def anahtar(y: int, c: int) -> str:
    return f"{y}Q{c}"


def onceki(y: int, c: int, n: int = 1) -> tuple[int, int]:
    for _ in range(n):
        y, c = (y, c - 1) if c > 1 else (y - 1, 4)
    return y, c


def tms29_mu(y: int, c: int) -> bool:
    return (y, c) >= TMS29_BASLANGIC


def gecis_mi(y: int, c: int, ttm: bool = False) -> bool:
    """Nominal ve endekslenmiş rakamların karıştığı (yaklaşık sonuçlu) dönem."""
    return (y, c) == (2023, 4) or (ttm and (2024, 1) <= (y, c) <= (2024, 3))


# ----------------------------------------------------------------- TÜFE endeksi
def ceyrek_endeksi(aylik_oran: pd.Series) -> dict[str, float]:
    """Aylık TÜFE oranı (0.03 = %3; indeks ay başı) -> çeyrek sonu endeks seviyesi."""
    s = pd.to_numeric(aylik_oran, errors="coerce").dropna().sort_index()
    if s.empty:
        return {}
    seviye = (1 + s).cumprod()
    seviye.index = pd.to_datetime(seviye.index).to_period("M")
    sonuc = {}
    for donem, deger in seviye.items():
        if donem.month % 3 == 0:
            sonuc[anahtar(donem.year, donem.month // 3)] = float(deger)
    return sonuc


def yillik_degisimden_endeks(yillik_yuzde: pd.Series, tohum_ceyreklik: float = 0.02) -> dict[str, float]:
    """Yalnızca çeyreklik yıllık % değişim varsa (data/oncu/ceyreklik_evds.csv 'TUFE') YAKLAŞIK endeks.

    P(q) = P(q-4) × (1 + yıllık%); ilk dört çeyrek düzgün `tohum_ceyreklik` artışla tohumlanır. Yalnızca
    çevrimdışı etki tahmini içindir; canlı hesapta gerçek aylık TÜFE kullanılır."""
    s = pd.to_numeric(yillik_yuzde, errors="coerce").dropna().sort_index()
    if len(s) < 5:
        return {}
    ilk = str(s.index[0])
    y, c = int(ilk[:4]), int(ilk[-1])
    p: dict[str, float] = {}
    yy, cc = onceki(y, c, 4)
    for k in range(4):
        p[anahtar(yy, cc)] = (1 + tohum_ceyreklik) ** k
        yy, cc = (yy, cc + 1) if cc < 4 else (yy + 1, 1)
    for q, v in s.items():
        q = str(q)
        y, c = int(q[:4]), int(q[-1])
        once = p.get(anahtar(*onceki(y, c, 4)))
        if once is not None:
            p[q] = once * (1 + v / 100)
    return p


def ayarla(endeks: dict[str, float] | None, kaynak: str = "") -> None:
    global _ENDEKS, _KAYNAK
    _ENDEKS = dict(endeks) if endeks else None
    _KAYNAK = kaynak if endeks else ""


def yukle(baslangic: str = "2015-01-01") -> bool:
    """TÜİK aylık TÜFE'yi (borsapy) yükler. Ağ yoksa False; hesaplar basit yönteme düşer."""
    from src import getiri

    aylik = getiri.aylik_tufe(baslangic)
    if aylik is None or aylik.empty:
        print("[uyari] TMS 29: TÜFE alınamadı, çeyreklik rakamlar düzeltilmeden hesaplanacak", file=sys.stderr)
        return False
    ayarla(ceyrek_endeksi(aylik), "TÜİK aylık TÜFE")
    return True


def yuklu_mu() -> bool:
    return bool(_ENDEKS)


def carpan(hedef: tuple[int, int], kaynak: tuple[int, int], endeks: dict[str, float] | None = None) -> float | None:
    """kaynak çeyreğin sonundaki TL'yi hedef çeyreğin sonundaki TL'ye çeviren çarpan."""
    p = endeks if endeks is not None else _ENDEKS
    if not p:
        return None
    a, b = p.get(anahtar(*hedef)), p.get(anahtar(*kaynak))
    return a / b if a and b else None


def durum_notu() -> str:
    if yuklu_mu():
        return (f"TMS 29 dönemi (2023Q4 sonrası) tek çeyrek ve son 12 ay rakamları her bileşen aynı dönem sonu "
                f"TL'sine çevrilerek hesaplandı ({_KAYNAK}).")
    if duzeltilmeyen:
        return ("**Uyarı:** TÜFE alınamadığı için TMS 29 dönemi tek çeyrek ve son 12 ay rakamları farklı tarihlerin "
                "TL'si karıştırılarak (düzeltmesiz) hesaplandı; bu dönemde F/K yüksek, tek çeyrek kâr şişkin görünebilir.")
    return ""


# ----------------------------------------------------------------- kayıt birimi
BIRIM_MODELI = "son_rapor"
ACIKLAMA_GUNU = 70          # çeyrek sonundan bu kadar gün sonra rapor açıklanmış sayılır (konsolide SPK süresi)


def _ceyrek_sonu(y: int, c: int) -> date:
    return (date(y, 12, 31) if c == 4 else date(y, c * 3 + 1, 1) - timedelta(days=1))


def son_rapor(tarih: date) -> tuple[int, int]:
    """tarih itibarıyla açıklanmış (sayılan) en son çeyrek."""
    y, c = tarih.year, 4
    while _ceyrek_sonu(y, c) + timedelta(days=ACIKLAMA_GUNU) > tarih:
        y, c = onceki(y, c)
    return y, c


def kayit_birimi(y: int, c: int, cekim: date | None = None, model: str | None = None,
                 son: tuple[int, int] | None = None) -> tuple[int, int]:
    """(y, c) rakamının, `cekim` gününde kaynaktan alındığında hangi çeyrek sonunun TL'sinde olduğu.

    son: şirketin açıklanmış en son çeyreği biliniyorsa (canlı tablo, ör. src/oranlar.py) takvim tahmini
    (son_rapor) yerine o kullanılır: raporunu geç açıklayan şirkette geçmiş dönemler o son raporun TL'sindedir."""
    model = model or BIRIM_MODELI
    if model == "kendi":
        return y, c
    s = son or son_rapor(cekim or date.today())
    sonraki = (y + 1, c)
    if sonraki < TMS29_BASLANGIC:
        return y, c
    if sonraki <= s:
        return sonraki
    if y < s[0] and tms29_mu(*s):
        return s
    return y, c


def _cekim(seri: dict, y: int, c: int, varsayilan: date | None) -> date | None:
    """Seride '_cekim' ({'2024Q3': '2026-12-09'}) veya tek tarih varsa onu; yoksa varsayılan."""
    k = seri.get("_cekim") if isinstance(seri, dict) else None
    if isinstance(k, dict):
        k = k.get(anahtar(y, c))
    if k:
        return date.fromisoformat(str(k)[:10])
    return varsayilan


# ----------------------------------------------------------------- hesaplar
# ----------------------------------------------------------------- hesaplar
def _al(seri: dict, y: int, c: int):
    v = seri.get(anahtar(y, c)) if seri else None
    return None if v is None or pd.isna(v) else float(v)


def _cevir(deger: float, hedef: tuple[int, int], kaynak: tuple[int, int], endeks,
           birim: tuple[int, int] | None = None) -> float | None:
    """Bileşeni kayıt biriminden hedef birime taşır. Hedef TMS 29 dönemindeyse hedef çeyrek sonu TL'si;
    değilse (nominal hesap) bileşenin kendi dönemi. Endeks yoksa değeri aynen döndürür (sayaçla)."""
    global duzeltilmeyen
    birim = birim or kaynak
    hedef_birim = hedef if tms29_mu(*hedef) else kaynak
    if hedef_birim == birim:
        return deger
    k = carpan(hedef_birim, birim, endeks)
    if k is None:
        if not (endeks if endeks is not None else _ENDEKS):
            duzeltilmeyen += 1
            return deger
        return None          # endeks var ama bu çeyrek eksik: yanlış birimle hesaplamaktansa boş
    return deger * k


def kendi_biriminde(seri: dict, y: int, c: int, endeks: dict[str, float] | None = None,
                    cekim: date | None = None) -> float | None:
    """(y, c) rakamı, o gün bilindiği haliyle: kendi dönem sonu TL'sinde (bilanço kalemleri için)."""
    a = _al(seri, y, c)
    if a is None:
        return None
    return _cevir(a, (y, c), (y, c), endeks, kayit_birimi(y, c, _cekim(seri, y, c, cekim)))


def _bilesen(seri, hedef, kaynak, endeks, cekim):
    v = _al(seri, *kaynak)
    if v is None:
        return None
    if seri.get("_nominal"):   # şirket TMS 29 uygulamıyor (src/nominal.py): birikimli rakamlar KAP'taki haliyle, çevrilmez
        return v
    birim = kayit_birimi(*kaynak, _cekim(seri, *kaynak, cekim))
    return _cevir(v, hedef, kaynak, endeks, birim)


def tek_ceyrek(seri: dict, y: int, c: int, endeks: dict[str, float] | None = None,
               cekim: date | None = None) -> float | None:
    """Birikimli seriden ({'2024Q3': değer}) tek çeyrek değeri, (y, c) sonu TL'siyle.
    cekim: verinin kaynaktan alındığı gün (yoksa seri['_cekim'] ya da bugün)."""
    a = _bilesen(seri, (y, c), (y, c), endeks, cekim)
    if a is None or c == 1:
        return a
    b = _bilesen(seri, (y, c), (y, c - 1), endeks, cekim)
    return None if b is None else a - b


def ttm(seri: dict, y: int, c: int, endeks: dict[str, float] | None = None,
        cekim: date | None = None) -> float | None:
    """Son 12 ay: bu yıl birikimli + geçen yıl yıllık − geçen yıl aynı dönem, hepsi (y, c) sonu TL'siyle."""
    h = (y, c)
    if c == 4:
        return _bilesen(seri, h, h, endeks, cekim)
    p = [_bilesen(seri, h, q, endeks, cekim) for q in ((y, c), (y - 1, 4), (y - 1, c))]
    return None if None in p else p[0] + p[1] - p[2]
