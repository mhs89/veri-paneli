"""Bilgi: 'son 4 çeyrekte faaliyet zararı' filtresi çalışsaydı bugünkü canlı liste ve ondan kurulacak sepet nasıl değişirdi? Hiçbir şey yazmaz."""
from __future__ import annotations

import pandas as pd

from src import birlesik_strateji as bst
from src import canli_takip, evren, metrikler
from src import sirket_raporu as sr
from src.canli_sepet_testi import _sifrele


def main() -> int:
    bul, _ = canli_takip.etiket_bulucu()
    t, kalan, cikan = canli_takip.takip_secimi(bul)
    sat = []
    for i, x in pd.concat([kalan, cikan]).iterrows():
        k = x["kod"]
        try:
            bil, gy, gc = sr.mali_tablolar(k, k in metrikler.BANKALAR)
            f = sr.bilanco_ozeti(bil, gy, gc, k in metrikler.BANKALAR).get("faaliyet_kari_son4")
        except Exception as e:
            f = f"okunamadı {type(e).__name__}"
        sat.append((k, x["skor"], "liste" if k in set(kalan["kod"]) else "bıçak", f if not isinstance(f, list) else [round(z / 1e6) for z in f]))
    zarar = {k for k, _, _, f in sat if isinstance(f, list) and any(z < 0 for z in f)}
    b30, h, n = evren.endeks_uyeleri("XU030"), bst.sektor_haritasi_guvenli(), bst.sektor_siniri()
    s0, _ = bst.sepet_sec(kalan, b30, h, n)
    s1, _ = bst.sepet_sec(kalan[~kalan["kod"].isin(zarar)], b30, h, n)
    bos = sum(f is None or isinstance(f, str) for *_, f in sat)
    print(f"canlı liste {t}: {len(kalan)} hisse, faaliyet zararı olan {len(zarar & set(kalan['kod']))}, faaliyet kârı okunamayan/tanımsız {bos}; sepet {len(s0)} -> {len(s1)}, BIST 30 üyesi okunan {len(b30)}")
    print(_sifrele(f"{sat}\nsepet {s0} -> {s1}\nzarar {zarar}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
