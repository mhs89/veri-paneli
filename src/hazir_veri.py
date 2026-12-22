"""Hazır veri paketi: uygulama yeniden başlasa da raporlar baştan hesaplanmasın.

GitHub Actions (hazir_veri.yml) hafta içi sabah ve akşam şunları hesaplayıp tek dosyada toplar:
  - ortak veriler: tüm BIST oranları (evren), sektör oranları, sektör listesi
  - takip listesi (son taramada kriterlere uyanlar + eski sabit liste), favoriler ve portföydeki
    hisselerin raporları (sirket_raporu.olustur) ve temel tabloları (sirket_raporu.temel_tablolar)
  - çapraz veri kontrolü ("dogrulama"): fiyat ve oranlar bağımsız kaynakla karşılaştırılır (capraz_kontrol.py)

Paket `hazir-veri` dalına yazılır (her seferinde tek commit, üzerine yazılır): depo geçmişi büyümez,
ana dal değişmediği için uygulama yeniden başlamaz. Uygulama paketi açılışta okur, tazeyse anında
gösterir, eskiyse canlı çeker.

Puan ve karar hesabı değişmez: paket aynı fonksiyonların çıktısını saklar.
"""
from __future__ import annotations

import gzip
import io
import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

KOK = Path(__file__).resolve().parents[1]
DOSYA_ADI = "hazir.pkl.gz"
DAL = "hazir-veri"
SURUM = 1  # paket biçimi değişirse artırılır; eski paket okunmaz
TAZE_SAAT = 30  # bu kadar saatten eski kayıt kullanılmaz (hafta sonu için okuyucu 80 saate kadar kabul eder)
TR = ZoneInfo("Europe/Istanbul")


# ---------------------------------------------------------------- paket (okuma / yazma)

def yerel_yol() -> Path:
    """Betik elle çalıştırıldığında paketin yazıldığı yer (depoya girmez, .gitignore)."""
    return KOK / "hazir_cikti" / DOSYA_ADI


def yerel_klasor() -> Path | None:
    """Uygulamanın canlı hesapladığı sonuçları sakladığı disk klasörü; testlerde kapalı."""
    if "pytest" in sys.modules:
        return None
    return Path.home() / ".cache" / "borsa_takip_hazir"


def paket_yaz(kayitlar: dict[str, tuple[object, datetime]]) -> bytes:
    """{ad: (veri, zaman)} -> gzip'li pickle."""
    tampon = io.BytesIO()
    with gzip.GzipFile(fileobj=tampon, mode="wb", mtime=0) as g:
        pickle.dump({"surum": SURUM, "uretim": datetime.now(TR), "kayitlar": kayitlar}, g,
                    protocol=pickle.HIGHEST_PROTOCOL)
    return tampon.getvalue()


def paket_oku(ham: bytes | None) -> dict[str, tuple[object, datetime]]:
    """Paketi açar; bozuk, eski biçimli ya da boşsa {}."""
    if not ham:
        return {}
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(ham)) as g:
            paket = pickle.load(g)
    except Exception as e:
        print(f"[uyari] hazır veri paketi okunamadı: {type(e).__name__}: {e}", file=sys.stderr)
        return {}
    if not isinstance(paket, dict) or paket.get("surum") != SURUM:
        return {}
    return paket.get("kayitlar") or {}


# Paket üretim saatleri (hafta içi, İstanbul; .github/workflows/zamanlayici.yml ile aynı)
URETIM_SAATLERI = [(6, 30), (18, 45)]
KACIRMA_PAYI = 40 * 60  # zamanlama gecikebilir: saatten 40 dk sonra hâlâ çalışma yoksa kaçmış sayılır


# Uygulama yedeğinin izlediği hafta içi işler (İstanbul; zamanlayici.yml ile aynı saatler). Sıra önemli:
# oranlar pakete girer, denetim sabahki paketi okur. "once" işi kaçmışsa ya da sürüyorsa sonraki beklenir.
YEDEK_ISLER = [
    {"is": "oranlar.yml", "saatler": [(6, 0)], "once": None},
    {"is": "hazir_veri.yml", "saatler": URETIM_SAATLERI, "once": "oranlar.yml"},
    {"is": "denetim.yml", "saatler": [(7, 15)], "once": "hazir_veri.yml"},
]


def kacan_saat(simdi: datetime, son_calisma: datetime | None,
               saatler: list[tuple[int, int]] | None = None) -> datetime | None:
    """Payı geçmiş son çalışma saati; o saatten beri çalışma yoksa o saat, varsa None.

    saatler verilmezse hazır veri paketinin üretim saatleri kullanılır.
    """
    from datetime import timedelta

    simdi = simdi.astimezone(TR)
    for gun in range(8):
        tarih = (simdi - timedelta(days=gun)).date()
        if tarih.weekday() >= 5:
            continue
        for saat, dakika in sorted(saatler or URETIM_SAATLERI, reverse=True):
            an = datetime(tarih.year, tarih.month, tarih.day, saat, dakika, tzinfo=TR)
            if (simdi - an).total_seconds() >= KACIRMA_PAYI:
                return an if son_calisma is None or son_calisma < an else None
    return None


def yedek_baslatilacaklar(simdi: datetime, calismalar: dict[str, dict | None]) -> list[tuple[str, datetime]]:
    """Zamanlaması kaçmış ve şimdi başlatılabilecek işler: [(iş akışı dosyası, kaçan saat)].

    calismalar: iş -> son çalışma {"durum": ..., "zaman": datetime | None}; None = durum okunamadı.
    Bir iş, saati kaçmışsa, son çalışması bitmişse ve önceki işi ne kaçmış ne sürüyorsa başlatılır.
    Durumu okunamayan iş körlemesine başlatılmaz ve sonraki işi de bekletir.
    """
    bekleyen: set[str] = set()
    sonuc = []
    for t in YEDEK_ISLER:
        c = calismalar.get(t["is"])
        if c is None or c.get("durum") != "completed":
            bekleyen.add(t["is"])
            continue
        kacan = kacan_saat(simdi, c.get("zaman"), t["saatler"])
        if kacan is None:
            continue
        bekleyen.add(t["is"])
        if t["once"] not in bekleyen:
            sonuc.append((t["is"], kacan))
    return sonuc


def taze_mi(zaman: datetime | None, simdi: datetime | None = None, saat: float = TAZE_SAAT) -> bool:
    """Kayıt yeterince yeni mi. Hafta sonu ve pazartesi sabahı cuma akşamı verisi geçerlidir."""
    if zaman is None:
        return False
    simdi = simdi or datetime.now(TR)
    if zaman.tzinfo is None:
        zaman = zaman.replace(tzinfo=TR)
    yas = (simdi - zaman).total_seconds() / 3600
    if simdi.weekday() >= 5 or (simdi.weekday() == 0 and simdi.hour < 10):
        saat = max(saat, 80)
    return 0 <= yas <= saat


def kayit_al(kayitlar: dict, ad: str, simdi: datetime | None = None):
    """(veri, zaman) tazeyse, değilse None."""
    k = kayitlar.get(ad)
    if not k:
        return None
    veri, zaman = k
    return (veri, zaman) if taze_mi(zaman, simdi) else None


# ---------------------------------------------------------------- hangi hisseler

def _yaml_kodlar(yol: Path, anahtar: str) -> list[str]:
    try:
        veri = yaml.safe_load(yol.read_text(encoding="utf-8")) or {}
    except Exception:
        return []
    ogeler = veri.get(anahtar) or []
    return [str(o["kod"] if isinstance(o, dict) else o).upper().strip() for o in ogeler
            if (o.get("kod") if isinstance(o, dict) else o)]


def hisse_listesi() -> list[str]:
    """Takip listesi (son taramada uyanlar + eski sabit liste) + tüm favoriler + portföydekiler."""
    from src import sirket_raporu as sr, tarama

    kodlar: list[str] = []
    try:
        from src import canli_takip

        listeler = canli_takip.listeler()
        if listeler:
            df = listeler[max(listeler)]
            esik = sr.ayarlari_oku()["kriter_karari"]["uygun_skor"]
            df = df[pd.to_numeric(df["skor"], errors="coerce") >= esik]
            kodlar += [str(k).upper() for k in df["kod"]]
    except Exception as e:
        print(f"[uyari] kriter listesi: {e}", file=sys.stderr)
    try:
        kodlar += tarama.takip_listesi()
    except Exception:
        pass
    portfoy = KOK / "portfoy"
    for yol in [portfoy / "favoriler.yaml", *portfoy.glob("kullanicilar/*/favoriler.yaml")]:
        kodlar += _yaml_kodlar(yol, "favoriler")
    for yol in [portfoy / "pozisyonlar.yaml", *portfoy.glob("kullanicilar/*/pozisyonlar.yaml")]:
        kodlar += _yaml_kodlar(yol, "pozisyonlar")
    return list(dict.fromkeys(k for k in kodlar if k and k.isalnum()))


ISLEM_GOREN_ALT_SINIR = 300  # bundan az kod gelirse liste eksik sayılır, süzme yapılmaz


def islem_gorenleri_suz(ciftler: list[tuple[str, str]], islem_goren: set[str] | None
                        ) -> tuple[list[tuple[str, str]], list[str]]:
    """KAP şirket listesinden borsada işlem görmeyenleri ayıklar: (kalanlar, çıkarılan kodlar).

    KAP listesinde yalnız borçlanma aracı ihraç eden ya da paylarını borsada işlem görmeyen şirketler de
    var (fiyat verisi yok). İşlem görenler: İş Yatırım tarama ekranındaki (ortak_evren) ve endeks
    üyeliklerindeki kodlar. Bu küme alınamaz ya da şüpheli derecede küçükse liste olduğu gibi döner."""
    kume = {str(k).upper().strip() for k in (islem_goren or ()) if k}
    if len(kume) < ISLEM_GOREN_ALT_SINIR:
        return list(ciftler), []
    kalan = [(k, a) for k, a in ciftler if k in kume]
    cikan = sorted({k for k, _ in ciftler if k not in kume})
    return kalan, cikan


def islem_gormuyor(kod: str, islem_goren: set[str] | frozenset | None) -> bool:
    """Kod borsada işlem görmüyor mu (ör. ADBNK: yalnız tahvil ihraç eder, TradingView "invalid symbol" verir)?
    Küme alınamaz ya da şüpheli derecede küçükse False (bilinmiyorsa engelleme yapılmaz)."""
    kume = {str(k).upper().strip() for k in (islem_goren or ()) if k}
    if len(kume) < ISLEM_GOREN_ALT_SINIR or not kod:
        return False
    return str(kod).upper().strip() not in kume


# ---------------------------------------------------------------- üretim (Actions)

ENDEKSLER = ("XU030", "XU100", "XYLDZ", "XUTUM")  # XUTUM: arama listesindeki işlem görenler için


def uret(kodlar: list[str] | None = None, es_zamanli: int = 4) -> dict[str, tuple[object, datetime]]:
    from src import evren, metrikler, sirket_raporu as sr, tms29

    tms29.yukle()  # hazır raporlardaki tek çeyrek / son 12 ay rakamları TMS 29 düzeltmeli olsun (ağ yoksa düzeltmesiz)
    kayitlar: dict[str, tuple[object, datetime]] = {}

    def koy(ad, fn):
        bas = time.time()
        try:
            kayitlar[ad] = (fn(), datetime.now(TR))
            print(f"[hazir] {ad}: {time.time() - bas:.0f} sn")
        except Exception as e:
            print(f"[uyari] hazır veri {ad}: {type(e).__name__}: {e}", file=sys.stderr)

    def sirketler():
        import borsapy as bp
        df = bp.companies()
        return [(str(r["ticker"]).strip().upper(), str(r.get("name") or "").strip()) for _, r in df.iterrows()]

    ortak = [("ortak_evren", lambda: evren.evren_verisi(tanilama=False)),
             ("ortak_oranlar", sr.piyasa_oranlari),
             ("ortak_sektorler", sr.sektorler),
             # Sayfaların ilk açılışını bekleten, gün içinde değişmeyen listeler
             ("ortak_sektor_haritasi", evren.sektor_haritasi),
             ("ortak_sirketler", sirketler),
             # Özet'teki küresel piyasa kartı (yalnız bilgi): canlı veri alınamazsa bu kayıt gösterilir
             ("ortak_kuresel", lambda: __import__("src.kuresel", fromlist=["topla"]).topla()),
             # Günün en çok yükselen/düşenleri: canlı alınamazsa bu kayıt gösterilir
             ("ortak_hareketler", lambda: __import__("src.gun_hareketleri", fromlist=["cek"]).cek())]
    ortak += [(f"ortak_endeks_{e}", lambda e=e: sorted(evren.endeks_uyeleri(e))) for e in ENDEKSLER]
    with ThreadPoolExecutor(max_workers=4) as h:
        list(h.map(lambda x: koy(*x), ortak))
    ev = kayitlar.get("ortak_evren", (None,))[0]
    oranlar = kayitlar.get("ortak_oranlar", (None,))[0]
    liste = kayitlar.get("ortak_sektorler", (None,))[0]

    from src import etiketler
    sira = etiketler.piyasa_degeri_sirasi(ev)
    kodlar = kodlar if kodlar is not None else hisse_listesi()
    print(f"[hazir] {len(kodlar)} hisse: {', '.join(kodlar)}")

    def hisse(kod):
        koy(f"rapor_{kod}", lambda: sr.olustur(kod, oranlar=oranlar, sektor_listesi=liste, evren_df=ev))
        banka = kod in metrikler.BANKALAR
        r = kayitlar.get(f"rapor_{kod}", (None,))[0]
        if r is not None:
            banka = bool(getattr(r, "banka", banka))
        koy(f"temel_{kod}", lambda: sr.temel_tablolar(kod, banka))
        # Bilgi etiketleri (skora girmez): 5 yıllık fiyat ve mali arşiv ister, rapor açılışı beklemesin
        from src import etiketler
        skor = getattr(r, "skor", None) if r is not None else None
        dt = skor.get("deger_tuzagi") if isinstance(skor, dict) else None
        koy(f"etiket_{kod}", lambda: etiketler.hisse_etiketleri(kod, sira.get(kod), deger_tuzagi=dt))
        # Bilanço analisti ve hisse dosyası: son KAP raporu ve bildirimler (sayfa açılırken 5 MB'lık raporlar inmesin)
        koy(f"dosya_{kod}", lambda: __import__("src.hisse_dosyasi", fromlist=["kap_oku"]).kap_oku(kod))

    with ThreadPoolExecutor(max_workers=es_zamanli) as h:
        list(h.map(hisse, kodlar))

    # Çapraz veri kontrolü (BIST 100 + paketteki hisseler): uygulama yalnızca sonucu okur
    from src import capraz_kontrol
    bist100 = kayitlar.get("ortak_endeks_XU100", ([],))[0] or []
    raporlar = {a[len("rapor_"):]: v[0] for a, v in kayitlar.items() if a.startswith("rapor_")}
    koy("dogrulama", lambda: capraz_kontrol.uret(list(bist100) + list(kodlar), ev, raporlar))
    return kayitlar


def main() -> int:
    hedef = yerel_yol()
    hedef.parent.mkdir(parents=True, exist_ok=True)
    kayitlar = uret()
    if not any(a.startswith("rapor_") for a in kayitlar):
        print("[hata] hiç rapor üretilemedi", file=sys.stderr)
        return 1
    ham = paket_yaz(kayitlar)
    hedef.write_bytes(ham)
    print(f"[hazir] {len(kayitlar)} kayıt, {len(ham) / 1024:.0f} KB -> {hedef}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
