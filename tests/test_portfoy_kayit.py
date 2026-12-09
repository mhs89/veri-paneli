import pytest

from src import portfoy_kayit as pk


def test_dogrula_temizler():
    p = pk.dogrula({"kod": " thyao ", "adet": "100", "maliyet": "295,5".replace(",", "."), "tarih": "2026-11-20"})
    assert p == {"kod": "THYAO", "adet": 100, "maliyet": 295.5, "tarih": "2026-11-20", "not": ""}


@pytest.mark.parametrize("hatali", [
    {"kod": "TH", "adet": 1, "maliyet": 1},
    {"kod": "THYAO", "adet": 0, "maliyet": 1},
    {"kod": "THYAO", "adet": 1, "maliyet": -2},
    {"kod": "THYAO", "adet": 1, "maliyet": 2, "tarih": "20.11.2026"},
])
def test_dogrula_hata(hatali):
    with pytest.raises(ValueError):
        pk.dogrula(hatali)


def test_yaml_gidis_donus():
    poz = [{"kod": "THYAO", "adet": 100, "maliyet": 295.5, "tarih": "2026-11-20"},
           {"kod": "THYAO", "adet": 50, "maliyet": 310, "tarih": "2026-12-01", "not": "ekleme"}]
    metin = pk.yaml_metni(poz)
    assert metin.startswith("# Portföy")
    geri = pk.ayristir(metin)
    assert len(geri) == 2 and geri[1]["not"] == "ekleme" and geri[0]["maliyet"] == 295.5


def test_bos_dosya():
    assert pk.ayristir("") == [] and pk.ayristir("pozisyonlar:\n") == []


def test_favoriler_gidis_donus():
    metin = pk.favori_metni(["thyao", "GARAN", "THYAO"])
    assert pk.favori_ayristir(metin) == ["THYAO", "GARAN"]
    assert pk.favori_ayristir(None) == [] and pk.favori_ayristir("favoriler:\n") == []
    with pytest.raises(ValueError):
        pk.favori_dogrula("X")


def test_sektor_notlari_gidis_donus():
    from src import portfoy_kayit as pk
    notlar = [{"sektor": "Banka", "tarih": "2026-12-01", "metin": "Faiz indirimi bankalara olumlu"},
              {"sektor": "Ulaştırma", "tarih": "2026-12-05", "metin": "Yolcu sayısı arttı", "baglanti": "https://x"}]
    geri = pk.sektor_notlari_ayristir(pk.sektor_notlari_metni(notlar))
    assert [n["sektor"] for n in geri] == ["Ulaştırma", "Banka"]  # yeniden eskiye
    assert geri[0]["baglanti"] == "https://x" and geri[1]["baglanti"] == ""


def test_sektor_notu_bos_olamaz():
    import pytest
    from src import portfoy_kayit as pk
    with pytest.raises(ValueError):
        pk.sektor_notu_dogrula({"sektor": "Banka", "metin": "  "})
    with pytest.raises(ValueError):
        pk.sektor_notu_dogrula({"sektor": "", "metin": "x"})


def test_kisisel_repo_bossa_ana_repo():
    from src import portfoy_kayit as pk
    assert pk.kisisel_repo({"repo": "a/b", "dal": "main"}) == ("a/b", "main")
    assert pk.kisisel_repo({"repo": "a/b", "dal": "main", "kisisel_repo": ""}) == ("a/b", "main")
    assert pk.kisisel_repo({"repo": "a/b", "dal": "x", "kisisel_repo": "a/gizli"}) == ("a/gizli", "main")
    assert pk.kisisel_repo({"repo": "a/b", "kisisel_repo": "a/gizli", "kisisel_dal": "d"}) == ("a/gizli", "d")


def test_kullanici_klasoru_tuzlu_ve_eski_ad_korunur():
    import hashlib
    from src import portfoy_kayit as pk
    e = "a@example.com"
    assert pk.kullanici_klasoru(e) == f"portfoy/kullanicilar/{hashlib.sha256(e.encode()).hexdigest()[:16]}"
    tuzlu = pk.kullanici_klasoru(e, "gizli-tuz")
    assert tuzlu != pk.kullanici_klasoru(e) and tuzlu != pk.kullanici_klasoru(e, "baska-tuz")
    assert tuzlu == pk.kullanici_klasoru(" A@Example.com ", "gizli-tuz") and e not in tuzlu
