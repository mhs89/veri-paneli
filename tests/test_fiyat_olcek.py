import pandas as pd

from src import adil_aralik as aa
from src import adil_deger as ad
from src import fiyat_olcek as fo


def _r(**k):
    return pd.Series(k, dtype=object)


def test_ekran_ve_oran_fiyati():
    r = _r(kapanis_isy=10.0, piyasa_degeri_mn_tl=1000.0, oran_kaynak="hesap", oran_pd_tl=900e6)
    assert fo.ekran_fiyati(r) == 10.0
    assert abs(fo.oran_fiyati(r) - 9.0) < 1e-9          # oranlar dünkü piyasa değeriyle (9 TL) hesaplandı
    c, p = fo.olcekler(r, 12.0)
    assert abs(c - 12 / 9) < 1e-9 and abs(p - 1.2) < 1e-9
    # İş Yatırım oranı: oran fiyatı = ekran fiyatı; kapanış yoksa hedef / (1 + potansiyel)
    r2 = _r(hedef_isy=15.0, potansiyel_isy=0.5, oran_kaynak="isy")
    assert abs(fo.oran_fiyati(r2) - 10.0) < 1e-9
    # Bilinmiyor ya da imkânsız sıçrama: ölçek yok
    assert fo.olcekler(_r(), 12.0) == (1.0, 1.0)
    assert fo.olcekler(r, 40.0) == (1.0, 1.0)


def _evren(fiyat_ekran):
    s = {}
    for i, (fk, tar) in enumerate([(6, 8), (8, 10), (10, 12), (12, 14), (9, 11)]):
        s[f"GRP{i}"] = dict(sektor="Gıda, içecek", fk=fk, fd_favok=fk * 0.7, fk_tarihsel_ort=tar,
                            fd_favok_tarihsel_ort=tar * 0.7, favok_marji=0.10, piyasa_degeri_mn_tl=1000 * (i + 1),
                            hacim_3a_mn_usd=5, kapanis_isy=10.0)
    # Hedef hisse: F/K 10 ekran fiyatı 10 TL'de (hisse başı kâr 1 TL)
    s["HDF"] = dict(sektor="Gıda, içecek", fk=10.0, fd_favok=7.0, fk_tarihsel_ort=11, fd_favok_tarihsel_ort=7.7,
                    favok_marji=0.10, piyasa_degeri_mn_tl=1000.0, hacim_3a_mn_usd=5, kapanis_isy=fiyat_ekran)
    return pd.DataFrame(s).T.infer_objects()


def test_aralik_bugunku_fiyattan_bagimsiz_kalir():
    """KTLEV türü hata: fiyat çarpandan sonra %20 artınca adil fiyat da %20 kaymamalı (kâr aynı)."""
    ev = _evren(10.0)
    a = aa.hesapla("HDF", ev, 10.0, net_borc_tl=0.0)
    b = aa.hesapla("HDF", ev, 12.0, net_borc_tl=0.0)
    fa_ = next(m for m in a["modeller"] if m["model"] == "F/K")
    fb = next(m for m in b["modeller"] if m["model"] == "F/K")
    assert abs(fa_["fiyatlar"][1] - fb["fiyatlar"][1]) < 1e-6
    assert abs(fb["simdi"] - 12.0) < 1e-9                   # bugünkü fiyatla F/K
    da = next(m for m in a["modeller"] if m["model"] == "FD/FAVÖK")
    db = next(m for m in b["modeller"] if m["model"] == "FD/FAVÖK")
    assert abs(da["fiyatlar"][1] - db["fiyatlar"][1]) < 1e-6


def test_diger_modeller_bugunku_fiyatla():
    ev = _evren(10.0)
    a = ad.canli_adil_deger("HDF", ev, fiyat=10.0, net_borc_tl=0.0)
    b = ad.canli_adil_deger("HDF", ev, fiyat=12.0, net_borc_tl=0.0)
    assert a["adil_fiyat"] and b["adil_fiyat"] and abs(a["adil_fiyat"] - b["adil_fiyat"]) < 1e-6
