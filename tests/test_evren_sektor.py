def test_holding_disi_sektor_onceligi(monkeypatch):
    import sys
    import types

    from src import evren
    uyeler = {"XHOLD": ["KCHOL", "TAVHL", "SISE"], "XULAS": ["THYAO"]}

    class Endeks:
        def __init__(self, kod):
            self.components = [{"symbol": s} for s in uyeler.get(kod, [])]
    monkeypatch.setitem(sys.modules, "borsapy", types.SimpleNamespace(Index=Endeks))
    h = evren.sektor_haritasi()
    assert h["KCHOL"] == "Holding" and h["THYAO"] == "Ulaştırma"
    assert h["TAVHL"] == "Ulaştırma" and h["SISE"] == "Taş, toprak (çimento)"
