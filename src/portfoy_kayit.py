"""Portföy pozisyonlarının kaydı: portfoy/pozisyonlar.yaml.

Uygulama (Streamlit) dosyayı GitHub API ile okur ve yazar; böylece kayıt kalıcıdır ve
GitHub Actions'taki günlük kontrol de aynı dosyayı kullanır. Token yoksa yalnızca yerel dosya okunur.

Biçim:
    pozisyonlar:
      - {kod: THYAO, adet: 100, maliyet: 295.5, tarih: "2026-11-20", not: ""}
Aynı hisseye ikinci alım ayrı satırdır; ortalama maliyet hesap katmanında bulunur.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import yaml

KOK = Path(__file__).resolve().parent.parent
YOL = "portfoy/pozisyonlar.yaml"
BASLIK = (
    "# Portföy: aldığınız hisseler. Uygulamadaki Portföy sekmesinden düzenlenir.\n"
    "# Aynı hisseye ikinci alım ayrı satırdır. maliyet: hisse başı alış fiyatı (TL).\n"
)


def dogrula(p: dict) -> dict:
    """Bir pozisyonu temizler; hatalıysa ValueError verir."""
    kod = str(p.get("kod", "")).strip().upper()
    if not kod.isalnum() or not 3 <= len(kod) <= 6:
        raise ValueError(f"Geçersiz hisse kodu: {p.get('kod')!r}")
    adet = float(p.get("adet") or 0)
    maliyet = float(p.get("maliyet") or 0)
    if adet <= 0 or maliyet <= 0:
        raise ValueError("Adet ve maliyet sıfırdan büyük olmalı.")
    tarih = p.get("tarih") or date.today().isoformat()
    tarih = tarih.isoformat() if isinstance(tarih, date) else str(tarih)
    date.fromisoformat(tarih)
    return {"kod": kod, "adet": int(adet) if adet.is_integer() else adet, "maliyet": round(maliyet, 4),
            "tarih": tarih, "not": str(p.get("not") or "")}


def yaml_metni(pozisyonlar: list[dict]) -> str:
    govde = yaml.safe_dump({"pozisyonlar": [dogrula(p) for p in pozisyonlar]}, allow_unicode=True,
                           sort_keys=False, default_flow_style=None)
    return BASLIK + govde


def ayristir(metin: str) -> list[dict]:
    veri = yaml.safe_load(metin) or {}
    return [dogrula(p) for p in (veri.get("pozisyonlar") or [])]


def yerel_oku() -> list[dict]:
    yol = KOK / YOL
    return ayristir(yol.read_text(encoding="utf-8")) if yol.exists() else []


def kisisel_repo(ayar: dict) -> tuple[str, str]:
    """Kişisel dosyaların (portföy, favoriler, sektör notları, portföy raporu, hazır veri paketi) durduğu
    (repo, dal). config/arayuz.yaml > github.kisisel_repo boşsa ana repo kullanılır (eski davranış).

    Ana repo herkese açıksa kişisel veriler ayrı, gizli bir repoda tutulur; böylece açık repoya hiç girmez.
    """
    return (str(ayar.get("kisisel_repo") or ayar["repo"]),
            str(ayar.get("kisisel_dal") or ("main" if ayar.get("kisisel_repo") else ayar.get("dal", "main"))))


def kullanici_klasoru(eposta: str, tuz: str | None = None) -> str:
    """Misafir kullanıcının klasörü. Tuz (Secrets'ta KULLANICI_TUZU) varsa HMAC kullanılır: e-postayı bilen
    biri de klasörün kime ait olduğunu hesaplayamaz. Tuz yoksa eski (tuzsuz SHA-256) ad korunur."""
    veri = eposta.strip().lower().encode("utf-8") if tuz else eposta.encode("utf-8")
    ozet = (hmac.new(str(tuz).encode("utf-8"), veri, hashlib.sha256) if tuz else hashlib.sha256(veri)).hexdigest()
    return f"portfoy/kullanicilar/{ozet[:16]}"


class GitHubDeposu:
    """portfoy/pozisyonlar.yaml dosyasını GitHub contents API ile okur/yazar."""

    def __init__(self, token: str, repo: str, dal: str = "main", yol: str = YOL):
        self.token, self.repo, self.dal, self.yol = token, repo, dal, yol

    def _istek(self, yontem: str, veri: dict | None = None) -> dict | None:
        url = f"https://api.github.com/repos/{self.repo}/contents/{self.yol}"
        if yontem == "GET":
            url += f"?ref={self.dal}"
        istek = urllib.request.Request(
            url, method=yontem, data=json.dumps(veri).encode() if veri else None,
            headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json"},
        )
        try:
            with urllib.request.urlopen(istek, timeout=20) as y:
                return json.loads(y.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 404 and yontem == "GET":
                return None
            raise RuntimeError(f"GitHub {e.code}: {e.read()[:200].decode(errors='ignore')}") from e

    def ham_oku(self) -> tuple[str | None, str | None]:
        """(dosya metni, sha). Dosya yoksa (None, None)."""
        y = self._istek("GET")
        if not y:
            return None, None
        return base64.b64decode(y["content"]).decode("utf-8"), y.get("sha")

    def ham_yaz(self, metin: str, sha: str | None, mesaj: str) -> str:
        veri = {"message": mesaj, "branch": self.dal, "content": base64.b64encode(metin.encode("utf-8")).decode()}
        if sha:
            veri["sha"] = sha
        return self._istek("PUT", veri)["content"]["sha"]

    def oku(self) -> tuple[list[dict], str | None]:
        """(pozisyonlar, sha). Dosya yoksa ([], None)."""
        metin, sha = self.ham_oku()
        return (ayristir(metin), sha) if metin is not None else ([], None)

    def yaz(self, pozisyonlar: list[dict], sha: str | None, mesaj: str) -> str:
        return self.ham_yaz(yaml_metni(pozisyonlar), sha, mesaj)



# ---------------------------------------------------------------- favoriler

FAVORI_YOL = "portfoy/favoriler.yaml"


def favori_dogrula(kod: str) -> str:
    kod = str(kod).strip().upper()
    if not kod.isalnum() or not 3 <= len(kod) <= 6:
        raise ValueError(f"Geçersiz hisse kodu: {kod!r}")
    return kod


def favori_ayristir(metin: str | None) -> list[str]:
    veri = yaml.safe_load(metin or "") or {}
    return list(dict.fromkeys(favori_dogrula(k) for k in (veri.get("favoriler") or [])))


def favori_metni(kodlar: list[str]) -> str:
    return ("# Favori hisseler (uygulamadaki Özet sayfasından düzenlenir)\n"
            + yaml.safe_dump({"favoriler": list(dict.fromkeys(favori_dogrula(k) for k in kodlar))},
                             allow_unicode=True, default_flow_style=None))


def favori_yerel_oku() -> list[str]:
    yol = KOK / FAVORI_YOL
    return favori_ayristir(yol.read_text(encoding="utf-8")) if yol.exists() else []


# ---------------------------------------------------------------- telefon bildirimleri (src/bildirim.py)

BILDIRIM_YOL = "portfoy/bildirim.yaml"
BILDIRIM_ESIK = 5.0          # gün içi değişim, % (bizim önerimiz; uygulamadan değiştirilir)
BILDIRIM_ESIK_ARALIK = (2.0, 10.0)
BILDIRIM_EN_COK = 40


def bildirim_dogrula(a: dict) -> dict:
    esik = float(a.get("esik") or BILDIRIM_ESIK)
    alt, ust = BILDIRIM_ESIK_ARALIK
    if not alt <= esik <= ust:
        raise ValueError(f"Eşik %{alt:g} ile %{ust:g} arasında olmalı")
    kodlar = list(dict.fromkeys(favori_dogrula(k) for k in (a.get("hisseler") or [])))
    if len(kodlar) > BILDIRIM_EN_COK:
        raise ValueError(f"En çok {BILDIRIM_EN_COK} hisse izlenebilir")
    return {"acik": bool(a.get("acik", True)), "esik": esik, "hisseler": kodlar, "kod": str(a.get("kod") or "") or None}


def bildirim_ayristir(metin: str | None) -> dict:
    return bildirim_dogrula(yaml.safe_load(metin or "") or {})


def bildirim_metni(a: dict) -> str:
    return ("# Telefon bildirimleri (uygulamadaki Bildirimler sayfasından düzenlenir)\n"
            + yaml.safe_dump(bildirim_dogrula(a), allow_unicode=True, default_flow_style=None))


def bildirim_kodu() -> str:
    """Telegram eşleşme kodu: tahmin edilemez, karışan harf yok (0/O, 1/I)."""
    import secrets

    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))


# ---------------------------------------------------------------- sektör notları

SEKTOR_NOT_YOL = "portfoy/sektor_notlari.yaml"
NOT_MAX = 2000


def sektor_notu_dogrula(n: dict) -> dict:
    sektor = str(n.get("sektor") or "").strip()
    metin = str(n.get("metin") or "").strip()
    if not sektor:
        raise ValueError("Sektör seçilmeli.")
    if not metin:
        raise ValueError("Not boş olamaz.")
    if len(metin) > NOT_MAX:
        raise ValueError(f"Not en fazla {NOT_MAX} karakter olabilir.")
    t = n.get("tarih") or date.today()
    if isinstance(t, str):
        t = date.fromisoformat(t[:10])
    return {"sektor": sektor, "tarih": t.isoformat(), "metin": metin,
            "baglanti": str(n.get("baglanti") or "").strip()}


def sektor_notlari_ayristir(metin: str | None) -> list[dict]:
    veri = yaml.safe_load(metin or "") or {}
    notlar = [sektor_notu_dogrula(n) for n in (veri.get("notlar") or [])]
    return sorted(notlar, key=lambda n: n["tarih"], reverse=True)


def sektor_notlari_metni(notlar: list[dict]) -> str:
    return ("# Sektör notları (uygulamadaki Sektörler sayfasından düzenlenir)\n"
            + yaml.safe_dump({"notlar": [sektor_notu_dogrula(n) for n in notlar]}, allow_unicode=True,
                             sort_keys=False))


def sektor_notlari_yerel_oku() -> list[dict]:
    yol = KOK / SEKTOR_NOT_YOL
    return sektor_notlari_ayristir(yol.read_text(encoding="utf-8")) if yol.exists() else []
