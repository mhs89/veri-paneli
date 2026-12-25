"""Büyük anlaşma sonrası fiyat ölçümü, 1. adım: KAP listeleri ve bildirim metinleri (ölçüm ön kaydı: on_kayit.yaml, anlasma_fiyat).

    python -m src.anlasma_fiyat_veri 7      # 100 parçanın 7.si (0 = 25.12.2016'dan başlayan ~36 gün)
Yalnız okur, getiri hesaplamaz. Çıktı: cikti/kap_<n>.json {oda: [...], fr: {kod: {no: [yıl, çeyrek, gün]}}}
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

from src import kap_anlasma as ka, kap_denetimi as kd

BAS, BIT, PARCA_SAYISI = date(2016, 12, 25), date(2026, 12, 24), 100   # KAP bir adresten ~200 sayfadan sonra kesiyor: küçük parça


def aralik(n: int) -> tuple[date, date]:
    g = (BIT - BAS).days + 1
    return BAS + timedelta(days=g * n // PARCA_SAYISI), BAS + timedelta(days=g * (n + 1) // PARCA_SAYISI - 1)


def main(n: int) -> None:
    a, son = aralik(n)
    ham, x = [], a
    while x <= son:
        y = min(x + timedelta(days=11), son)
        ham += ka._liste_sor(x, y)
        x = y + timedelta(days=1)
    gorulen, liste = set(), []
    for h in ham:
        no, z = ka.no_bul(h["url"]), ka._zaman(h["tarih_saat"])
        if no and z and no not in gorulen and ka.tur(h["baslik"]):
            gorulen.add(no)
            liste.append({"no": no, "kodlar": h["kodlar"], "baslik": h["baslik"], "zaman": z.isoformat()})
    fr = kd.liste_guncelle({}, a, son)

    basla, SURE = time.time(), 900

    def oku(b):
        if time.time() - basla > SURE:      # KAP yanıt vermiyorsa eldekini yaz, kalanı sonraki koşu okusun
            b["metin"], b["hata"] = "", "sure"
            return
        try:
            b["metin"] = ka.bildirim_metni(ka._getir(b["no"], deneme=2))
        except Exception as e:
            b["metin"], b["hata"] = "", type(e).__name__
        time.sleep(0.7)

    with ThreadPoolExecutor(2) as h:
        list(h.map(oku, liste))
    for _ in range(4):                      # KAP arada keser: kalanlar için bekleyip yeniden
        kalan = [b for b in liste if not b["metin"]]
        if not kalan or time.time() - basla > SURE - 90:
            break
        time.sleep(90)
        for b in kalan:
            oku(b)
    Path("cikti").mkdir(exist_ok=True)
    Path(f"cikti/kap_y{n}.json").write_text(json.dumps({"oda": liste, "fr": fr}, ensure_ascii=False))
    print(f"OZET {n} {a}..{son}: özel durum {len(ham)}, anlaşma türü {len(liste)}, okunamayan "
          f"{sum(not b['metin'] for b in liste)}, finansal rapor {sum(map(len, fr.values()))}; {datetime.now():%H:%M}")


if __name__ == "__main__":
    main(int(sys.argv[1]))
