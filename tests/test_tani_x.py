from tests.test_arayuz_duman import *  # noqa
from collections import Counter
def test_x(sahte_veri, monkeypatch):
    import streamlit as st
    from src import birlesik_strateji, resmi_veri
    from streamlit.testing.v1 import AppTest
    from streamlit import config
    st.cache_data.clear()
    monkeypatch.setattr(resmi_veri, "ekran_notu", lambda *a, **k: ("KAYNAK NOTU", False)); monkeypatch.setattr(birlesik_strateji, "_reel_faiz", lambda *a, **k: .059)
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60); at.session_state["sayfa"] = "Piyasa"; at.run()
    print("X1", config.get_option("runner.magicEnabled"), st.__version__, Counter(e.type for e in at._tree))
    print("X2", len(at.get("doc_string")), ["KAYNAK" in str(e.value) for e in at.caption].count(True), "DeltaGen" in repr(at._tree))
    at = AppTest.from_string("import streamlit as st\ndef f():\n    st.caption('a') if True else None\nf()\n").run()
    print("X3", len(at.get("doc_string")), Counter(e.type for e in at._tree))
