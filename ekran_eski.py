import runpy
from datetime import datetime
from src import resmi_veri as rv
rv.simdi = lambda: datetime(2027, 1, 21, 15, 0, tzinfo=rv.TR)
runpy.run_path("streamlit_app.py", run_name="__main__")
