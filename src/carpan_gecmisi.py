"""Her hissenin son 5 yıllık haftalık F/K ve FD/FAVÖK'ü ve ortalaması (27.12.2026; Mustafa: "Ok devreye al").

İş Yatırım'ın "tarihsel ortalama" sütunlarının dönemi ve yöntemi yazmıyordu, çoğu kendi hesabımızla tutmadı (DURUM.md,
26.12.2026). Adil değer (`adil_aralik`, `adil_deger`) ve "kendi geçmişine göre" yazısı artık bu ortalamayı kullanır.
Puan, takip listesi ve sepet okumaz.

Tanım: haftanın son kapanışındaki piyasa değeri ve o gün KAP'ta yayımlanmış son rapor, canlı oranın tanımıyla
(`oranlar`). Ortalama: son 5 yılın geçerli haftalarının aritmetik ortalaması; geçerli = 0 < F/K <= 40, 0 < FD/FAVÖK <= 25
(zarar ve uç haftalar dışarıda). 104 geçerli haftası olmayan hissenin ortalaması yoktur.

Geçmiş: `config/carpan_gecmisi_ilk.json.gz` (KAP'ın ilk raporları ve o günkü sermayeyle kuruldu, 25.12.2026'ya kadar).
Yeni hafta: her sabah `oranlar.yml` o haftanın değerini yazar (`data/carpan_gecmisi.json.gz`); haftanın son yazdığı
kalır. Rakamı KAP kontrolünden geçmeyen hissenin haftası boş bırakılır.

    python -m src.carpan_gecmisi        -> bu haftayı ekle
"""
from __future__ import annotations

import gzip
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
ILK = KOK / "config" / "carpan_gecmisi_ilk.json.gz"
YOL = KOK / "data" / "carpan_gecmisi.json.gz"
SINIR = {"fk": 40.0, "fd": 25.0}
KAYNAK = {"fk": "fk", "fd": "fd_favok"}                      # evren / oranlar.csv sütunu
SUTUN = {"fk": "fk_tarihsel_ort", "fd": "fd_favok_tarihsel_ort"}
YIL, EN_AZ = 5, 104
_bellek: dict = {}


def _ac(yol: Path) -> dict | None:
    try:
        d = json.loads(gzip.decompress(yol.read_bytes()))
        return d if d.get("surum") == 1 and d.get("haftalar") else None
    except (OSError, ValueError, EOFError):
        return None


def oku(yol: Path | None = None, ilk: Path | None = None) -> dict | None:
    """Güncel dosya; yoksa, bozuksa ya da ilk dosyadan eskiyse ilk dosya."""
    a, b = _ac(yol or YOL), _ac(ilk or ILK)
    if a and b:
        return a if a["haftalar"][-1] >= b["haftalar"][-1] and len(a["fk"]) >= 0.9 * len(b["fk"]) else b
    return a or b


def yaz(d: dict, yol: Path | None = None) -> None:
    yol = yol or YOL
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_suffix(".yeni")
    gecici.write_bytes(gzip.compress(json.dumps(d, separators=(",", ":")).encode(), mtime=0))
    gecici.replace(yol)


def fiyat_gunu(simdi: datetime | None = None) -> date:
    """Oranların dayandığı kapanış günü: sabah (10:00 öncesi) önceki iş günü, hafta sonu cuma."""
    t = simdi or datetime.now(ZoneInfo("Europe/Istanbul"))
    g = t.date() - timedelta(days=1) if t.hour < 10 else t.date()
    while g.weekday() > 4:
        g -= timedelta(days=1)
    return g


def hafta(g: date) -> str:
    """Haftanın cuması."""
    return (g + timedelta(days=4 - g.weekday())).isoformat()


def ekle(d: dict, oranlar: pd.DataFrame, gun: date) -> dict:
    """Haftanın satırını yazar ya da tazeler. oranlar: kod dizinli data/oranlar.csv. Eski haftaya geri yazılmaz."""
    from src import kap_denetimi

    h = hafta(gun)
    if h < d["haftalar"][-1]:
        return d
    d = {"surum": 1, "haftalar": list(d["haftalar"]), "fk": {k: list(v) for k, v in d["fk"].items()}, "fd": {k: list(v) for k, v in d["fd"].items()}}
    if h > d["haftalar"][-1]:
        d["haftalar"].append(h)
        for a in SINIR:
            for v in d[a].values():
                v.append(None)
    n = len(d["haftalar"])
    for kod, r in oranlar.iterrows():
        if not isinstance(r.get("son_ceyrek"), str) or not kap_denetimi.kullanilir_mi(r.get("veri_durumu")):
            continue
        for a, s in KAYNAK.items():
            x = pd.to_numeric(r.get(s), errors="coerce")
            if pd.notna(x) and 0 < x <= SINIR[a]:
                d[a].setdefault(str(kod), [None] * n)[-1] = round(float(x), 2)
            elif str(kod) in d[a]:
                d[a][str(kod)][-1] = None
    at = max(0, n - 262)                                      # 5 yıl + 1 hafta pay
    if at:
        d["haftalar"] = d["haftalar"][at:]
        for a in SINIR:
            d[a] = {k: v[at:] for k, v in d[a].items() if any(x is not None for x in v[at:])}
    return d


def ortalamalar(d: dict) -> pd.DataFrame:
    """kod dizinli: fk, fk_bas, fk_son, fk_hafta, fd, ... Geçerli haftası EN_AZ'dan az olan boş."""
    son = date.fromisoformat(d["haftalar"][-1])
    bas = (pd.Timestamp(son) - pd.DateOffset(years=YIL)).date().isoformat()
    i = [j for j, h in enumerate(d["haftalar"]) if h > bas]
    haf = [d["haftalar"][j] for j in i]
    out: dict[str, dict] = {}
    for a in SINIR:
        for k, v in d[a].items():
            g = [(h, v[j]) for h, j in zip(haf, i) if v[j] is not None]
            if len(g) >= EN_AZ:
                out.setdefault(k, {}).update({a: float(np.mean([x for _, x in g])), f"{a}_bas": g[0][0], f"{a}_son": g[-1][0], f"{a}_hafta": len(g)})
    return pd.DataFrame.from_dict(out, orient="index")


def evrene_uygula(ev: pd.DataFrame, d: dict | None = None) -> pd.DataFrame:
    """İş Yatırım'ın iki ortalama sütununu bizimkiyle değiştirir; ortalaması olmayan hissede boş kalır (İş Yatırım'a
    dönülmez, iki tanım karışmasın). Eski değer <sütun>_isy'de. Dönem: <sütun>_bas, <sütun>_son."""
    ev = ev.copy()
    if d is None:
        try:                                                 # aynı dosya her çağrıda yeniden açılmasın
            imza = tuple(y.stat().st_mtime_ns if y.exists() else 0 for y in (YOL, ILK))
        except OSError:
            imza = None
        if _bellek.get("imza") != imza or imza is None:
            v = oku()
            _bellek.update(imza=imza, o=ortalamalar(v) if v else pd.DataFrame())
        o = _bellek["o"]
    else:
        o = ortalamalar(d)
    for a, s in SUTUN.items():
        ev[f"{s}_isy"] = ev[s] if s in ev else np.nan
        for ek, x in (("", a), ("_bas", f"{a}_bas"), ("_son", f"{a}_son")):
            ev[s + ek] = o[x].reindex(ev.index) if x in o else (np.nan if not ek else None)
    return ev


_AY = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


def donem_metni(bas, son) -> str:
    """'Oca 2022 – Ara 2026'; bilinmiyorsa ''."""
    try:
        return " – ".join(f"{_AY[int(str(x)[5:7]) - 1]} {str(x)[:4]}" for x in (bas, son))
    except (ValueError, IndexError):
        return ""


def main() -> int:
    from src import oranlar

    d, o = oku(), oranlar.oku()
    if d is None or o is None or o.empty:
        print("[carpan_gecmisi] geçmiş ya da oranlar okunamadı, yazılmadı", file=sys.stderr)
        return 1
    g = fiyat_gunu()
    yeni = ekle(d, o, g)
    say = {a: sum(v[-1] is not None for v in yeni[a].values()) for a in SINIR}
    if say["fk"] < 200:                                       # olağanı 350+; yarım veriyle hafta yazılmaz
        print(f"[carpan_gecmisi] yalnız {say['fk']} hissenin oranı var, yazılmadı", file=sys.stderr)
        return 1
    yaz(yeni)
    x = ortalamalar(yeni)
    print(f"[carpan_gecmisi] {hafta(g)} haftası: F/K {say['fk']}, FD/FAVÖK {say['fd']} hisse; ortalaması olan F/K {int(x['fk'].notna().sum())}, "
          f"FD/FAVÖK {int(x['fd'].notna().sum())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
