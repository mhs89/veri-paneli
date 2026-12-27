"""Tüm BIST için tek seferde temel oranlar: İş Yatırım hisse tarama ekranı (borsapy Screener).

Her hisse için ayrı istek atmak yerine tek sorguda F/K, FD/FAVÖK, PD/DD, temettü, ROE, FAVÖK marjı,
yabancı payı ve değişimi, hedef fiyat gelir. Sektör bilgisi sektör başına ayrı sorguyla eklenir.
NOT: Canlı veriyle ilk çalıştırmada sütunlar `raporlar/_tanilama/evren_sutunlar.md` dosyasına yazılır.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent

# İş Yatırım ölçüt adı (borsapy) -> bizim sütun adı, birim dönüşümü
OLCUTLER = {
    "pe": ("fk", 1), "ev_ebitda": ("fd_favok", 1), "pb": ("pddd", 1),
    "dividend_yield": ("temettu_verimi", 0.01), "roe": ("roe", 0.01),
    "ebitda_margin": ("favok_marji", 0.01), "net_margin": ("net_marj", 0.01),
    "foreign_ratio": ("yabanci_payi", 0.01), "foreign_ratio_1m_change": ("yabanci_degisim_1a_puan", 1),  # göreli % (yüzde puan değil; tarama.yabanci_degisim_puan)
    "target_price": ("hedef_isy", 1), "upside_potential": ("potansiyel_isy", 0.01),
    "return_1y": ("getiri_1y_goreceli", 0.01),
    "price": ("kapanis_isy", 1),   # eder_denetimi 15.12.2026: çarpanların ve piyasa değerinin fiyatı (src/fiyat_olcek.py)
    "market_cap": ("piyasa_degeri_mn_tl", 1), "volume_3m": ("hacim_3a_mn_usd", 1),
    "pe_hist_avg": ("fk_tarihsel_ort", 1), "ev_ebitda_hist_avg": ("fd_favok_tarihsel_ort", 1),
}

# BIST sektör endeksleri -> sektör grubu. Hisse ilk eşleşen gruba atanır (özelden genele).
SEKTOR_ENDEKSLERI = {
    "XBANK": "Banka", "XSGRT": "Sigorta", "XFINK": "Finansal kiralama/faktoring", "XAKUR": "Aracı kurum",
    "XGMYO": "GYO", "XYORT": "Yatırım ortaklığı", "XHOLD": "Holding",
    "XMANA": "Metal ana", "XMESY": "Metal eşya, makine", "XKMYA": "Kimya, petrol, plastik", "XGIDA": "Gıda, içecek",
    "XTEKS": "Tekstil", "XTAST": "Taş, toprak (çimento)", "XKAGT": "Kağıt, basım", "XELKT": "Elektrik",
    "XILTM": "İletişim", "XULAS": "Ulaştırma", "XTRZM": "Turizm", "XINSA": "İnşaat", "XTCRT": "Ticaret",
    "XBLSM": "Bilişim", "XSPOR": "Spor",
}


def sektor_grubu(sektor: str | None) -> str:
    return sektor or "diğer"


# BIST "Metal eşya, makine" sınıfı çok geniş (otomotiv, beyaz eşya, trafo/şalt, savunma, makine): puandaki sektör içi
# sıra iş alanına göre alt gruplarda yapılır (13.12.2026, Mustafa "Bunları yapalım"). Alt grup config/alt_sektor.yaml'dan.
# 5'ten az hissesi olan alt grupta temel_skor.goreceli_puanlar zaten tüm evren içindeki sıraya düşer.
METAL_ESYA = "Metal eşya, makine"
METAL_BOL = True   # src/puan_farki.py eski/yeni kıyası için kapatabilir
METAL_ALT = {"Otomotiv üreticileri": "Otomotiv", "Otomotiv yan sanayi": "Otomotiv",
             "Beyaz eşya ve elektronik": "Beyaz eşya", "Elektrik ekipmanı (trafo, şalt, pano, kablo)": "Enerji ekipmanı"}


def puan_grubu(kod: str, sektor: str | None, alt: dict[str, str] | None = None) -> str:
    """Skordaki sektör içi sıranın grubu: BIST sektörü; Metal eşya, makine iş alanına göre bölünür."""
    g = sektor_grubu(sektor)
    if g != METAL_ESYA or not METAL_BOL:
        return g
    if alt is None:
        from src import adil_aralik

        alt = adil_aralik.alt_sektor_haritasi()
    return f"{METAL_ESYA}: {METAL_ALT.get(alt.get(str(kod).upper()), 'makine ve diğer')}"


# BIST'in yalnızca Holding endeksine (XHOLD) koyduğu ama faaliyeti tek bir sektörde olan şirketler.
# Skor bu şirketleri holdinglerle kıyaslamasın ve finans şirketi saymasın (kırmızı bayraklar kapanmasın).
HOLDING_DISI = {"TAVHL": "Ulaştırma", "SISE": "Taş, toprak (çimento)"}


def sektor_haritasi() -> dict[str, str]:
    """Hisse kodu -> sektör grubu (BIST sektör endekslerinin bileşenlerinden; HOLDING_DISI önceliklidir)."""
    import borsapy as bp

    harita: dict[str, str] = {}
    for endeks, ad in SEKTOR_ENDEKSLERI.items():
        try:
            for c in bp.Index(endeks).components:
                harita.setdefault(c["symbol"], ad)
        except Exception as e:
            print(f"[uyari] sektör endeksi {endeks}: {e}", file=sys.stderr)
    for kod, ad in HOLDING_DISI.items():
        if harita.get(kod) in (None, "Holding"):
            harita[kod] = ad
    # Elle eşleme (config/sektor_eslesme.yaml) endeks üyeliğinden önce gelir: endekste olmayan ya da endeksi iş
    # modelini yansıtmayan hisseler skorda da doğru grupta puanlansın (10.12.2026: ASELS, MPARK, KTLEV, TRALT gibi
    # ~25 likit hisse skorda sektörsüz "diğer" grubundaydı).
    from src import sektor_eslesme
    harita.update(sektor_eslesme.elle_esleme())
    return harita


def endeks_uyeleri(endeks: str = "XU100") -> set[str]:
    import borsapy as bp

    try:
        return {c["symbol"] for c in bp.Index(endeks).components}
    except Exception as e:
        print(f"[uyari] {endeks} bileşenleri: {e}", file=sys.stderr)
        return set()


def _ekran(olcut: str | None = None) -> pd.DataFrame:
    """Tek ölçütlü tarama: ölçütü olmayan hisse yalnızca o sorgudan düşer, diğerlerinden düşmez."""
    from borsapy.screener import Screener

    sc = Screener()
    sc.add_filter("price", min=0, max=100000)
    if olcut and olcut != "price":
        sc.add_filter(olcut, min=-1e9, max=1e9)
    return sc.run()


def evren_verisi(tanilama: bool = True, hesap_oranlar: bool = True) -> pd.DataFrame:
    """Tüm BIST: her ölçüt ayrı sorguyla alınıp birleştirilir; sektör ve BIST 100 üyeliği eklenir.

    hesap_oranlar: F/K, PD/DD, FD/FAVÖK, ROE ve marjlar mali tablolardan bizim hesabımızla değiştirilir
    (src/oranlar.py, data/oranlar.csv; İş Yatırım'ın hazır değeri <oran>_isy sütununda kalır)."""
    from borsapy._providers.isyatirim_screener import get_screener_provider

    saglayici = get_screener_provider()
    parcalar = []
    for olcut, (ad, carpan) in OLCUTLER.items():
        kimlik = saglayici.CRITERIA_MAP.get(olcut)
        try:
            ham = _ekran(olcut)
        except Exception as e:
            print(f"[uyari] tarama ekranı {olcut}: {e}", file=sys.stderr)
            continue
        sutun = next((c for c in (f"criteria_{kimlik}", olcut) if c in ham.columns), None)
        if sutun is None or ham.empty:
            print(f"[uyari] tarama ekranı {olcut}: sütun yok ({list(ham.columns)[:6]})", file=sys.stderr)
            continue
        parca = ham.set_index("symbol")[[sutun]].rename(columns={sutun: ad})
        parca[ad] = pd.to_numeric(parca[ad], errors="coerce") * carpan
        parcalar.append(parca[~parca.index.duplicated()])
    if not parcalar:
        raise RuntimeError("İş Yatırım tarama ekranından veri alınamadı")
    df = pd.concat(parcalar, axis=1)
    df.index.name = "kod"
    sektorler = sektor_haritasi()
    df["sektor"] = [sektorler.get(k) for k in df.index]
    from src import adil_aralik
    alt = adil_aralik.alt_sektor_haritasi()
    df["sektor_grubu"] = [puan_grubu(k, s, alt) for k, s in zip(df.index, df["sektor"])]
    df["bist100"] = df.index.isin(endeks_uyeleri("XU100"))
    if hesap_oranlar:
        from src import oranlar
        try:
            df = oranlar.evrene_uygula(df, oranlar.oku())
        except Exception as e:
            print(f"[uyari] hesaplanan oranlar uygulanamadı, İş Yatırım oranları kullanılıyor: {e}", file=sys.stderr)
        from src import carpan_gecmisi
        df = carpan_gecmisi.evrene_uygula(df)      # çok yıllık ortalama: dönemi belli kendi 5 yılımız (yalnız adil değer ve kendi geçmişi yazısı)
    if tanilama:
        (KOK / "raporlar" / "_tanilama").mkdir(parents=True, exist_ok=True)
        dolu = df.notna().mean().map(lambda v: f"%{v*100:.0f}")
        (KOK / "raporlar" / "_tanilama" / "evren_sutunlar.md").write_text(
            f"Hisse sayısı: {len(df)}, BIST 100 üyesi: {int(df['bist100'].sum())}, sektörü bulunan: {int(df['sektor'].notna().sum())}\n\n"
            f"Sütun doluluk oranları:\n\n{dolu.to_markdown()}\n\n{df.head(5).to_markdown()}\n", encoding="utf-8")
    return df
