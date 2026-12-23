"""Dengeleme ve aylık kaydın sırası ve veri şartı (22.12.2026, ilk karar kaydından önce).

Kural (config/ileri_kayit_2027_ek.yaml):
- Sıra: tarama -> dengeleme -> aylık kayıt.
- Dengeleme (Ocak, Temmuz) bir önceki ayın TÜFE'sini bekler: Ocak'ta Aralık, Temmuz'da Haziran.
- Faiz ya da TÜFE borsapy'den inmezse EVDS denenir; o da yoksa yeni hedef yazılmaz, eskisi kalır, iş kırmızı olur.
- Açıklama gecikirse her gün yeniden denenir. Ayın 15'ine kadar gelmezse aylık kayıt eldeki sepetle yazılır;
  dengeleme o ay boyunca beklemeyi sürdürür, gelmezse eski hedef sonraki dengelemeye kadar kalır.

Yalnız standart kütüphane: `python -m src.dengeleme_kosulu` iş akışında paketler kurulmadan önce koşar ve
yapılacak bir şey var mı diye bakar (tarama= / dengeleme= / kayit= satırları GITHUB_OUTPUT'a).
"""
from __future__ import annotations

import json
import os
from datetime import date, timedelta
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
TAKVIM = KOK / "config" / "tufe_takvimi.yaml"
DENGELEME_AYLARI = (1, 7)
KAYIT_GUNU = 4            # aylık kayıt en erken ayın 4'ünde
TAM_KOSU_GUNLERI = (4, 6)  # kayıt tamam olsa da raporlar bu günlerde yenilenir
KAYIT_SON_GUN = 15        # dengeleme bu güne kadar yapılamadıysa kayıt eldeki sepetle yazılır
EK_GUN = 3                # eksik sektör bilgisi ve puansız havuz kayıttan sonra en çok bu kadar gün tamamlanır
SEKTOR_KAPSAMA = 0.9      # kayıttaki hisselerin bu kadarının sektörü yoksa kayıt eksik sayılır
TEST_SEPETI_BAS = "2027-01-01"   # config/ileri_kayit_2027_test_sepeti.yaml baslangic
AY_AD = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")


def yarim_yil(t: date) -> tuple[int, int]:
    return (t.year, 1 if t.month <= 6 else 2)


def dengeleme_gerekli(bugun: date, son: dict | None) -> bool:
    """İlk kayıt yoksa hemen; sonra yalnızca Ocak veya Temmuz'da, son kayıt önceki yarıyıldansa."""
    if son is None:
        return True
    return bugun.month in DENGELEME_AYLARI and yarim_yil(date.fromisoformat(son["tarih"])) != yarim_yil(bugun)


# ----------------------------------------------------------------- TÜFE ayı
def beklenen_ay(bugun: date) -> str:
    """Dengelemenin kullanacağı TÜFE ayı: bir önceki ay ('2026-12')."""
    son = bugun.replace(day=1) - timedelta(days=1)
    return f"{son.year}-{son.month:02d}"


def ay_yaz(ay: str) -> str:
    y, a = ay.split("-")
    return f"{AY_AD[int(a) - 1]} {y}"


def aciklama_gunu(ay: str, yol: Path = TAKVIM) -> date:
    import yaml

    try:
        g = (yaml.safe_load(yol.read_text(encoding="utf-8")) or {}).get("aciklama", {}).get(ay)
    except OSError:
        g = None
    if g:
        return g if isinstance(g, date) else date.fromisoformat(str(g))
    y, a = (int(x) for x in ay.split("-"))
    return date(y + a // 12, a % 12 + 1, 5)


def liste_bu_hafta(tarihler, bugun: date) -> bool:
    """Bu ISO haftasının dondurulmuş takip listesi var mı (canli_takip.dondur haftada bir liste yazar)."""
    return any(t.isocalendar()[:2] == bugun.isocalendar()[:2] and t <= bugun for t in tarihler)


def kontrol(bugun: date, faiz: float | None, tufe_ay: str | None, liste_var: bool) -> tuple[bool, str, bool]:
    """(dengeleme yapılabilir mi, neden, iş kırmızı mı). Açıklama gününü beklemek hata değildir."""
    ay = beklenen_ay(bugun)
    eksik = [ad for ad, yok in (("politika faizi", faiz is None), ("TÜFE", tufe_ay is None)) if yok]
    if eksik:
        return False, f"{' ve '.join(eksik)} alınamadı (yedek kaynak dahil)", True
    if tufe_ay < ay:
        gun = aciklama_gunu(ay)
        gec = bugun > gun
        return False, (f"{ay_yaz(ay)} TÜFE'si bekleniyor (açıklama günü {gun:%d.%m.%Y}"
                       f"{', gecikti' if gec else ''}; eldeki {ay_yaz(tufe_ay)})"), gec
    if not liste_var:
        return False, "bu haftanın takip listesi yok (tarama tamamlanmadı)", True
    return True, "", False


# ----------------------------------------------------------------- aylık kayıt
def kayit_eksikleri(k: dict) -> list[str]:
    """Aylık kaydın sonradan düzeltilemeyecek boşlukları (Türkçe kısa adlar)."""
    ls = k.get("listeler") or {}
    out = [ad for ad in ("Takip listesi", "Sepet") if not next((v for a, v in ls.items() if a.startswith(ad)), None)]
    out += [f"{b.strip()} listesi" for b in ("M2 ", "L2 ", "Q ") if not any(a.startswith(b) for a in ls)]
    if not k.get("evren"):
        out.append("evren")
    kodlar = {x for v in ls.values() for x in v or []} | set(k.get("evren") or [])
    if len(kodlar & set(k.get("sektor") or {})) < SEKTOR_KAPSAMA * len(kodlar) or not kodlar:
        out.append("sektör bilgisi")
    if "esit_havuz" not in k:
        out.append("puansız havuz")
    if str(k.get("tarih", "")) >= TEST_SEPETI_BAS and "test_sepeti" not in k:   # seçim boş olabilir, alan yazılmış olmalı
        out.append("test sepeti")
    return out


def tamamlanabilir(k: dict, bugun: date) -> bool:
    return 0 <= (bugun - date.fromisoformat(str(k["tarih"]))).days <= EK_GUN


def kayit_beklesin(bugun: date, son: dict | None) -> bool:
    """Ocak/Temmuz kaydı yeni dengelemeyi bekler; en geç KAYIT_SON_GUN'de eldeki sepetle yazılır."""
    return dengeleme_gerekli(bugun, son) and bugun.day < KAYIT_SON_GUN


# ----------------------------------------------------------------- iş akışı ön kontrolü
def _json(klasor: Path, desen: str) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(klasor.glob(desen))]


def zincir_durumu(bugun: date, kok: Path = KOK) -> dict[str, bool]:
    if bugun.day < KAYIT_GUNU:
        return {"tarama": False, "dengeleme": False, "kayit": False}
    d = _json(kok / "data" / "birlesik", "dengeleme_*.json")
    deng = dengeleme_gerekli(bugun, d[-1] if d else None)
    listeler = [date.fromisoformat(p.stem[6:]) for p in (kok / "data" / "takip").glob("liste_*.csv")]
    ay = [k for k in _json(kok / "data" / "ileri_kayit", "kayit_*.json") if str(k["tarih"])[:7] == bugun.isoformat()[:7]]
    eksik = not ay or (tamamlanabilir(ay[0], bugun) and bool(kayit_eksikleri(ay[0])))
    return {"tarama": deng and not liste_bu_hafta(listeler, bugun), "dengeleme": deng,
            "kayit": eksik or bugun.day in TAM_KOSU_GUNLERI}


def main() -> int:
    d = zincir_durumu(date.today())
    zorla = os.environ.get("GEREKIRSE") != "evet"   # elle başlatma ve kod yüklemesi: kayıt adımı her zaman koşar
    d["calis"] = zorla or any(d.values())
    satir = "\n".join(f"{k}={'evet' if v else 'hayir'}" for k, v in d.items())
    print(satir)
    yol = os.environ.get("GITHUB_OUTPUT")
    if yol:
        with open(yol, "a", encoding="utf-8") as f:
            f.write(satir + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
