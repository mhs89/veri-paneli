def test_tahvil_sayfa_metninden_okunur():
    from src import tahvil
    html = """<table><tr><td><a class="x">Türkiye 2 Yıllık Tahvil Faizi</a></td><td>41,810</td><td>%-0,52</td></tr>
    <tr><td><a>Türkiye 5 Yıllık Tahvil Faizi</a></td><td>39,680</td><td>%-1,29</td></tr>
    <tr><td><a>Türkiye 10 Yıllık Tahvil Faizi</a></td><td>37,440</td><td>%0,56</td></tr></table>"""
    d = tahvil.ayristir(html)
    assert d["2Y"][0] == 41.81 and round(d["2Y"][1], 3) == round(41.81 * -0.0052, 3)
    assert d["10Y"][0] == 37.44 and d["10Y"][1] > 0
    assert tahvil.ayristir("<p>boş</p>") == {}


def test_risk_havasi():
    from src import kuresel
    satirlar = [{"ad": "S&P 500 vadeli", "degisim": 0.008}, {"ad": "Dolar endeksi (DXY)", "degisim": -0.004},
                {"ad": "ABD 10 yıllık faiz", "degisim_bp": -5.0}, {"ad": "TR 2 yıllık tahvil", "degisim_bp": 2.0},
                {"ad": "Ons altın ($)", "degisim": 0.001}]
    h = kuresel.risk_havasi(satirlar)
    assert "risk iştahı yüksek" in h and "ertesi açılışta" in h
    assert kuresel.risk_havasi(satirlar[:2]) is None
    ters = [{**k, **{a: -v for a, v in k.items() if a != "ad"}} for k in satirlar]
    assert "temkinli" in kuresel.risk_havasi(ters)


def test_kuresel_tahvil_yedek(monkeypatch):
    import borsapy as bp
    from src import kuresel, tahvil
    monkeypatch.setattr(bp, "bonds", lambda: (_ for _ in ()).throw(RuntimeError("tablo yok")))
    monkeypatch.setattr(tahvil, "oku", lambda z=12: {"2Y": (41.8, -0.2), "5Y": (39.7, None), "10Y": (37.4, 0.1)})
    d = kuresel._tahvil()
    assert d == {"TR 2 yıllık tahvil": (41.8, -0.2), "TR 10 yıllık tahvil": (37.4, 0.1)}
