"""Yalnız tanı dalı: iki TÜFE kaynağı kıyası ve seçimlerin tuzlu parmak izi."""
import hashlib, json, os, sys
from src import ileri_kayit as ik, tufe_yedek as ty
import pandas as pd
if sys.argv[1] == "kiyas":
    import borsapy as bp
    for b in ("2005-01-01", "2015-01-01", "2024-01-01"):
        try:
            k = ty.karsilastir(b)
            print("KIYAS", b, k)
        except Exception as e:
            print("KIYAS", b, type(e).__name__, e)
    try:
        a = bp.Inflation().tufe(start="2024-01-01")["MonthlyInflation"].sort_index()
        a.index = pd.to_datetime(a.index)
        print("normal gün", a.index[0], a.index[-1])
    except Exception as e:
        print("normal kaynak:", str(e)[:300]); a = None
    e = ty.evds_aylik("2024-01-01")
    print("evds", None if e is None else (len(e), str(e.index[0]), str(e.index[-1])))
    if e is not None:
        print("EVDS_SERI", " ".join(f"{d:%Y-%m}={v:.2f}" for d, v in e["MonthlyInflation"].items()))
    if a is not None and e is not None:
        t = pd.DataFrame({"n": a, "e": e["MonthlyInflation"]}); print(t[t.n.round(4) != t.e.round(4)].to_string() or "fark yok"); print(t.tail(4).to_string())
else:
    from src import prova
    asil = ik.sektor_tamamla
    def iz(k, bugun):
        tuz = os.environ["TUZ"]
        for ad, v in {**k["listeler"], "evren": k["evren"]}.items():
            print("IZ", ad, len(v), hashlib.sha256((tuz + json.dumps(sorted(v))).encode()).hexdigest()[:12])
        return asil(k, bugun)
    ik.sektor_tamamla = iz
    raise SystemExit(prova.main())
