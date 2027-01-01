"""Test dalı: etkilenen hisselerin işlem hacmi sırası (3 aylık ortalama)."""
from src import evren
h = evren.evren_verisi(tanilama=False)["hacim_3a_mn_usd"].dropna().sort_values(ascending=False); l = list(h.index)
t = f"hisse {len(l)}; 100. hacim {h.iloc[99]:.2f} mn$; " + "; ".join(f"{k} {l.index(k)+1 if k in l else None} ({h.get(k, float('nan')):.2f})" for k in "ISMEN NUHCM BASCM DOAS TTKOM GLCVY PSDTC ISYAT".split())
print(t); open("tani/kap.txt", "w").write(t)
