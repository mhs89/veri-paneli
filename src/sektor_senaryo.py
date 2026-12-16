"""Doğru zamanda doğru sektör: makro senaryo tetikleyicileri ve sektör rotasyonunun zamanlaması (10 Ara 2026).

Kullanıcı isteği: sektör göstergesi yalnız geçmiş güce bakmasın; "petrol şoku enerjiye, faiz indirimi bankalara
yarar" gibi senaryoları ölçülebilir tetikleyicilere bağlasın ve bu bağların geçmişte gerçekten tutup tutmadığını
sınasın. Kurallar sonuçlara bakılmadan önce sabitlendi (config/on_kayit.yaml, test: sektor_senaryo).

1. Senaryo tetikleyicileri (hedef sektörler config/makro.yaml > sektor_duyarliligi metinlerinden, testten önce):
   Tetikleyici açıldığı ilk hafta bir olaydır (önceki olaydan en az 13 hafta sonra). Ölçü: hedef sektörlerin
   sonraki 13 ve 26 haftada tüm sektörlerin eşit ağırlığına göre fazla getirisi; aynı olay tarihlerinde aynı sayıda
   rastgele sektör seçen 1000 sepete göre yüzdelik ve olayların yüzde kaçında hedefin önde olduğu. "Olumsuz"
   beklenen sektörlerde geride kalması aranır.
2. Zamanlama: en güçlü 3 sektörü tutan strateji; güç kaç haftalık geçmişle ölçülsün (13/26/52), ne sıklıkla
   bakılsın (4/13/26 hafta), sektör ilk 3'ten düşünce hemen mi yoksa ilk 6'dan düşünce mi çıkılsın. Ayrıca
   "dönüş" (52 haftanın en zayıf 3 sektörü: para geride kalana akar mı?). Kıyas: eşit ağırlık ve rastgele 3 sektör.

Sektör sepeti: bugünkü sektör endeksi üyelerinin (borsadan çıkanlar sektörü bilinmediği için yok) eşit ağırlıklı
haftalık getirisi, en az 3 hisse. Temettü hariç. Bilgi amaçlıdır, yatırım tavsiyesi değildir.

    python -m src.sektor_senaryo -> raporlar/sektor_senaryo_<tarih>.md, data/sektor_senaryo.json
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
MALIYET = 0.004
OLAY_ARASI = 13
UFUKLAR = {"13 hafta": 13, "26 hafta": 26}

# Tetikleyici -> (açıklama, olumlu beklenen sektörler, olumsuz beklenen sektörler). config/makro.yaml'dan.
SENARYOLAR = {
    "petrol_soku": ("Brent petrol 13 haftada %20'den fazla yükseldi (savaş / arz şoku)",
                    ["Kimya, petrol, plastik"], ["Ulaştırma"]),
    "faiz_indirimi": ("TCMB politika faizi 13 hafta öncesinden düşük (indirim döngüsü)",
                      ["Banka", "GYO", "Finansal kiralama/faktoring", "Ticaret", "İnşaat"], []),
    "faiz_artirimi": ("TCMB politika faizi 13 hafta öncesinden yüksek (sıkılaşma)",
                      ["Sigorta"], ["GYO", "İnşaat"]),
    "kur_sicramasi": ("Dolar/TL 13 haftada %15'ten fazla yükseldi",
                      ["Metal ana", "Tekstil", "Taş, toprak (çimento)", "Ulaştırma", "Turizm"], ["Banka"]),
}


# ----------------------------------------------------------------- saf fonksiyonlar (testli)
def sepetler(getiri: pd.DataFrame, harita: dict[str, str], en_az: int = 3) -> pd.DataFrame:
    gruplar: dict[str, list[str]] = {}
    for kod, sek in harita.items():
        if kod in getiri.columns:
            gruplar.setdefault(sek, []).append(kod)
    return pd.DataFrame({s: getiri[k].mean(axis=1, skipna=True) for s, k in gruplar.items() if len(k) >= en_az})


def tetikleyiciler(brent: pd.Series | None, faiz: pd.Series | None, dolar: pd.Series | None,
                   idx: pd.DatetimeIndex) -> dict[str, pd.Series]:
    """Her senaryo için haftalık açık/kapalı (o hafta bilinen veriyle)."""
    t = {}
    if brent is not None and brent.notna().sum() > 26:
        b = brent.reindex(idx).ffill()
        t["petrol_soku"] = (b / b.shift(13) - 1 > 0.20).fillna(False)
    if faiz is not None and faiz.notna().sum() > 26:
        f = faiz.reindex(idx).ffill()
        t["faiz_indirimi"] = (f < f.shift(13) - 1e-9).fillna(False)
        t["faiz_artirimi"] = (f > f.shift(13) + 1e-9).fillna(False)
    if dolar is not None and dolar.notna().sum() > 26:
        d = dolar.reindex(idx).ffill()
        t["kur_sicramasi"] = (d / d.shift(13) - 1 > 0.15).fillna(False)
    return t


def olaylar(tetik: pd.Series, ara: int = OLAY_ARASI) -> list[pd.Timestamp]:
    """Tetikleyicinin açıldığı haftalar; bir olaydan sonra en az `ara` hafta yeni olay sayılmaz."""
    t = tetik.fillna(False).astype(bool)
    basla = t & ~t.shift(1, fill_value=False)
    out, son = [], None
    for i, (d, v) in enumerate(basla.items()):
        if v and (son is None or i - son >= ara):
            out.append(d)
            son = i
    return out


def ileri_fazla(sek_g: pd.DataFrame, t: pd.Timestamp, hafta: int) -> pd.Series | None:
    """t'den sonraki `hafta` haftada her sektörün getirisi eksi tüm sektörlerin eşit ağırlığı."""
    i = sek_g.index.get_loc(t)
    if i + hafta >= len(sek_g):
        return None
    pencere = sek_g.iloc[i + 1: i + 1 + hafta]
    toplam = (1 + pencere.fillna(0.0)).prod() - 1
    mevcut = pencere.notna().sum() >= hafta // 2
    toplam = toplam[mevcut]
    if len(toplam) < 4:
        return None
    return toplam - toplam.mean()


def olay_testi(sek_g: pd.DataFrame, tarihler: list, hedef: list[str], hafta: int, adet: int = 1000,
               tohum: int = 3) -> dict | None:
    """Hedef sektörlerin olay sonrası fazla getirisi; aynı tarihlerde aynı sayıda rastgele sektöre göre yüzdelik."""
    rng = np.random.default_rng(tohum)
    hedef_f, rastgele = [], np.zeros(adet)
    kullanilan = 0
    for t in tarihler:
        f = ileri_fazla(sek_g, t, hafta)
        if f is None:
            continue
        h = [s for s in hedef if s in f.index]
        if not h:
            continue
        hedef_f.append(float(f[h].mean()))
        deg = f.to_numpy(dtype=float)
        k = len(h)
        sec = rng.random((adet, len(deg))).argsort(axis=1)[:, :k]
        rastgele += deg[sec].mean(axis=1)
        kullanilan += 1
    if not kullanilan:
        return None
    ort = float(np.mean(hedef_f))
    rastgele /= kullanilan
    return {"olay": kullanilan, "fazla": ort, "medyan": float(np.median(hedef_f)),
            "onde": float(np.mean([x > 0 for x in hedef_f])), "yuzdelik": float((rastgele < ort).mean())}


def kosulsuz(sek_g: pd.DataFrame, hedef: list[str], hafta: int, adim: int = 13) -> float | None:
    """Aynı hedef sektörlerin tüm dönemde (her 13 haftada bir) ortalama fazla getirisi: senaryonun katkısını
    ayırmak için taban."""
    vals = []
    for t in sek_g.index[::adim]:
        f = ileri_fazla(sek_g, t, hafta)
        if f is None:
            continue
        h = [s for s in hedef if s in f.index]
        if h:
            vals.append(float(f[h].mean()))
    return float(np.mean(vals)) if vals else None


def rotasyon_secimleri(sek_g: pd.DataFrame, bakis: int, adim: int, n: int = 3, tampon: int = 0,
                       ters: bool = False, rng=None, bas: pd.Timestamp | None = None) -> dict:
    """Her `adim` haftada bir sektör seçimi. bakis: güç kaç haftalık getiriyle ölçülür. tampon: elde tutulan
    sektör ilk n+tampon içinde kaldıkça satılmaz. ters: en zayıflar (dönüş). rng: rastgele seçim."""
    endeks = (1 + sek_g.fillna(0.0)).cumprod().where(sek_g.notna().cumsum() > 0)
    tarihler = sek_g.index[bakis + 1::adim] if bas is None else sek_g.index[sek_g.index >= bas][::adim]
    out, elde = {}, []
    for t in tarihler:
        i = sek_g.index.get_loc(t)
        if i <= bakis:
            continue
        mevcut = [s for s in sek_g.columns if sek_g[s].iloc[:i + 1].notna().sum() >= max(30, bakis)]
        if len(mevcut) < n + 1:
            continue
        if rng is not None:
            out[t] = list(rng.choice(mevcut, size=n, replace=False))
            continue
        guc = (endeks[mevcut].iloc[i] / endeks[mevcut].iloc[i - bakis] - 1).dropna()
        sira = guc.sort_values(ascending=ters).index.tolist()
        if tampon and elde:
            kal = [s for s in elde if s in sira[: n + tampon]]
            yeni = kal + [s for s in sira if s not in kal][: n - len(kal)]
        else:
            yeni = sira[:n]
        out[t] = elde = yeni
    return out


def deger(sek_g: pd.DataFrame, secim: dict) -> pd.Series:
    w = pd.DataFrame(np.nan, index=sek_g.index, columns=sek_g.columns)
    for t, s in secim.items():
        w.loc[t] = 0.0
        w.loc[t, s] = 1.0 / len(s)
    w = w.ffill().fillna(0.0)
    ws = w.shift(1).fillna(0.0)
    r = (ws * sek_g.fillna(0.0)).sum(axis=1) - w.diff().abs().sum(axis=1).shift(1).fillna(0.0) * MALIYET / 2
    return (1 + r).cumprod()


def yillik(s: pd.Series, a, b) -> float:
    q = s[(s.index >= pd.Timestamp(a)) & (s.index <= pd.Timestamp(b))].dropna()
    if len(q) < 10:
        return np.nan
    yil = (q.index[-1] - q.index[0]).days / 365.25
    return float((q.iloc[-1] / q.iloc[0]) ** (1 / yil) - 1)


ALT_DONEMLER = [("2005-2009", "2005-01-01", "2009-12-31"), ("2010-2014", "2010-01-01", "2014-12-31"),
                ("2015-2019", "2015-01-01", "2019-12-31"), ("2020-2025", "2020-01-01", "2025-12-31")]


def zamanlama_tablosu(sek_g: pd.DataFrame, bas: pd.Timestamp, bit: pd.Timestamp, rastgele_adet: int = 300,
                      tohum: int = 11) -> tuple[pd.DataFrame, dict]:
    """Her varyant: eşit ağırlığa göre yıllık fazla getiri (tüm dönem ve alt dönemler), rastgele 3 sektöre göre
    yüzdelik. Dönüş: (tablo, {varyant: 6 aylık fazla getiri dizisi} DSR için)."""
    esit = deger(sek_g, {t: [s for s in sek_g.columns if sek_g[s].loc[:t].notna().sum() >= 30]
                         for t in sek_g.index[sek_g.index >= bas][::13]})
    rng = np.random.default_rng(tohum)
    rast = []
    for _ in range(rastgele_adet):
        rast.append(yillik(deger(sek_g, rotasyon_secimleri(sek_g, 26, 13, rng=rng, bas=bas)), bas, bit))
    rast = np.array(rast)
    varyantlar = {f"{b}h güç, {a}h'de bir, {'ilk 6 dışına düşünce çık' if tp else 'ilk 3 dışına düşünce çık'}":
                  dict(bakis=b, adim=a, tampon=tp) for b in (13, 26, 52) for a in (4, 13, 26) for tp in (0, 3)}
    varyantlar["Dönüş: 52h en zayıf 3, 13h'de bir"] = dict(bakis=52, adim=13, tampon=0, ters=True)
    satirlar, fazla6 = [], {}
    e_yil = yillik(esit, bas, bit)
    for ad, k in varyantlar.items():
        s = deger(sek_g, rotasyon_secimleri(sek_g, bas=bas, **k))
        y = yillik(s, bas, bit)
        satir = {"Varyant": ad, "Yıllık fazla (eşit ağırlığa göre)": y - e_yil,
                 "Rastgele 3 sektöre göre yüzdelik": float((rast < y).mean())}
        for alt, a, b in ALT_DONEMLER:
            satir[alt] = yillik(s, a, b) - yillik(esit, a, b)
        satirlar.append(satir)
        sinir = s.index[s.index >= bas][::26]
        g = s.reindex(sinir).pct_change().dropna()
        ge = esit.reindex(sinir).pct_change().dropna()
        fazla6[ad] = (g - ge).dropna().to_numpy(dtype=float)
    return pd.DataFrame(satirlar), fazla6


def bist100_degisim(endeks: pd.Series | None, son: pd.Timestamp, hafta: int) -> float | None:
    """BIST 100'ün `son` haftasına kadar son `hafta` haftalık değişimi (haftalık kapanış); veri yoksa None."""
    if endeks is None:
        return None
    e = pd.Series(endeks).dropna()
    e = e[e.index <= son]
    if len(e) <= hafta:
        return None
    v = float(e.iloc[-1] / e.iloc[-1 - hafta] - 1)
    return v if np.isfinite(v) else None


def su_an(sek_g: pd.DataFrame, tetik: dict[str, pd.Series], senaryo_sonuc: dict, bakis: int = 13, n: int = 3,
          bist100: pd.Series | None = None) -> dict:
    """Uygulama için: bugün açık tetikleyiciler, geçmişte tutup tutmadığı ve en güçlü sektörler.
    Güç sırası 13 haftalık getiriyle (zamanlama testinde öne çıkan ölçü); 26 haftalık güç bilgi için.
    `bist100` (BIST 100 haftalık kapanış) verilirse aynı dönemdeki değişimi de yazılır (yalnız gösterim)."""
    endeks = (1 + sek_g.fillna(0.0)).cumprod()
    son = sek_g.index[-1]

    def guc(h):
        return (endeks.iloc[-1] / endeks.iloc[-1 - h] - 1).dropna() if len(endeks) > h else pd.Series(dtype=float)
    g13, g26 = guc(bakis), guc(26)
    sira = g13.sort_values(ascending=False)
    acik = []
    for ad, seri in tetik.items():
        if bool(seri.reindex([son]).fillna(False).iloc[0]):
            aciklama, olumlu, olumsuz = SENARYOLAR[ad]
            acik.append({"senaryo": ad, "aciklama": aciklama, "olumlu": olumlu, "olumsuz": olumsuz,
                         "gecmiste": senaryo_sonuc.get(ad, {})})
    return {"tarih": f"{son:%Y-%m-%d}", "olcut": f"{bakis} haftalık getiri",
            "guclu_sektorler": [{"sektor": s, f"guc_{bakis}h": float(v),
                                 "guc_26h": float(g26[s]) if s in g26 and pd.notna(g26[s]) else None}
                                for s, v in sira.head(n).items()],
            "tum_sektorler": [{"sektor": s, f"guc_{bakis}h": float(v)} for s, v in sira.items()],
            f"bist100_{bakis}h": bist100_degisim(bist100, son, bakis),
            "acik_senaryolar": acik, "senaryo_gecmisi": senaryo_sonuc}


def tuttu_mu(r: dict | None, olumlu: bool) -> str:
    """Önceden kararlaştırılan eşik: rastgele sektörlerin %90'ı ve olayların %60'ında doğru yön, en az 5 olay."""
    if not r or r["olay"] < 5:
        return "olay az, karar verilemez"
    if olumlu:
        ok = r["yuzdelik"] >= 0.90 and r["onde"] >= 0.60
    else:
        ok = r["yuzdelik"] <= 0.10 and r["onde"] <= 0.40
    return "**tuttu**" if ok else "tutmadı"


# ----------------------------------------------------------------- çalıştırma
def _y(v, isaret=True):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"%{v*100:+.1f}" if isaret else f"%{v*100:.0f}"


def main() -> int:
    import borsapy as bp

    from src import dagilim_testi as dt
    from src import dogruluk as dg
    from src import evren as ev
    from src import geri_test, sinyal_testi

    bas_veri = "2005-01-01"
    evren_kodlar = [c["symbol"] for c in bp.Index("XUTUM").components]
    fiyatlar, endeks, enflasyon = sinyal_testi.uzun_veri(evren_kodlar, bas_veri)
    idx = endeks.index
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx)
    getiri = kapanis.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(-0.6, 1.5)
    harita = ev.sektor_haritasi()
    sek_g = sepetler(getiri, harita)
    print(f"[bilgi] {sek_g.shape[1]} sektör sepeti, {len(idx)} hafta", file=sys.stderr)

    brent = dolar = faiz = None
    try:
        import yfinance as yf
        b = yf.Ticker("BZ=F").history(start=bas_veri, auto_adjust=False)["Close"]
        b.index = pd.to_datetime(b.index).tz_localize(None)
        brent = b.resample("W-FRI").last()
    except Exception as e:
        print(f"[uyari] Brent: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        from src.piyasa import fx_gecmis
        dolar = geri_test._gunluk_kapanis_haftalik(fx_gecmis("USD", baslangic=str(bas_veri)[:10]))
    except Exception as e:
        print(f"[uyari] dolar: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        _, f, *_ = dt.veri_topla(bas_veri, vergi_sonrasi=False)
        if f is not None:
            faiz = f[~f.index.duplicated(keep="last")].sort_index().resample("W-FRI").last().ffill()
    except Exception as e:
        print(f"[uyari] faiz: {type(e).__name__}: {e}", file=sys.stderr)
    tetik = tetikleyiciler(brent, faiz, dolar, idx)

    kilit = dg.kilit_tarihi()
    acik = dg.kilit_acik_mi("sektor_senaryo")
    if acik:
        dg.kilit_acilisi_kaydet("sektor_senaryo")
    gelistirme = sek_g if acik else sek_g[sek_g.index < kilit - pd.Timedelta(weeks=26)]

    # 1. Senaryolar
    sen_md, sen_sonuc = [], {}
    for ad, (aciklama, olumlu, olumsuz) in SENARYOLAR.items():
        if ad not in tetik:
            sen_md.append(f"### {aciklama}\n\nVeri alınamadı.\n")
            continue
        ol = [t for t in olaylar(tetik[ad]) if t in gelistirme.index]
        sen_md.append(f"### {aciklama}\n\nOlay sayısı: {len(ol)} ({', '.join(f'{t:%m.%Y}' for t in ol[:12])}"
                      f"{' …' if len(ol) > 12 else ''}).\n")
        satir = ["| Beklenti | Sektörler | Ufuk | Olay | Ortalama fazla getiri | Koşulsuz ortalama | Doğru yönde olay | "
                 "Rastgele sektörlere göre yüzdelik | Sonuç |", "|" + "---|" * 9]
        sen_sonuc[ad] = {}
        for yon, hedef in (("olumlu", olumlu), ("olumsuz", olumsuz)):
            if not hedef:
                continue
            for u, h in UFUKLAR.items():
                r = olay_testi(gelistirme, ol, hedef, h)
                k = kosulsuz(gelistirme, hedef, h)
                if not r:
                    satir.append(f"| {yon} | {', '.join(hedef)} | {u} | 0 | – | – | – | – | olay yok |")
                    continue
                dogru = r["onde"] if yon == "olumlu" else 1 - r["onde"]
                hukum = tuttu_mu(r, yon == "olumlu")
                sen_sonuc[ad][f"{yon} {u}"] = {"olay": r["olay"], "fazla": r["fazla"], "hukum": hukum.strip("*")}
                satir.append(f"| {yon} | {', '.join(hedef)} | {u} | {r['olay']} | {_y(r['fazla'])} | {_y(k)} | "
                             f"{_y(dogru, False)} | {_y(r['yuzdelik'], False)} | {hukum} |")
        sen_md += ["\n".join(satir), ""]

    # 2. Zamanlama
    bas = pd.Timestamp("2006-01-01")
    bit = gelistirme.index[-1]
    tablo, fazla6 = zamanlama_tablosu(gelistirme, bas, bit)
    n_deneme = dg.deneme_sayisi() + len(fazla6) + 2 * sum(len(v[1]) + len(v[2]) for v in SENARYOLAR.values())
    dsr = []
    for ad, f in fazla6.items():
        dg.deneme_kaydet("sektor_senaryo", ad, "6 ay", f)
        d = dg.deflated_sharpe(f, n_deneme, dg.sharpe_varyansi("6 ay"))
        dsr.append(d["dsr"] if d and d.get("dsr") is not None else np.nan)
    tablo["Deflated Sharpe (eşit ağırlık üstü)"] = dsr
    gos = tablo.copy()
    for c in gos.columns[1:]:
        gos[c] = gos[c].map(lambda v: _y(v, False) if "yüzdelik" in c or "Deflated" in c else _y(v))

    durum = su_an(sek_g, tetik, sen_sonuc, bist100=endeks)
    (KOK / "data").mkdir(exist_ok=True)
    (KOK / "data" / "sektor_senaryo.json").write_text(json.dumps(durum, ensure_ascii=False, indent=1), encoding="utf-8")

    su_an_md = [f"- En güçlü 3 sektör (13 hafta): " + ", ".join(f"{x['sektor']} ({_y(x['guc_13h'])})"
                                                              for x in durum["guclu_sektorler"])]
    for a in durum["acik_senaryolar"]:
        gec = "; ".join(f"{k}: {v['hukum']}" for k, v in a["gecmiste"].items()) or "geçmiş sonucu yok"
        su_an_md.append(f"- Açık senaryo: {a['aciklama']}. Beklenen olumlu: {', '.join(a['olumlu']) or '–'}; "
                        f"olumsuz: {', '.join(a['olumsuz']) or '–'}. Geçmişte: {gec}.")
    if not durum["acik_senaryolar"]:
        su_an_md.append("- Şu an açık senaryo tetikleyicisi yok.")

    metin = "\n".join([
        f"# Doğru zamanda doğru sektör: senaryolar ve zamanlama ({date.today():%d.%m.%Y})", "",
        f"Veri: {sek_g.index[0]:%m.%Y} – {sek_g.index[-1]:%m.%Y}, {sek_g.shape[1]} sektör sepeti (bugünkü endeks "
        "üyelerinin eşit ağırlığı, en az 3 hisse). Kurallar önceden sabitlendi (config/on_kayit.yaml). "
        + ("Kilitli dönem (2026) bu çalıştırmada açık." if acik else
           "Kilitli dönem (2026) ve ona taşan son 26 hafta testten çıkarıldı.")
        + " Bilgi amaçlıdır, yatırım tavsiyesi değildir.", "",
        "## Şu an", "", *su_an_md, "",
        "## 1. Senaryo tetikleyicileri tutuyor mu?", "",
        "Her olayda hedef sektörlerin sonraki 13/26 haftada tüm sektörlerin eşit ağırlığından ne kadar iyi gittiği. "
        "\"Koşulsuz\" aynı sektörlerin olay olmayan zamanlar dahil ortalamasıdır; senaryonun katkısı farktadır. "
        "Tuttu sayılması için: en az 5 olay, rastgele sektörlerin %90'ından iyi (olumsuzda %10'undan kötü) ve "
        "olayların %60'ında doğru yön.", "", *sen_md,
        "## 2. Zamanlama: sektör ne zaman değiştirilmeli?", "",
        "En güçlü 3 sektörü eşit ağırlıkla tutan strateji; %0,4 gidiş-dönüş maliyeti. Rastgele: her çeyrek rastgele "
        "3 sektör seçen 300 portföy. Deflated Sharpe, eşit ağırlık üstü 6 aylık getiriyle ve denenen tüm kurallar "
        "hesaba katılarak.", "",
        gos.to_markdown(index=False), "",
        "## Sınırlar", "",
        "- Sektör sepetleri bugünkü endeks üyelerinden kurulur; borsadan çıkanların sektörü bilinmediği için sepette yok.",
        "- Yabancı ve fon akışının ücretsiz geçmiş verisi olmadığı için \"para nereye akıyor\" yalnız sektörlerin göreli "
        "gücüyle ölçüldü.",
        "- Olay sayıları az (özellikle petrol şoku); sonuçlar işaret düzeyindedir.",
    ]) + "\n"
    yol = KOK / "raporlar" / f"sektor_senaryo_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
