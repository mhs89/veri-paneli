import pytest

from src import paralel


def test_parcalara_bol_ve_birlestir(tmp_path):
    ogeler = list(range(23))
    birlesen = {}

    def birlestir(sonuclar):
        birlesen["v"] = sonuclar
        return 0

    for i in range(4):
        assert paralel.calistir(ogeler, lambda x: {"kare": x * x}, birlestir,
                                ["--parca", str(i), "--parca-sayisi", "4"], tmp_path) == 0
    assert paralel.calistir(ogeler, None, birlestir, ["--birlestir", "--parca-sayisi", "4"], tmp_path) == 0
    assert birlesen["v"] == [{"kare": x * x} for x in ogeler]          # sıra korunur
    paralel.calistir(ogeler, lambda x: {"kare": x * x}, birlestir, [], tmp_path)   # tek makinede aynı sonuç
    assert birlesen["v"] == [{"kare": x * x} for x in ogeler]


def test_eksik_parca_yarim_sonuc_vermez(tmp_path):
    for i in range(2):
        paralel.calistir([1, 2, 3], lambda x: x, lambda s: 0, ["--parca", str(i), "--parca-sayisi", "3"], tmp_path)
    with pytest.raises(RuntimeError, match="eksik"):
        paralel.parcalari_oku(3, tmp_path)
    with pytest.raises(RuntimeError, match="başka bir bölmeden"):
        paralel.parcalari_oku(2, tmp_path)
    with pytest.raises(ValueError):
        paralel.bana_dusen([1], 3, 3)
