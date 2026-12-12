"""Geçici: İş Yatırım tablosunda gelir tablosu ve nakit akışı satırlarının adları (TTKOM, BIMAS)."""
from src import sirket_raporu as sr

for kod in ("TTKOM", "BIMAS"):
    df = sr.uzun_ceyrekler(kod, "XI_29", adet=4)
    print(f"== {kod} {list(df.columns)}")
    for i, ad in enumerate(df.index):
        if i >= 60:
            print(f"  {i:3d} {ad!r}: {df.iloc[i, 0]}")
