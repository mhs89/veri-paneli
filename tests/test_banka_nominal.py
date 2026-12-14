"""BANKA_NOMINAL=1 yalnız yeniden ölçüm için: bankada rakamlar yeniden yazılmış sayılmaz; varsayılan kapalı."""
from src import temel_test as tt
from src import tms29


def test_banka_nominal_bayragi(monkeypatch):
    monkeypatch.setattr(tms29, "_ENDEKS", {f"{y}Q{c}": 100 * 1.07 ** ((y - 2023) * 4 + c)
                                           for y in range(2022, 2028) for c in range(1, 5)})
    v = {"net": {"2025Q2": 50.0}, "_grup": "UFRS", "_cekim": {}}
    monkeypatch.delenv("BANKA_NOMINAL", raising=False)
    assert "_nominal" not in tt._seri(v, "net")
    monkeypatch.setenv("BANKA_NOMINAL", "1")
    assert tt._seri(v, "net")["_nominal"] is True
    assert tt._deger(v, "net", 2025, 2) == 50.0
    assert "_nominal" not in tt._seri({**v, "_grup": "XI_29"}, "net")
