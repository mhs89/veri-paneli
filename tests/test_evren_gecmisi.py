import io
import json
import zipfile
from datetime import date

import pandas as pd
import pytest

from src import evren_gecmisi as eg
from src import temel_test as tt


def _csv(t: date, satirlar: list[tuple[str, float, float]]) -> str:
    bas = "İŞLEM TARİHİ;İŞLEM KODU;BÜLTEN ADI;KAPANIŞ FİYATI;TOPLAM İŞLEM HACMİ\n"
    bas += "TRADE DATE;INSTRUMENT SERIES CODE;INSTRUMENT NAME;CLOSING PRICE;TOTAL TRADED VALUE\n"
    return bas + "".join(f"{t:%d.%m.%Y};{k}.E;{k} AS;{str(f).replace('.', ',')};{str(v).replace('.', ',')}\n"
                         for k, f, v in satirlar) + f"{t:%d.%m.%Y};XU100;BIST 100;10000,5;0\n"


def _zip(metin: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("thb.csv", metin.encode("cp1254"))
    return b.getvalue()


def test_bulten_cozumle_turkce_basliklar_ve_sayi_bicimi():
    df = eg.bulten_cozumle(_csv(date(2020, 1, 2), [("AAA", 12.5, 1000000.0), ("BBB", 3.25, 50.0)]))
    assert list(df["kod"]) == ["AAA", "BBB"]               # endeks satırı (.E yok) atıldı
    assert df["kapanis"].tolist() == [12.5, 3.25]
    assert df["tarih"].iloc[0] == pd.Timestamp("2020-01-02")


def test_bulten_cozumle_tanimsiz_bicim_hata_verir():
    with pytest.raises(ValueError):
        eg.bulten_cozumle("A;B\n1;2\n")


def _sahte_piyasa(gunler: int = 120):
    """AAA hep var; CCC 40. günden sonra çıkar; BBB 30. günde 1:2 bedelsiz (fiyat yarıya)."""
    takvim = pd.bdate_range("2021-01-04", periods=gunler)
    veri = {}
    for i, t in enumerate(takvim):
        s = [("AAA", 10 + i * 0.01, 5e6), ("BBB", (20 if i < 30 else 10) * (1 + i * 0.001), 2e6)]
        if i < 70:
            s.append(("CCC", 5 * (1 - i * 0.002), 1e6))
        veri[t.date()] = _zip(_csv(t.date(), s))
    return takvim, lambda url: next((v for d, v in veri.items() if f"thb{d:%Y%m%d}1.zip" in url), None)


def test_arsiv_guncelle_cikanlar_ve_fiyat(tmp_path):
    takvim, getir = _sahte_piyasa()
    sayac = eg.arsiv_guncelle(takvim[0].date(), takvim[-1].date(), tmp_path, getir=getir)
    assert sayac["indirilen"] == len(takvim) and sayac["hata"] == 0
    arsiv = eg.arsiv_oku(tmp_path)
    assert set(arsiv["kod"]) == {"AAA", "BBB", "CCC"}
    c = eg.cikanlar(arsiv)
    assert list(c["kod"]) == ["CCC"]
    assert c["son_islem"].iloc[0] == takvim[69]
    assert eg.islem_gorenler(arsiv, takvim[20]) == {"AAA", "BBB", "CCC"}
    assert "CCC" not in eg.islem_gorenler(arsiv, takvim[-1])
    # İkinci çalıştırma: denenen günler tekrar indirilmez (son 7 gün hariç)
    assert eg.arsiv_guncelle(takvim[0].date(), takvim[-1].date(), tmp_path, getir=getir)["indirilen"] <= 7
    assert json.loads((tmp_path / "_denenen.json").read_text())


def test_sermaye_islemi_duzeltmesi():
    k = pd.Series([20.0, 20.2, 10.1, 10.2], index=pd.bdate_range("2021-01-04", periods=4))
    d, n = eg.sermaye_islemi_duzelt(k)
    assert n == 1
    assert d.iloc[0] == pytest.approx(10.0) and d.iloc[-1] == pytest.approx(10.2)


def test_gunluge_ekle_ve_ayrilis_getirisi(tmp_path):
    takvim, getir = _sahte_piyasa()
    eg.arsiv_guncelle(takvim[0].date(), takvim[-1].date(), tmp_path, getir=getir)
    gunluk = {"AAA": pd.DataFrame({"Open": 1.0, "Close": 1.0}, index=takvim)}
    eklenen = eg.gunluge_ekle(gunluk, eg.arsiv_oku(tmp_path))
    assert eklenen == ["CCC"] and gunluk["CCC"].attrs["borsadan_cikti"]
    g = gunluk["CCC"]
    t = takvim[10]
    r = tt.ileri_getiri(g, t, 182)                  # veri 6 ay dolmadan bitiyor
    son, giris = g["Close"].iloc[-1], g.loc[g.index > t, "Open"].iloc[0]
    assert r == pytest.approx(son / giris * (1 + eg.AYRILIS_GETIRISI) - 1)
    # Normal (çıkmamış) hissede veri yetmezse eskisi gibi None
    assert tt.ileri_getiri(gunluk["AAA"], takvim[-5], 182) is None


def test_yaklasik_endeks_o_gun_bilinenle(tmp_path):
    takvim, getir = _sahte_piyasa(200)
    eg.arsiv_guncelle(takvim[0].date(), takvim[-1].date(), tmp_path, getir=getir)
    arsiv = eg.arsiv_oku(tmp_path)
    assert eg.yaklasik_endeks(arsiv, "2021-07-15", n=2) == ["AAA", "BBB"]   # CCC artık işlem görmüyor
    assert eg.yaklasik_endeks(arsiv, "2021-04-15", n=1) == ["AAA"]
    assert eg.yaklasik_endeks(arsiv, "2021-01-10", n=2) == []               # gözden geçirme öncesi veri yok


def test_endeks_uyeleri_kayittan(tmp_path):
    (tmp_path / "2026-12-01.json").write_text(json.dumps({"XU100": ["AAA", "BBB"]}))
    (tmp_path / "2026-12-20.json").write_text(json.dumps({"XU100": ["AAA", "CCC"]}))
    assert eg.endeks_uyeleri("2026-12-10", klasor=tmp_path) == {"AAA", "BBB"}
    assert eg.endeks_uyeleri("2026-12-25", klasor=tmp_path) == {"AAA", "CCC"}
    assert eg.endeks_uyeleri("2026-11-01", klasor=tmp_path) is None
    assert eg.endeks_uyeleri("2027-06-01", klasor=tmp_path) is None          # kayıt çok eski


def test_rapor_bos_ve_dolu(tmp_path):
    assert "Arşiv boş" in eg.rapor(eg.arsiv_oku(tmp_path), {})
    takvim, getir = _sahte_piyasa()
    eg.arsiv_guncelle(takvim[0].date(), takvim[-1].date(), tmp_path, getir=getir)
    assert "çıkan" in eg.rapor(eg.arsiv_oku(tmp_path), {"indirilen": 1}, "İŞLEM KODU;...")


def test_arsiv_hata_siniri_ve_ilerleme_kaydi(tmp_path):
    def bozuk(url):
        raise TimeoutError("yanıt yok")
    s = eg.arsiv_guncelle(date(2021, 1, 1), date(2021, 6, 30), tmp_path, getir=bozuk, ardisik_hata_siniri=10)
    assert "hata" in s["durdu"] and s["indirilen"] == 0
    takvim, getir = _sahte_piyasa(60)
    s = eg.arsiv_guncelle(takvim[0].date(), takvim[-1].date(), tmp_path, getir=getir, sure_dk=0)
    assert "süre" in s["durdu"] and len(list(tmp_path.glob("*.csv.gz"))) == 1     # ilk ay kaydedildi


def test_rapor_erisim_tablosu(tmp_path):
    y = [{"gun": "2020-01-02", "durum": 403, "tur": "text/html", "boyut": 10, "zip": False, "son_adres": "x"}]
    assert "erişim" in eg.rapor(eg.arsiv_oku(tmp_path), {}, "", y)


def test_bulten_iso_tarih_gun_ay_karismaz():
    """Gerçek bülten tarihi YYYY-AA-GG; dayfirst ile 2015-12-02 -> 2015-02-12 olmamalı."""
    metin = "TARIH;ISLEM  KODU;BULTEN ADI;KAPANIS FIYATI\n2015-12-02;AAA.E;AAA;1,5\n"
    assert eg.bulten_cozumle(metin)["tarih"].iloc[0] == pd.Timestamp("2015-12-02")
    assert eg.bulten_cozumle(metin, date(2015, 12, 2))["tarih"].iloc[0] == pd.Timestamp("2015-12-02")


def test_eski_ters_tarihli_ay_dosyasi_okurken_onarilir(tmp_path):
    df = pd.DataFrame({"tarih": pd.to_datetime(["2015-02-12", "2015-12-15"]), "kod": ["AAA", "AAA"],
                       "kapanis": [1.0, 2.0], "tutar": [1.0, 1.0]})
    df.to_csv(tmp_path / "2015-12.csv.gz", index=False)
    oku = eg.arsiv_oku(tmp_path)
    assert sorted(oku["tarih"]) == [pd.Timestamp("2015-12-02"), pd.Timestamp("2015-12-15")]
