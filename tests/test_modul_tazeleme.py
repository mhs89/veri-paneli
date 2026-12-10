"""Streamlit Cloud güncellemede src/ modüllerini eski hâliyle tutabiliyor (10.12.2026 Özet çökmesi).
streamlit_app.src_modullerini_tazele dosyası değişen modülü yeniden yükler."""
import importlib
import os
import sys
import time


def _yaz(yol, metin, mt):
    yol.write_text(metin, encoding="utf-8")
    os.utime(yol, (mt, mt))


def _fonksiyon():
    """Fonksiyon streamlit_app.py içinde (src/ altında olsa kendisi de bayat kalabilirdi); kaynaktan derlenir."""
    import ast
    from pathlib import Path
    yol = Path(__file__).resolve().parent.parent / "streamlit_app.py"
    agac = ast.parse(yol.read_text(encoding="utf-8"))
    dugum = next(n for n in agac.body if isinstance(n, ast.FunctionDef) and n.name == "src_modullerini_tazele")
    ad_alani = {"os": os, "sys": sys, "time": time}
    exec(compile(ast.Module([dugum], []), str(yol), "exec"), ad_alani)
    return ad_alani["src_modullerini_tazele"]


def test_degisen_modul_yeniden_yuklenir(tmp_path, monkeypatch):
    paket = tmp_path / "tazepkt"
    paket.mkdir()
    (paket / "__init__.py").write_text("", encoding="utf-8")
    t0 = time.time() - 100
    _yaz(paket / "a.py", "def eski():\n    return 1\n", t0)
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    a = importlib.import_module("tazepkt.a")
    sat = _fonksiyon()

    kayit = {"__kontrol__": time.time()}
    assert sat("tazepkt.", kayit) == []          # değişmeyen yüklenmez
    _yaz(paket / "a.py", "def eski():\n    return 1\n\n\ndef yeni():\n    return 2\n", t0 + 50)
    assert not hasattr(a, "yeni")                                       # bayat modül (çökme bu)
    assert "tazepkt.a" in sat("tazepkt.", kayit)
    assert a.yeni() == 2
    assert sat("tazepkt.", kayit) == []
    for k in [k for k in sys.modules if k.startswith("tazepkt")]:
        del sys.modules[k]
