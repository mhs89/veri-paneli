"""Çeyrek bilançolardan kalite ölçütleri ve kırmızı bayraklar.

Not: İş Yatırım çeyrek sütunları yıl başından birikimli olabilir; bu yüzden oranlar aynı sütunun
kalemleri arasında hesaplanır (toplama yapılmaz).

Kırmızı bayraklar (octacity-org/vigil fikri, kendi uygulamamız):
1. Brüt marj kırılması: son çeyrek brüt marjı geçen yılın aynı çeyreğinden 5 puandan fazla düşük (mevsimsellik);
   geçen yılın verisi yoksa önceki 4 çeyreğin ortalamasıyla kıyaslanır.
2. Kâr nakde dönmüyor: son 12 ay net kâr pozitif ama faaliyet nakit akışı net kârın yarısından az.
Holding, banka, sigorta ve kârının büyük kısmı iştiraklerden (özkaynak yöntemi) gelen şirketlerde 1 ve 2
uygulanmaz: konsolidasyon ve nakit olmayan iştirak kârı yanlış alarm verir.
3. Geçmiş rakam değişikliği: daha önce kaydedilen çeyrek rakamları sonradan %2'den fazla değişmiş.

Kalem adları İş Yatırım'ın Türkçe başlıklarıdır; anahtar kelimeyle eşleştirilir.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
ARSIV = KOK / "data" / "bilanco_arsiv"

KALEMLER = {
    "satis": ["satış gelirleri", "hasılat"],
    "brut_kar": ["brüt kar", "brüt kâr", "ticari faaliyetlerden brüt kar"],
    "net_kar": ["sürdürülen faaliyetler dönem karı", "net dönem karı", "dönem net kar"],
    "faaliyet_nakit": ["işletme faaliyetlerinden", "faaliyetlerden elde edilen nakit akış"],
    "ozkaynak": ["ana ortaklığa ait özkaynaklar", "özkaynaklar"],
    "istirak_kari": ["özkaynak yöntemiyle değerlenen", "iştiraklerin kar", "iştirak kar"],
    "esas_faaliyet": ["esas faaliyet kar", "faaliyet karı (zararı)", "net faaliyet kar"],
    "vergi_oncesi": ["vergi öncesi kar"],
}

FINANSAL_ANAHTAR = ["holding", "banka", "sigorta", "mali", "finans", "yatırım ortaklı", "faktoring", "leasing", "kiralama",
                    "aracı kurum", "menkul değer", "emeklilik"]


def finansal_mi(m: dict) -> bool:
    """Holding / banka / sigorta / finansal kiralama: brüt marj ve nakit dönüşümü bayrakları uygulanmaz."""
    if m.get("banka"):
        return True
    from src import temel_skor   # döngüsel içe aktarımı önlemek için burada
    g = _norm(m.get("sektor_grubu") or "").strip()
    if not temel_skor.FINANS_GRUP_ESAS:   # eski kural (puan_farki kıyası)
        metin = _norm(f"{m.get('sektor_grubu') or ''} {m.get('sektor') or ''}")
    else:
        metin = g if g and g not in ("diğer", "nan", "none") else _norm(m.get("sektor") or "")   # BIST grubu esas
    return any(a in metin for a in FINANSAL_ANAHTAR)


def _norm(metin: str) -> str:
    """Türkçe büyük/küçük harf farklarını giderir (İ -> i, I -> ı)."""
    return metin.replace("İ", "i").replace("I", "ı").lower().replace("i̇", "i").strip()


def kalem(df: pd.DataFrame, anahtar: str) -> pd.Series | None:
    """Kalem adını anahtar kelimelerle bulur; ilk eşleşen satırı döndürür."""
    if df is None or df.empty:
        return None
    adlar = pd.Series([_norm(str(i)) for i in df.index], index=range(len(df.index)))
    for kelime in KALEMLER[anahtar]:
        eslesen = adlar[adlar.str.contains(_norm(kelime), regex=False)]
        if len(eslesen):
            s = pd.to_numeric(df.iloc[eslesen.index[0]], errors="coerce")
            s.attrs["nominal"] = bool(df.attrs.get("nominal"))
            return s
    return None


def _ceyrek_sirala(seri: pd.Series) -> pd.Series:
    return seri.sort_index()  # sütunlar "2026Q3" biçiminde, alfabetik = kronolojik


def tek_ceyrek(seri: pd.Series) -> pd.Series:
    """İş Yatırım çeyrek verisi yıl başından birikimlidir (Q2 = 6 aylık). Tek çeyreğe çevirir:
    Q1 aynen, Qn = birikimli(Qn) - birikimli(Qn-1). Önceki çeyrek yoksa o dönem boş kalır.
    TMS 29 döneminde birikimli(Qn-1) önce Qn sonu TL'sine çevrilir (src/tms29.py); enflasyon muhasebesi
    uygulamayan şirkette (seri.attrs['nominal'], src/nominal.py) düz fark alınır."""
    from src import tms29

    s = _ceyrek_sirala(seri.dropna())
    sozluk = {str(k): float(v) for k, v in s.items()}
    if seri.attrs.get("nominal"):
        sozluk["_nominal"] = True
    sonuc = {}
    for donem, deger in s.items():
        d = str(donem)
        if len(d) == 6 and d[4] == "Q" and d[5] in "1234":
            t = tms29.tek_ceyrek(sozluk, int(d[:4]), int(d[5]))
            if t is not None:
                sonuc[donem] = t
        else:
            sonuc[donem] = deger
    return pd.Series(sonuc, dtype=float)


def kalite_ve_bayraklar(gelir: pd.DataFrame, nakit: pd.DataFrame | None, bilanco: pd.DataFrame | None,
                        finansal: bool = False) -> dict:
    sonuc: dict = {"kirmizi_bayraklar": []}
    satis, brut = kalem(gelir, "satis"), kalem(gelir, "brut_kar")
    net = kalem(gelir, "net_kar")
    istirak = kalem(gelir, "istirak_kari")
    if not finansal and istirak is not None and net is not None:
        ortak = pd.concat([istirak, net], axis=1, keys=["i", "n"]).dropna().sort_index()
        if len(ortak) and ortak["n"].iloc[-1] > 0 and ortak["i"].iloc[-1] > 0.3 * ortak["n"].iloc[-1]:
            finansal = True   # kârın %30'dan fazlası iştiraklerden: nakit dönüşümü yanıltıcı
    sonuc["bayrak_muaf"] = finansal
    if satis is not None and brut is not None and not finansal:
        ts, tb = tek_ceyrek(satis), tek_ceyrek(brut)
        marj = _ceyrek_sirala((tb / ts[ts > 0]).dropna())
        son_d = str(marj.index[-1]) if len(marj) else ""
        gecen_yil = f"{int(son_d[:4]) - 1}{son_d[4:]}" if len(son_d) == 6 and son_d[4] == "Q" else None
        if gecen_yil and gecen_yil in marj.index:
            onceki, ad = marj[gecen_yil], f"geçen yılın aynı çeyreği %{marj[gecen_yil]*100:.0f}"
        elif len(marj) >= 3:
            onceki = marj.iloc[:-1].tail(4).mean()
            ad = f"önceki çeyrekler ort. %{onceki*100:.0f}"
        else:
            onceki = None
        if onceki is not None and marj.iloc[-1] < onceki - 0.05:
            sonuc["kirmizi_bayraklar"].append(f"Brüt marj kırılması (son çeyrek %{marj.iloc[-1]*100:.0f}, {ad})")
    fn = kalem(nakit, "faaliyet_nakit") if nakit is not None else None
    if fn is None:
        fn = kalem(gelir, "faaliyet_nakit")
    if net is not None and fn is not None:
        ortak = pd.concat([net, fn], axis=1, keys=["net", "fn"]).dropna().sort_index()
        if len(ortak):
            son = ortak.iloc[-1]
            if son["net"] > 0 and not finansal:
                sonuc["nakit_donusumu"] = son["fn"] / son["net"]
                if son["fn"] < 0.5 * son["net"]:
                    sonuc["kirmizi_bayraklar"].append("Kâr nakde dönmüyor (faaliyet nakit akışı net kârın yarısından az)")
    # Esas faaliyet payı (veri güvenilirliği V1): aynı (son) sütunda esas faaliyet kârı / vergi öncesi kâr
    ef, vo = kalem(gelir, "esas_faaliyet"), kalem(gelir, "vergi_oncesi")
    if ef is not None and vo is not None:
        ortak = pd.concat([ef, vo], axis=1, keys=["ef", "vo"]).dropna().sort_index()
        if len(ortak) and ortak["vo"].iloc[-1] > 0:
            sonuc["esas_faaliyet_payi"] = float(min(max(ortak["ef"].iloc[-1] / ortak["vo"].iloc[-1], -2.0), 3.0))
    oz = kalem(bilanco, "ozkaynak") if bilanco is not None else kalem(gelir, "ozkaynak")
    if net is not None and oz is not None and len(oz.dropna()) and len(net.dropna()):
        son_donem = _ceyrek_sirala(net.dropna()).index[-1]
        ceyrek = int(str(son_donem)[-1]) if str(son_donem)[-2:-1] == "Q" else 4
        ozk = _ceyrek_sirala(oz.dropna()).iloc[-1]
        if ozk > 0:
            sonuc["roe_bilanco"] = _ceyrek_sirala(net.dropna()).iloc[-1] * (4 / ceyrek) / ozk  # birikimli varsayımıyla yıllık
    return sonuc


def gecmis_degisiklik(kod: str, gelir: pd.DataFrame, esik: float = 0.02) -> str | None:
    """Önceki kayıtla karşılaştırır, sonra güncel rakamları kaydeder."""
    net = kalem(gelir, "net_kar")
    satis = kalem(gelir, "satis")
    if net is None and satis is None:
        return None
    yeni = {ad: {k: float(v) for k, v in s.dropna().items()} for ad, s in [("net_kar", net), ("satis", satis)] if s is not None}
    if gelir.attrs.get("nominal"):
        yeni["_nominal"] = {}   # işaret: bu kayıt düzeltilmiş (KAP'taki) rakamlarla yazıldı
    ARSIV.mkdir(parents=True, exist_ok=True)
    yol = ARSIV / f"{kod}.json"
    bayrak = None
    if yol.exists():
        eski = json.loads(yol.read_text(encoding="utf-8"))
        if "_nominal" in yeni and "_nominal" not in eski:
            eski = {}   # eski kayıt kaynağın büyütülmüş yıl sonuyla yazılmış: düzeltmenin farkı bayrak sayılmaz
        for ad, donemler in eski.items():
            for donem, deger in donemler.items():
                y = yeni.get(ad, {}).get(donem)
                if y is not None and deger and abs(y / deger - 1) > esik:
                    bayrak = f"Geçmiş rakam değişmiş ({ad} {donem}: {deger:,.0f} → {y:,.0f})"
                    break
            if bayrak:
                break
    yol.write_text(json.dumps(yeni, ensure_ascii=False, indent=1), encoding="utf-8")
    return bayrak


def topla(kod: str, tanilama: bool = False, finansal: bool = False) -> dict:
    import borsapy as bp

    t = bp.Ticker(kod)
    def al(fn):
        try:
            return fn()
        except Exception as e:
            print(f"[uyari] {kod} bilanço: {type(e).__name__}: {e}", file=sys.stderr)
            return None
    gelir = al(lambda: t.quarterly_income_stmt)
    nakit = al(lambda: t.quarterly_cashflow)
    bil = al(lambda: t.quarterly_balance_sheet)
    from src import nominal
    if nominal.listede_mi(kod):   # enflasyon muhasebesi uygulamayan şirket: yıl sonu sütunu KAP'taki tutara döner
        gelir, nakit, bil = (nominal.tabloyu_duzelt(kod, None, d) for d in (gelir, nakit, bil))
    if tanilama and gelir is not None:
        d = KOK / "raporlar" / "_tanilama"
        d.mkdir(parents=True, exist_ok=True)
        metin = ""
        for ad, df in [("Gelir tablosu", gelir), ("Nakit akış", nakit), ("Bilanço", bil)]:
            if df is not None:
                metin += f"## {ad}\n\nSütunlar: {list(df.columns)}\n\n" + "\n".join(f"- {i}" for i in df.index) + "\n\n"
        (d / f"kalemler_{kod}.md").write_text(metin, encoding="utf-8")
    if gelir is None:
        return {}
    sonuc = kalite_ve_bayraklar(gelir, nakit, bil, finansal=finansal)
    net = kalem(gelir, "net_kar")
    sonuc["dolu"] = net is not None and bool(net.notna().any())   # kaynak bazen satırları boş veriyor: bayrak "yok" sayılmasın
    b = gecmis_degisiklik(kod, gelir)
    if b:
        sonuc["kirmizi_bayraklar"].append(b)
    return sonuc
