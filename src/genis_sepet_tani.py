"""Veri tanısı 5: K2'de uymayanlar, K3'te 2024-25 işaret/kat farkları, K5'te açıklanmayanlar, pay grupları. (birleştirilmez)"""
import pandas as pd
from src import genis_veri as gv, genis_kur as gk, oranlar as orn

v = gk.Veri()
for k, t in (("NUGYO", "2016-04-01"), ("THYAO", "2016-07-01"), ("SODA", "2016-07-01"), ("GLYHO", "2017-07-07"), ("ASELS", "2018-07-06"), ("HURGZ", "2019-01-04"),
             ("DGKLB", "2019-04-05"), ("USAK", "2019-04-05"), ("KRSTL", "2019-04-05"), ("KATMR", "2020-07-03"), ("ESEN", "2021-04-02"), ("RTALB", "2021-10-01"),
             ("AKFGY", "2022-10-07"), ("SOKM", "2022-07-01"), ("MGROS", "2018-10-05"), ("YKSLN", "2020-09-04"), ("TSPOR", "2025-06-20"), ("VKGYO", "2021-04-30"), ("BJKAS", "2025-04-18")):
    t = pd.Timestamp(t)
    s = {orn._anahtar(q): round(c / 1e6, 1) for q, c in v._sermaye_serisi(k).items() if abs((pd.Timestamp(gk.tms29._ceyrek_sonu(*q)) - t).days) < 330}
    kap = {a.split("|")[1]: round(((r.get("bil") or {}).get("sermaye") or 0) / 1e6, 4) for a, r in v.kap.items() if a.split("|")[0] in (k, gk.yeni_ad(k)) and abs((pd.Timestamp(r["bitis"]) - t).days) < 330}
    o = {str(d.date()): round(c / 1e6, 1) for d, c in v.olaylar(k).items() if abs((d - t).days) < 500}
    y = v.sermaye_yolu(k)
    y = y[y != y.shift(1)].dropna()
    y = {str(d.date()): round(c / 1e6, 1) for d, c in y.items() if abs((d - t).days) < 400}
    a = v.adim[k][(v.adim[k] - 1).abs() > 0.04]
    a = {str(d.date()): round(x, 3) for d, x in a.items() if abs((d - t).days) < 400}
    print(f"{k} {t.date()} seri {s}\n    KAP {dict(sorted(kap.items()))} olay {o} yol {y} bölünme {a}")
print("---- TTM")
for k, q in (("KZBGY", (2025, 2)), ("BALSU", (2025, 1)), ("BSOKE", (2025, 2)), ("BTCIM", (2025, 3)), ("ARCLK", (2024, 3)), ("GUBRF", (2024, 3)), ("ALVES", (2024, 3)),
             ("AEFES", (2018, 4)), ("AGHOL", (2019, 3)), ("BIOEN", (2021, 4)), ("ECILC", (2022, 1)), ("ALARK", (2018, 2)), ("ESEN", (2021, 1)), ("GUSGR", (2019, 3)), ("AFYON", (2017, 3))):
    r, y = v.rapor(k, q), v.rapor(k, (q[0] - 1, 4))
    m = lambda x: None if x is None else round(x / 1e6, 1)
    print(k, q, "kum", m(r["kum"]["net"]), "kum0", m((r.get("kum0") or {}).get("net")), "yıl", m(((y or {}).get("kum") or {}).get("net")), "bil0", m((r.get("bil0") or {}).get("ozkaynak_toplam")),
          "yılbil", m(((y or {}).get("bil") or {}).get("ozkaynak_toplam")), "ttm", m(v._kap(k, q)[0]), "| isy",
          {gk.AN(x): m(g["net"].get(gk.AN(x))) for g in v.tablo(k)[:1] for x in (q, (q[0] - 1, 4), (q[0] - 1, q[1]))}, "son", [g["son"] for g in v.tablo(k)[:1]])
print("---- grup")
for k in ("ADNAC", "ADANA", "ADBGR", "KRDMA", "KRDMB", "KRDMD"):
    x = v.hk[k].dropna() if k in v.hk else pd.Series(dtype=float)
    d = v.isy.get(k) or {}
    print(k, "bülten", len(x), str(x.index[-1].date()) if len(x) else None, [round(float(z), 2) for z in x.iloc[:: max(1, len(x) // 6)]], "İşY sermaye",
          {g: {a: round(c / 1e6, 1) for a, c in list(sorted(z["sermaye"].items()))[::8] if c} for g, z in d.items() if z.get("sermaye")})
print("KRDMD KAP", {a: round(((r.get("bil") or {}).get("sermaye") or 0) / 1e6, 1) for a, r in sorted(v.kap.items()) if a.startswith(("KRDMD|2016", "KRDMD|2024", "KRDMD|2025"))})
