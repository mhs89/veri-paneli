import pandas as pd

from src import hareket_yorumu as hy


def _seri(bas, son, n=40):
    on = [bas] * (n - hy.GUN - 1)
    yol = [bas + (son - bas) * i / hy.GUN for i in range(hy.GUN + 1)]
    return pd.Series(on + yol, dtype=float)


def test_altindan_yaklasan_araliga_yaklasiyor():
    y = hy.yorumla(_seri(6.0, 8.5), alt=9.0, ust=11.0)
    assert y["etiket"] == "Aralığa yaklaşıyor" and "yaklaştı" in y["metin"] and "aşağıdan" in y["metin"]


def test_ustunden_dusup_aralige_giren_de_aralige_yaklasiyor():
    y = hy.yorumla(_seri(15.0, 10.5), alt=9.0, ust=11.0)
    assert y["etiket"] == "Aralığa yaklaşıyor" and "yukarıdan" in y["metin"] and "Ederine" not in y["etiket"]


def test_ustte_hizli_kopus_rsi_hacim_yuksek_haber_yok_spekulatif():
    y = hy.yorumla(_seri(13.0, 18.0), alt=9.0, ust=11.0, rsi=82, hacim_orani=2.4, kap=[])
    assert y["etiket"] == "Spekülatif olabilir"


def test_haber_varsa_spekulatif_denmez():
    kap = [{"tur": "kap", "onem": 100, "etiket": "Finansal rapor", "sonuc": False}]
    y = hy.yorumla(_seri(13.0, 18.0), alt=9.0, ust=11.0, rsi=82, hacim_orani=2.4, kap=kap)
    assert y["etiket"] == "Belirsiz" and "KAP" in y["metin"]
    tedbir = [{"tur": "kap", "onem": 76, "etiket": "Borsa tedbiri", "sonuc": False}]
    assert hy.yorumla(_seri(13.0, 18.0), 9.0, 11.0, 82, 2.4, tedbir)["etiket"] == "Spekülatif olabilir"


def test_hacim_dusukse_belirsiz_ve_araliksizsa_belirsiz():
    assert hy.yorumla(_seri(13.0, 18.0), 9.0, 11.0, rsi=82, hacim_orani=1.1)["etiket"] == "Belirsiz"
    assert hy.yorumla(_seri(13.0, 18.0), None, None)["etiket"] == "Belirsiz"
    assert hy.yorumla(pd.Series([1.0, 2.0]), 9.0, 11.0)["etiket"] == "Belirsiz"


def test_araligin_icinden_ustune_sert_cikis_spekulatif_olabilir():
    # hareket_yorumu_duzeltme: KTLEV gibi 1 ay önce aralığın içindeyken +%96 ile üstüne çıkan
    y = hy.yorumla(_seri(7.4, 14.5), alt=5.1, ust=8.8, rsi=80, hacim_orani=2.0, kap=[])
    assert y["etiket"] == "Spekülatif olabilir"
    eksik = hy.yorumla(_seri(7.4, 14.5), alt=5.1, ust=8.8, rsi=65, hacim_orani=2.0, kap=[])
    assert eksik["etiket"] == "Belirsiz" and "RSI 65" in eksik["metin"] and "şart" in eksik["metin"]


def test_ustte_ama_yukselis_kucukse_nedeni_yazilir():
    y = hy.yorumla(_seri(10.5, 11.5), alt=9.0, ust=11.0, rsi=80, hacim_orani=2.0)
    assert y["etiket"] == "Belirsiz" and "%20" in y["metin"]


def test_fiyat_grafik_sayfasi_olay_sayilmaz():
    from src import hareket_analizi as ha
    sayfa = {"tur": "haber", "baslik": "Katilimevim Tasarruf Finansman A.Ş. hisse fiyatı bugün | KTLEV/TRY canlı grafik ve haberler"}
    haber = {"tur": "haber", "baslik": "BofA'dan 4,1 milyar TL'lik işlem: SASA ve KTLEV'de alım"}
    assert ha.olay_siniflandir(sayfa)["sonuc"] is True
    assert ha.olay_siniflandir(haber)["sonuc"] is False
    secilen = ha.onemli_olaylar([ha.olay_siniflandir(sayfa), ha.olay_siniflandir(haber)])
    assert [o["baslik"] for o in secilen] == [haber["baslik"]]
