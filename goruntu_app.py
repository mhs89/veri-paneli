import json, tempfile
from pathlib import Path
import streamlit as st
d = Path("raporlar"); d.mkdir(exist_ok=True)
st.session_state["sayfa"] = "📄 Raporlar"
(d / "izleme.json").write_text(json.dumps({"tarih": "2026-12-29", "kurallar": [
  {"kural": "M2 ilk 10", "baslangic": "2026-12-10", "kalan_ay": 12, "getiri": 0.012, "canli_skor": 0.008, "bist": 0.01},
  {"kural": "L2 düşük oynaklık bileşeni", "baslangic": "2026-12-12", "kalan_ay": 12, "getiri": 0.006, "canli_skor": 0.004, "bist": 0.007},
  {"kural": "Test sepeti (kâğıtta)", "baslangic": "2027-01-04", "kalan_ay": 12, "getiri": None, "not": "4 Ocak kaydı bekleniyor"}],
  "hisseler": []}), encoding="utf-8")
import runpy
runpy.run_path("streamlit_app.py", run_name="__main__")
