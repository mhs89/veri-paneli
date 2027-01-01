"""Test dalı (BİRLEŞTİRİLMEZ): 4 Ocak provası aynı indirilen fiyatla iki kez: düzeltmeyle ve düzeltmesiz. Hiçbir kayda yazmaz.

tani_ozet.txt'ye yalnız provanın sayıları ve "aynı / farklı" yazılır; liste ve sepet içeriği yazılmaz."""
import contextlib, copy, importlib.util as iu, io, json, sys, threading, time, traceback
from pathlib import Path
import pandas as pd
from borsapy import ticker as bt
from src import ileri_kayit as ik, kagit_yarisi as ky, prova, veri

s_ = iu.spec_from_file_location("eski_veri", "tani/eski_veri.py"); eski = iu.module_from_spec(s_); s_.loader.exec_module(eski)
O = []
def y(x): O.append(x); Path("tani_ozet.txt").write_text("\n".join(O) + "\n", encoding="utf-8")

asil, bellek, kilit, sayac = bt.Ticker.history, {}, threading.Lock(), {"ag": 0, "bellek": 0}
def history(self, *a, **k):
    an = (self._symbol, repr(a), repr(sorted(k.items())))
    with kilit: v = bellek.get(an)
    if v is None:
        v = asil(self, *a, **k); sayac["ag"] += 1
        if v is not None and len(v):
            with kilit: bellek[an] = v
    else: sayac["bellek"] += 1
    return v.copy() if v is not None else v
bt.Ticker.history = history

yeni_duz, yeni_gercek = veri.kurumsal_islem_duzelt, veri.gercek_fiyat
al, sek = ik.veri_al, ik.sektor_tamamla
def kos(ad, duz, gercek):
    veri.kurumsal_islem_duzelt, veri.gercek_fiyat = duz, gercek
    veri.ONBELLEK = Path(f".cache_{ad}"); veri.ONBELLEK.mkdir(exist_ok=True)
    t = {}
    def va(): r = al(); t["kapanis"] = r[0].copy(); return r
    def st(k, *a, **b): t["k"] = k; return sek(k, *a, **b)
    ik.veri_al, ik.sektor_tamamla = va, st
    bas = time.time(); kod = prova.main()
    y(f"===== {ad}: çıkış {kod}, {(time.time() - bas) / 60:.0f} dk"); y(prova.OZET.read_text(encoding="utf-8").strip())
    t["k"] = json.loads(json.dumps(copy.deepcopy(t.get("k")), default=str))
    c = io.StringIO()
    with contextlib.redirect_stdout(c): r = ky.main(["--prova"])
    t["yaris"] = json.loads(c.getvalue().strip().splitlines()[-1])
    y(f"Kâğıt yarışı provası: çıkış {r}, {t['yaris']['gun']} gün, {len(t['yaris']['satirlar'])} satır, boş değer "
      f"{sum(v is None for s in t['yaris']['satirlar'] for v in (s.values() if isinstance(s, dict) else s))}")
    return t
def fark(a, b, yol=""):
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for i in sorted(set(a) | set(b), key=str) for x in fark(a.get(i), b.get(i), yol if yol.count("/") >= 2 else f"{yol}/{i}")]
    return [] if a == b else [yol]
try:
    a = kos("duzeltmeyle", yeni_duz, yeni_gercek)
    b = kos("duzeltmesiz", eski.kurumsal_islem_duzelt, lambda df: df)
    y("===== KIYAS"); y(f"fiyat isteği: ağdan {sayac['ag']}, bellekten {sayac['bellek']}")
    ka, kb = a["kapanis"].align(b["kapanis"])
    y("fiyat serisi farklı hisse: " + ", ".join(c for c in ka if not ((ka[c] - kb[c]).abs().fillna(0) < 1e-9).all()))
    y(f"kayıt alanları: {len(a['k'] or {})}; listeler {'AYNI' if a['k']['listeler'] == b['k']['listeler'] else 'FARKLI'}; "
      f"evren {'AYNI' if a['k']['evren'] == b['k']['evren'] else 'FARKLI'}; farklı alan: {sorted(set(fark(a['k'], b['k']))) or 'yok'}")
    y(f"kâğıt yarışı: {'AYNI' if a['yaris'] == b['yaris'] else 'FARKLI'}")
except Exception as e:
    traceback.print_exc(); y(f"HATA {type(e).__name__} (satır {e.__traceback__.tb_lineno})")
