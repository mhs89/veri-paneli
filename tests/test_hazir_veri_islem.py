"""KAP şirket listesinden borsada işlem görmeyenlerin ayıklanması."""
from src import hazir_veri as hv


def _kume(n):
    return {f"K{i:04d}" for i in range(n)}


def test_islem_gormeyen_cikar():
    kume = _kume(400) | {"THYAO", "GARAN"}
    ciftler = [("THYAO", "THY"), ("ADBNK", "ANADOLUBANK"), ("GARAN", "GARANTI")]
    kalan, cikan = hv.islem_gorenleri_suz(ciftler, kume)
    assert kalan == [("THYAO", "THY"), ("GARAN", "GARANTI")]
    assert cikan == ["ADBNK"]


def test_kucuk_ya_da_bos_kume_suzmez():
    ciftler = [("THYAO", "THY"), ("ADBNK", "ANADOLUBANK")]
    for kume in (None, set(), {"THYAO"}, _kume(hv.ISLEM_GOREN_ALT_SINIR - 1)):
        kalan, cikan = hv.islem_gorenleri_suz(ciftler, kume)
        assert kalan == ciftler and cikan == []


def test_kucuk_harf_ve_bosluk():
    kume = {f"{k.lower()} " for k in _kume(400)} | {"thyao"}
    kalan, _ = hv.islem_gorenleri_suz([("THYAO", "THY")], kume)
    assert kalan == [("THYAO", "THY")]


def test_islem_gormuyor():
    kume = _kume(400) | {"THYAO"}
    assert hv.islem_gormuyor("ADBNK", kume) and hv.islem_gormuyor(" adbnk ", kume)
    assert not hv.islem_gormuyor("THYAO", kume) and not hv.islem_gormuyor("thyao", kume)
    # küme alınamadıysa ya da küçükse engelleme yok
    for k in (None, set(), {"THYAO"}):
        assert not hv.islem_gormuyor("ADBNK", k)
