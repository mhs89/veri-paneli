"""Sektör endekslerinde olmayan hisseler için sektör tamamlama (yalnızca bilgi ekranları).

BIST sektör endeksleri (evren.sektor_haritasi) tüm hisseleri kapsamaz: ASELS, KTLEV, MPARK, TRALT gibi
yaklaşık 100 hisse hiçbir sektör endeksinde yok. Sırayla:
  1. config/sektor_eslesme.yaml içindeki elle tutulan eşleme (kod -> sektör grubu). Endeks eşlemesinden
     ÖNCE gelir: BIST, TAVHL (havalimanı) ve SISE (cam) gibi işletme şirketlerini yalnızca "Holding ve
     Yatırım" endeksine (XHOLD) koyar; elle eşleme bunu düzeltir (denetim, 08.12.2026).
  2. sektör endeksi (verilen harita)
  3. şirket adındaki ifadeler (ör. "GAYRİMENKUL YATIRIM" -> GYO, "BANKASI" -> Banka)

Kullanım yerleri: sektör kıyası, "Neden düştü" sektör payı, adil değer emsalleri, sektör sayfası.
Elle eşleme (1) 10.12.2026'dan beri skor hesabında da geçerlidir (evren.sektor_haritasi); ad kuralı (3)
yalnızca bilgi ekranlarında kullanılır ve akil_sagligi'nda finans türü uyuşmazlığını yakalamaya yarar.
"""
from __future__ import annotations

from pathlib import Path

import yaml

KOK = Path(__file__).resolve().parents[1]
ESLEME_DOSYASI = KOK / "config" / "sektor_eslesme.yaml"

# (şirket adında geçen ifadeler, sektör grubu); ilk eşleşen geçerli, sıra önemli
AD_KURALLARI: list[tuple[tuple[str, ...], str]] = [
    (("gayrimenkul yatırım", "gayrimenkul yatirim", "gyo"), "GYO"),
    (("girişim sermayesi", "yatırım ortaklığı", "yatirim ortakligi"), "Yatırım ortaklığı"),
    (("bankası", "bank a.ş", "bank a.s", "katılım bankası"), "Banka"),
    (("finansal kiralama", "faktoring", "tasarruf finansman", "varlık yönetim", "finansman a.ş"),
     "Finansal kiralama/faktoring"),
    (("sigorta", "emeklilik", "reasürans"), "Sigorta"),
    (("menkul değerler", "yatırım menkul"), "Aracı kurum"),
    (("holding",), "Holding"),
    (("savunma", "elektronik"), "Metal eşya, makine"),
    (("maden", "altın işletme", "metal", "çelik", "demir"), "Metal ana"),
    (("çimento", "seramik", "cam ", "inşaat malzeme"), "Taş, toprak (çimento)"),
    (("enerji", "elektrik"), "Elektrik"),
    (("gıda", "süt", "tarım", "balık", "besi", "içecek", "un ", "şeker"), "Gıda, içecek"),
    (("tekstil", "iplik", "pamuk", "elyaf", "konfeksiyon"), "Tekstil"),
    (("kağıt", "kalem", "ambalaj", "orman", "matbaa"), "Kağıt, basım"),
    (("medya", "gazete", "haber", "iletişim", "telekom"), "İletişim"),
    (("teknoloji", "yazılım", "internet", "bilişim", "bilgisayar"), "Bilişim"),
    (("sağlık", "hastane", "tıp"), "Sağlık"),
    (("turizm", "otel", "seyahat"), "Turizm"),
    (("inşaat", "yapı"), "İnşaat"),
    (("lojistik", "taşımacılık", "havayolu", "filo kiralama", "denizcilik"), "Ulaştırma"),
    (("mağaza", "perakende", "ticaret a.ş"), "Ticaret"),
    (("spor",), "Spor"),
]


def _kucuk(metin: str) -> str:
    return str(metin or "").replace("İ", "i").replace("I", "ı").lower()


def elle_esleme() -> dict[str, str]:
    try:
        veri = yaml.safe_load(ESLEME_DOSYASI.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    return {str(k).upper(): str(v) for k, v in (veri.get("eslemeler") or {}).items()}


def addan_sektor(ad: str | None) -> str | None:
    a = _kucuk(ad)
    if not a:
        return None
    for ifadeler, grup in AD_KURALLARI:
        if any(i in a for i in ifadeler):
            return grup
    return None


def tamamla(harita: dict[str, str], adlar: dict[str, str] | None = None,
            kodlar: list[str] | None = None) -> dict[str, str]:
    """Sektör haritasını tamamlar: elle eşleme endeks eşlemesini geçersiz kılar; endeksi olmayanlar
    elle eşlemeyle, o da yoksa şirket adından tamamlanır. Ad kuralı var olan eşlemeyi değiştirmez."""
    sonuc = dict(harita)
    elle = elle_esleme()
    sonuc.update(elle)
    adlar = {str(k).upper(): v for k, v in (adlar or {}).items()}
    for kod in set(kodlar or []) | set(adlar):
        kod = str(kod).upper()
        if kod in sonuc:
            continue
        grup = addan_sektor(adlar.get(kod))
        if grup:
            sonuc[kod] = grup
    return sonuc
