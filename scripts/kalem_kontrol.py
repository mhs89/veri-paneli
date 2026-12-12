"""Geçici: İş Yatırım tablosunda nakit akışı, finansman ve parasal kalem adlarını yazar (yalnız ad ve ilk değer)."""
from src import oranlar
from src import sirket_raporu as sr

ARA = ("finansman", "parasal", "sabit sermaye", "serbest nakit", "faaliyet kar", "isletme faaliyet",
       "yatirim faaliyet", "duran varlik", "maddi", "faiz")
for kod in ("TTKOM", "THYAO", "BIMAS"):
    df = sr.uzun_ceyrekler(kod, "XI_29", adet=4)
    print(f"== {kod} {list(df.columns)}")
    for i, ad in enumerate(df.index):
        n = oranlar._norm(ad)
        if any(w in n for w in ARA):
            print(f"  {i:3d} {ad!r}: {df.iloc[i, 0]}")
