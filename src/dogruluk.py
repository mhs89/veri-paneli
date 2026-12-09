"""Geri testleri dürüst tutan ortak araçlar.

1. Rastgele portföy kıyası: strateji, AYNI tarihlerde AYNI evrenden rastgele seçilmiş aynı sayıda hisseyle
   kurulan çok sayıda portföyle kıyaslanır. "Rastgele portföylerin en az %90'ından iyi" değilse seçimin
   şanstan ayırt edilebildiği söylenemez. (Fikir: Akif3445/bist-analyzer, efedilaver/bist100-momentum;
   kod bağımsız yazıldı.)
2. Deflated Sharpe (Bailey ve López de Prado, 2014): çok sayıda kural denendiğinde en iyisinin Sharpe
   oranı şans eseri de yüksek çıkar. Denenen kural sayısına ve sonuçların dağılımına göre "gerçekten sıfırdan
   büyük" olma olasılığı hesaplanır. (Fikir: HaasEnjoyer/quanttro, caganco/sentio, MIT; formül makaleden
   bağımsız yazıldı.)
3. Deneme kaydı (data/deneme_kaydi.csv): her geri testin her varyantı kaydedilir; deneme sayısı buradan
   (ve kayıt öncesi tahminden) gelir.
4. Ön kayıt ve kilitli dönem (config/on_kayit.yaml): kurallar tarihli yazılır; kilitli dönem sonuçları
   yalnızca bilerek açıldığında (KILIDI_AC=<test adı>) gösterilir ve her açılış kaydedilir
   (data/kilit_acilislari.csv). (Fikir: Akif3445/bist-analyzer "kilitli kasa", caganco/sentio.)
"""
from __future__ import annotations

import csv
import math
import os
from datetime import date
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd
import yaml

KOK = Path(__file__).resolve().parent.parent
ON_KAYIT = KOK / "config" / "on_kayit.yaml"
DENEME_KAYDI = KOK / "data" / "deneme_kaydi.csv"
KILIT_ACILIS = KOK / "data" / "kilit_acilislari.csv"
RASTGELE_ESIK = 0.90
_N = NormalDist()
_EULER = 0.5772156649


# ----------------------------------------------------------------- 1. rastgele portföy kıyası
def rastgele_kiyas(secim: dict, evren: dict, n: int = 10, adet: int = 500, tohum: int = 7,
                   esik: float = RASTGELE_ESIK) -> dict | None:
    """secim: tarih -> stratejinin o tarihte kurduğu portföyün ileri getirisi.
    evren: tarih -> o tarihteki seçilebilir evrendeki her hissenin aynı ufuktaki ileri getirisi (Series).
    Her rastgele portföy her tarihte evrenden n hisse (tekrarsız, eşit ağırlık) seçer; ölçüt tarihler
    üzerinden ortalama getiridir. Ortak tarih yoksa None."""
    tarihler = [t for t in secim if t in evren and secim[t] is not None and not pd.isna(secim[t])]
    rng = np.random.default_rng(tohum)
    toplam, kullanilan = np.zeros(adet), []
    for t in tarihler:
        r = pd.to_numeric(pd.Series(evren[t]), errors="coerce").dropna().to_numpy(dtype=float)
        if len(r) < n + 2:
            continue
        k = min(n, len(r))
        idx = rng.random((adet, len(r))).argsort(axis=1)[:, :k]
        toplam += r[idx].mean(axis=1)
        kullanilan.append(t)
    if not kullanilan:
        return None
    rastgele = toplam / len(kullanilan)
    strateji = float(np.mean([secim[t] for t in kullanilan]))
    yuzdelik = float((rastgele < strateji).mean())
    return {"donem": len(kullanilan), "strateji": strateji, "rastgele_medyan": float(np.median(rastgele)),
            "rastgele_p90": float(np.quantile(rastgele, esik)), "yuzdelik": yuzdelik, "esik": esik,
            "gecti": yuzdelik >= esik, "adet": adet}


def rastgele_md(ad: str, ufuk: str, r: dict | None) -> str:
    if not r:
        return f"- **{ad}, {ufuk}:** rastgele kıyas için yeterli dönem yok."
    durum = "**geçti**" if r["gecti"] else "**geçmedi**"
    return (f"- **{ad}, {ufuk}:** dönem başına ortalama %{r['strateji']*100:+.1f}; aynı evrenden rastgele "
            f"{r['adet']} portföyün **%{r['yuzdelik']*100:.0f}'inden** iyi (ortanca %{r['rastgele_medyan']*100:+.1f}, "
            f"en iyi %{(1-r['esik'])*100:.0f}'luk dilimin eşiği %{r['rastgele_p90']*100:+.1f}; {r['donem']} dönem). "
            f"Ölçüt (%{r['esik']*100:.0f}): {durum}.")


# ----------------------------------------------------------------- 2. Deflated Sharpe
def sharpe(x) -> float | None:
    x = pd.to_numeric(pd.Series(x), errors="coerce").dropna().to_numpy(dtype=float)
    if len(x) < 3 or x.std(ddof=1) == 0:
        return None
    return float(x.mean() / x.std(ddof=1))


def _carpiklik_basiklik(x: np.ndarray) -> tuple[float, float]:
    m, s = x.mean(), x.std(ddof=0)
    if s == 0:
        return 0.0, 3.0
    z = (x - m) / s
    return float((z ** 3).mean()), float((z ** 4).mean())


def olasilikli_sharpe(x, sr0: float = 0.0) -> float | None:
    """Gözlenen Sharpe'ın sr0'dan büyük olma olasılığı (çarpıklık ve basıklık düzeltmeli)."""
    x = pd.to_numeric(pd.Series(x), errors="coerce").dropna().to_numpy(dtype=float)
    sr = sharpe(x)
    if sr is None:
        return None
    g3, g4 = _carpiklik_basiklik(x)
    payda = 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2
    if payda <= 0:
        return None
    return float(_N.cdf((sr - sr0) * math.sqrt(len(x) - 1) / math.sqrt(payda)))


def beklenen_en_iyi_sharpe(n_deneme: int, sr_varyans: float) -> float:
    """Gerçek getirisi sıfır olan n_deneme kural arasında en iyisinin beklenen Sharpe'ı."""
    if n_deneme <= 1 or sr_varyans <= 0:
        return 0.0
    return float(math.sqrt(sr_varyans) * ((1 - _EULER) * _N.inv_cdf(1 - 1 / n_deneme)
                                          + _EULER * _N.inv_cdf(1 - 1 / (n_deneme * math.e))))


def deflated_sharpe(x, n_deneme: int, sr_varyans: float | None = None) -> dict | None:
    """x: dönem getirileri (tercihen enflasyon üstü). sr_varyans verilmezse denemelerin sıfır getirili
    olduğu varsayımıyla 1/(T-1) kullanılır. Sonuç: sharpe, sr0 (şans eşiği), dsr (0-1)."""
    x = pd.to_numeric(pd.Series(x), errors="coerce").dropna().to_numpy(dtype=float)
    sr = sharpe(x)
    if sr is None:
        return None
    v = sr_varyans if sr_varyans and sr_varyans > 0 else 1 / (len(x) - 1)
    sr0 = beklenen_en_iyi_sharpe(max(int(n_deneme), 1), v)
    return {"sharpe": sr, "sr0": sr0, "dsr": olasilikli_sharpe(x, sr0), "psr": olasilikli_sharpe(x, 0.0),
            "gozlem": len(x), "deneme": int(n_deneme)}


def _sinirlar(seri: pd.Series, bas, bit, ay: int) -> list[pd.Timestamp]:
    s = pd.to_numeric(seri, errors="coerce").dropna()
    s = s[(s.index >= pd.Timestamp(bas)) & (s.index <= pd.Timestamp(bit))]
    if len(s) < 3:
        return []
    sinir, t = [], s.index[0]
    while t <= s.index[-1]:
        sinir.append(t)
        t = t + pd.DateOffset(months=ay)
    if s.index[-1] - sinir[-1] >= pd.Timedelta(days=ay * 30 - 10):   # son dönem neredeyse tamsa ekle
        sinir.append(s.index[-1])
    return sinir


def _getiriler(seri: pd.Series, sinir: list[pd.Timestamp]) -> pd.Series:
    s = pd.to_numeric(seri, errors="coerce").dropna()
    d = pd.Series([s[s.index <= t].iloc[-1] if (s.index <= t).any() else np.nan for t in sinir], index=sinir)
    return (d / d.shift(1) - 1).iloc[1:]


def donem_getirileri(seri: pd.Series, bas, bit, ay: int = 6) -> pd.Series:
    """Değer serisinden (haftalık/günlük) ardışık, çakışmayan `ay` aylık getiriler; indeks dönem sonu."""
    sinir = _sinirlar(seri, bas, bit, ay)
    return _getiriler(seri, sinir).dropna() if len(sinir) > 1 else pd.Series(dtype=float)


def fazla_getiri(seri: pd.Series, kiyas: pd.Series | None, bas, bit, ay: int = 6) -> np.ndarray:
    """Çakışmayan dönemlerde seri getirisi eksi kıyas (ör. TÜFE endeksi) getirisi, aynı dönem sınırlarıyla."""
    sinir = _sinirlar(seri, bas, bit, ay)
    if len(sinir) < 2:
        return np.array([])
    a = _getiriler(seri, sinir)
    if kiyas is None:
        return a.dropna().to_numpy(dtype=float)
    return (a - _getiriler(kiyas, sinir)).dropna().to_numpy(dtype=float)


def dsr_md(ad: str, d: dict | None) -> str:
    if not d or d.get("dsr") is None:
        return f"- **{ad}:** Deflated Sharpe için yeterli gözlem yok."
    hukum = ("şans eseri olmadığı **güçlü**" if d["dsr"] >= 0.95 else
             "şanstan ayırt **edilemiyor**" if d["dsr"] < 0.5 else "şanstan ayırt etmek **zayıf**")
    return (f"- **{ad}:** dönem Sharpe {d['sharpe']:.2f} ({d['gozlem']} gözlem); {d['deneme']} deneme sonrası "
            f"şans eşiği {d['sr0']:.2f}. Gerçek olma olasılığı tek denemede %{(d['psr'] or 0)*100:.0f}, "
            f"denemeler hesaba katılınca **%{d['dsr']*100:.0f}**: {hukum}.")


# ----------------------------------------------------------------- 3. deneme kaydı
_ALANLAR = ["test", "varyant", "ufuk", "ilk_tarih", "son_tarih", "calistirma", "gozlem", "sharpe", "ortalama"]


def _yol(yol: Path | None, varsayilan: str) -> Path:
    """Varsayılan yol çağrı anında okunur (testler modül değişkenini değiştirebilsin)."""
    return Path(yol) if yol is not None else globals()[varsayilan]


def _oku(yol: Path) -> list[dict]:
    if not yol.exists():
        return []
    with yol.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def deneme_kaydet(test: str, varyant: str, ufuk: str, getiriler, yol: Path | None = None,
                  bugun: date | None = None) -> None:
    """Varyant ilk kez görülüyorsa yeni deneme; görüldüyse sonucu ve çalıştırma sayısını günceller."""
    yol = _yol(yol, "DENEME_KAYDI")
    bugun = (bugun or date.today()).isoformat()
    x = pd.to_numeric(pd.Series(getiriler), errors="coerce").dropna()
    sr = sharpe(x)
    satirlar = _oku(yol)
    for s in satirlar:
        if (s["test"], s["varyant"], s["ufuk"]) == (test, varyant, ufuk):
            s.update(son_tarih=bugun, calistirma=str(int(s.get("calistirma") or 0) + 1), gozlem=str(len(x)),
                     sharpe="" if sr is None else f"{sr:.4f}", ortalama=f"{x.mean():.4f}" if len(x) else "")
            break
    else:
        satirlar.append({"test": test, "varyant": varyant, "ufuk": ufuk, "ilk_tarih": bugun, "son_tarih": bugun,
                         "calistirma": "1", "gozlem": str(len(x)), "sharpe": "" if sr is None else f"{sr:.4f}",
                         "ortalama": f"{x.mean():.4f}" if len(x) else ""})
    yol.parent.mkdir(parents=True, exist_ok=True)
    with yol.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=_ALANLAR)
        w.writeheader()
        w.writerows(satirlar)


def deneme_sayisi(yol: Path | None = None, on_kayit: Path | None = None) -> int:
    """Kayıt öncesi denenen kural sayısı tahmini + kayıttaki farklı (test, varyant) sayısı."""
    yol = _yol(yol, "DENEME_KAYDI")
    on_kayit = _yol(on_kayit, "ON_KAYIT")
    onceki = int((on_kayit_oku(on_kayit).get("deneme") or {}).get("kayit_oncesi_tahmini", 0))
    return onceki + len({(s["test"], s["varyant"]) for s in _oku(yol)})


def sharpe_varyansi(ufuk: str, yol: Path | None = None, en_az: int = 5) -> float | None:
    """Aynı ufuktaki kayıtlı denemelerin Sharpe varyansı (en az `en_az` deneme)."""
    yol = _yol(yol, "DENEME_KAYDI")
    s = [float(r["sharpe"]) for r in _oku(yol) if r["ufuk"] == ufuk and r.get("sharpe")]
    return float(np.var(s, ddof=1)) if len(s) >= en_az else None


# ----------------------------------------------------------------- 4. ön kayıt ve kilit
def on_kayit_oku(yol: Path | None = None) -> dict:
    yol = _yol(yol, "ON_KAYIT")
    if not yol.exists():
        return {}
    return yaml.safe_load(yol.read_text(encoding="utf-8")) or {}


def kilit_tarihi(yol: Path | None = None) -> pd.Timestamp:
    yol = _yol(yol, "ON_KAYIT")
    return pd.Timestamp(str((on_kayit_oku(yol).get("kilitli_donem") or {}).get("baslangic", "2026-01-01")))


def gelistirme_donemi(yol: Path | None = None) -> tuple[pd.Timestamp, pd.Timestamp]:
    yol = _yol(yol, "ON_KAYIT")
    g = on_kayit_oku(yol).get("gelistirme_donemi") or {}
    return pd.Timestamp(str(g.get("baslangic", "2020-01-01"))), pd.Timestamp(str(g.get("bitis", "2025-12-31")))


def kayitli_mi(test: str, yol: Path | None = None, bugun: date | None = None) -> bool:
    """Test için bugünden önce (veya bugün) tarihli ön kayıt var mı?"""
    yol = _yol(yol, "ON_KAYIT")
    bugun = bugun or date.today()
    for k in on_kayit_oku(yol).get("kayitlar") or []:
        if k.get("test") == test and pd.Timestamp(str(k.get("tarih"))).date() <= bugun:
            return True
    return False


def kilit_acik_mi(test: str, yol: Path | None = None, ortam: dict | None = None) -> bool:
    """Kilitli dönem yalnızca KILIDI_AC ortam değişkeni test adını içeriyorsa VE test ön kayıtlıysa açılır."""
    yol = _yol(yol, "ON_KAYIT")
    ortam = os.environ if ortam is None else ortam
    istenen = {s.strip() for s in str(ortam.get("KILIDI_AC", "")).split(",") if s.strip()}
    return test in istenen and kayitli_mi(test, yol)


def kilit_acilisi_kaydet(test: str, yol: Path | None = None, bugun: date | None = None) -> int:
    """Açılışı kaydeder (aynı gün tekrar sayılmaz); toplam açılış sayısını döndürür."""
    yol = _yol(yol, "KILIT_ACILIS")
    bugun = (bugun or date.today()).isoformat()
    satirlar = _oku(yol)
    if not any(s["test"] == test and s["tarih"] == bugun for s in satirlar):
        satirlar.append({"test": test, "tarih": bugun})
        yol.parent.mkdir(parents=True, exist_ok=True)
        with yol.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["test", "tarih"])
            w.writeheader()
            w.writerows(satirlar)
    return acilis_sayisi(test, yol)


def acilis_sayisi(test: str, yol: Path | None = None, on_kayit: Path | None = None) -> int:
    yol = _yol(yol, "KILIT_ACILIS")
    on_kayit = _yol(on_kayit, "ON_KAYIT")
    onceki = int(((on_kayit_oku(on_kayit).get("kilitli_donem") or {}).get("onceki_acilislar") or {}).get(test, 0))
    return onceki + sum(1 for s in _oku(yol) if s["test"] == test)


def kilit_md(test: str, acik: bool) -> str:
    t = kilit_tarihi()
    n = acilis_sayisi(test)
    if acik:
        return (f"Kilitli dönem ({t:%d.%m.%Y} sonrası) bu çalıştırmada **bilerek açıldı**. Bu test için toplam "
                f"açılış: **{n}**. Her açılıştan sonra kural değiştirilirse kilitli dönem artık bağımsız sayılmaz.")
    return (f"{t:%d.%m.%Y} sonrası **kilitli**: kurallar bu dönemi görmeden ayarlanır. Açmak için ön kayıt "
            f"(config/on_kayit.yaml) gerekir ve `KILIDI_AC={test}` ile çalıştırılır. Şimdiye kadar açılış: {n}.")


# ----------------------------------------------------------------- rapor bölümü
def durustluk_bolumu(test: str, donem: pd.DataFrame, adlar, evren: dict, tufe: str = "TÜFE", n: int = 10,
                     kaydet: bool = True, ufuklar=("6 ay", "12 ay")) -> str:
    """Geri test raporuna eklenecek şans ve aşırı uyum bölümü.

    donem: satırlar portföy kurma tarihleri ("Tarih" sütunu), sütunlar "<ad> <ufuk>" getirileri ve
    "<tufe> 6 ay". evren: (tarih, ufuk) -> o tarihteki seçilebilir evrendeki her hissenin ileri getirisi."""
    satirlar = ["### Şans kontrolü: rastgele portföylerle kıyas", ""]
    for ad in adlar:
        for ufuk in ufuklar:
            if f"{ad} {ufuk}" not in donem:
                continue
            secim = {pd.Timestamp(r["Tarih"]): r.get(f"{ad} {ufuk}") for _, r in donem.iterrows()}
            ev = {t: evren[(t, ufuk)] for t in secim if (t, ufuk) in evren}
            satirlar.append(rastgele_md(ad, ufuk, rastgele_kiyas(secim, ev, n=n)))
    satirlar += ["", "### Aşırı uyum kontrolü: Deflated Sharpe (6 aylık, enflasyon üstü getiri)", ""]
    for ad in adlar:
        if f"{tufe} 6 ay" not in donem or f"{ad} 6 ay" not in donem:
            continue
        k = donem[[f"{ad} 6 ay", f"{tufe} 6 ay"]].apply(pd.to_numeric, errors="coerce").dropna()
        fazla = (k[f"{ad} 6 ay"] - k[f"{tufe} 6 ay"]).to_numpy(dtype=float)
        if kaydet:
            deneme_kaydet(test, ad, "6 ay", fazla)
        satirlar.append(dsr_md(ad, deflated_sharpe(fazla, deneme_sayisi(), sharpe_varyansi("6 ay"))))
    satirlar += ["", f"Rastgele portföyler aynı tarihlerde aynı evrenden eşit ağırlıklı {n} hisse seçer; kural ancak "
                 f"bunların en az %{RASTGELE_ESIK*100:.0f}'ını geçerse şanstan ayırt edilebilir. Deflated Sharpe "
                 "şimdiye kadar denenen tüm kural ve göstergeleri (config/on_kayit.yaml + data/deneme_kaydi.csv) "
                 "hesaba katar; %95 altı \"kanıt yetersiz\" demektir."]
    return "\n".join(satirlar)

