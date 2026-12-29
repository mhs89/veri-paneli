"""Test dalı: seçilen 10 sorunun ham denetimi: KAP satırları (etiketiyle), giriş/çıkış günü resmi bülten kapanışı, sermaye işlemleri."""
import json, re, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path
import httpx, pandas as pd
from src import evren_gecmisi as eg, kap_anlasma as ka, kap_bilanco as kb
C = Path("cikti"); d = json.loads(Path("tani/cikti/kor_bilanco.json").read_text())
P = pd.concat([pd.read_parquet(f) for f in sorted(C.rglob("isy_*.parquet"))]).drop_duplicates(["kod", "gun"]); YH = pd.read_parquet(next(C.rglob("yahoo.parquet")))
for s in d["sorular"][2:]:
    c = s["cevap"]; k = c["kod"]; f = P[P.kod == k].set_index("gun").sort_index(); a, b = (pd.to_datetime(c[x], format="%d.%m.%Y") for x in ("giris", "son"))
    print("\n==", s["id"], k, c["yil"], "getiri", c["getiri"])
    for t in (a, b):
        x = None
        for _ in range(4):
            try: x = eg.bulten_indir(t.date()); break
            except Exception as h_: print("   bulten hata", type(h_).__name__); time.sleep(8)
        v = x[x.kod == k] if x is not None else None; u = f.loc[t]
        print("  ", t.date(), "bulten", None if v is None or v.empty else float(v.kapanis.iloc[0]), "isy ham", u.ham, "duz", u.duz, "sermaye", u.sermaye, "yahoo", YH[k].get(t) if k in YH else None)
    w = f.loc[a:b]; dd = (w.ham.pct_change() - w.duz.pct_change()); print("   duzeltme gunleri", [(g.date().isoformat(), round(v, 3)) for g, v in dd[dd.abs() > .004].items()], "sermaye", [(g.date().isoformat(), v) for g, v in w.sermaye[w.sermaye.diff().fillna(0) != 0].items()], "ilk sermaye", w.sermaye.iloc[0])
    r = w.duz.pct_change(); print("   en buyuk gun", round(r.max(), 3), round(r.min(), 3), "gun", len(w), "max bosluk", int(w.index.to_series().diff().dt.days.max()))
    if k in YH: y = YH[k].loc[a:b].dropna(); print("   yahoo getiri", round(y.iloc[-1] / y.iloc[0] - 1, 4), y.index[0].date(), y.index[-1].date(), "en buyuk", round(y.pct_change().max(), 3), round(y.pct_change().min(), 3))
    h = ka._yeniden(lambda: httpx.get(kb.URL.format(no=c["no"]), headers=ka.BASLIK, timeout=40, follow_redirects=True).text, deneme=4, bekle=3)
    m = re.search(r"\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}:\d{2}", h); o = kb.ayristir(h); print("   sayfa zamani", m and m.group(), "nitelik", o["nitelik"], "carpan", o["carpan"], o["para"])
    t = h
    for q, w_ in kb._KACIS: t = t.replace(q, w_)
    for m in list(kb._SATIR.finditer(t))[:400]:
        if not m.group(2).startswith(("31", "210")): continue
        sat = t[m.start():m.start() + 9000]; e = sat.find("data-input-row", 60); sat = sat[:e] if e > 0 else sat
        al = kb._ALAN.search(sat); hu = [kb._sade(z) for z in kb._HUCRE.findall(sat)][:2]
        et = re.search(r'content-tr"[^>]*>(.*?)</div>', sat, re.S)
        if al and any(hu) and re.search(r"Revenue|GrossProfit|Marketing|Administrative|ProfitLoss|FairValue|Biolog|IssuedCapital|Equity$|Cash|Borow|Borrow|InvestmentActivityIncome", al.group(1)): print("    ", al.group(1).split("_")[-1][:60], "|", kb._sade(et.group(1))[:60] if et else "", "|", hu)
