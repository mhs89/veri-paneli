from datetime import date

from src import etiket_denetimi as ed
from src import etiketler as et

# ALBRK birikimli net kâr (İş Yatırım, 13.12.2026, TL)
ALBRK = {"net": {"2024Q4": 4310448000, "2025Q1": 7846456000, "2025Q2": 9102000000, "2025Q3": 9803000000,
                 "2025Q4": 13178067000, "2026Q1": 903788000, "2026Q2": 3087000000, "2026Q3": 4250000000}}


def test_canli_ceyrek_yayimlanan_en_yeni():
    assert et.son_biten_ceyrek(date(2026, 12, 13)) == (2026, 3)
    assert et.son_biten_ceyrek(date(2027, 1, 5)) == (2026, 4)
    assert et.canli_ceyrek(ALBRK, date(2026, 12, 13)) == (2026, 3)
    assert et.canli_ceyrek(ALBRK, date(2027, 1, 5)) == (2026, 3)   # 4. çeyrek henüz yok


def test_albrk_surpriz_eski_ceyrekte_var_yenide_yok():
    # Eski kuralla (75 gün) kullanılan 2. çeyrek "sürpriz" der; Kasım'da açıklanan 3. çeyrekte sürpriz yok
    assert ed.surpriz(ALBRK, 2026, 2) is True
    assert ed.surpriz(ALBRK, 2026, 3) is False
    assert et.bilanco_surprizi(ALBRK, 2026, 3)[0] is False


def test_beklenen_kurallar():
    f = {"gg6": 0.05, "gg12": 0.0, "gg24": 0.0, "gg36": 0.0, "gg_once": 0.0, "oynaklik": 0.3, "sinir_gun63": 0,
         "ort200_ustu": False, "ort200_fark": -0.10}
    assert ed.beklenen(f, -0.4, False, 60)[0] == "Fiyat kârın önünde"     # karışık fiyat, kâr düşüyor
    assert ed.beklenen({**f, "gg6": -0.05}, -0.4, False, 60)[0] == "Düşen bıçak"
    assert ed.beklenen({**f, "ort200_ustu": True}, 0.2, True, 60) == ("Potansiyelli", {"Bilanço sürprizi"})
    assert ed.beklenen({**f, "oynaklik": 0.8}, 0.2, None, 150)[0] == "Spekülatif / sert hareketli"
    assert ed.sinirda({**f, "gg6": 0.01}, -0.4) and not ed.sinirda(f, -0.4)


def test_beklenen_uygulama_kurallariyla_ayni():
    import itertools
    for gg6, ort, kar in itertools.product((-0.1, 0.1), (True, False), (-0.3, 0.3, None)):
        f = {"gg6": gg6, "gg12": 0.0, "gg24": 0.0, "gg36": 0.0, "gg_once": 0.0, "oynaklik": 0.3, "sinir_gun63": 0,
             "ort200_ustu": ort, "ort200_fark": 0.1}
        assert ed.beklenen(f, kar, None, 60)[0] == et.ana_etiket({**f, "reel_kar": kar})


def test_banka_reel_kar_nominal(monkeypatch):
    """Bankalar TMS 29 uygulamaz: GARAN rakamları yeniden yazılmış sayılmamalı (eskiden +%13 çıkıyordu)."""
    from src import etiketler as et
    from src import tms29

    monkeypatch.setattr(tms29, "_ENDEKS", {f"{y}Q{c}": 100 * 1.07 ** ((y - 2023) * 4 + c)
                                           for y in range(2022, 2028) for c in range(1, 5)})
    net = {"2024Q2": 44838802000.0, "2024Q4": 92174994000.0, "2025Q2": 53610000000.0,
           "2025Q4": 110604633000.0, "2026Q2": 63704000000.0}
    v = {"net": net, "_grup": "UFRS", "_cekim": {}}
    r = et.reel_kar_degisim(v, 2026, 2)
    assert r is not None and -0.12 < r < -0.05
