# Borsa Takip (veri-paneli): oturum kuralları

BIST hisse takip uygulaması (Streamlit). Kullanıcı: Mustafa. Yazışma Türkçe.

## Her oturumda
1. Önce `DURUM.md`'yi oku: biten işler, bulgular, bekleyenler, kararlar.
2. Değişiklikten önce `MIMARI.md`'ye bak; yalnızca işin ilgili dosyalarını aç, tüm repoyu okuma.
3. İş bitince `DURUM.md`'yi güncelle; mimari değiştiyse `MIMARI.md`'yi de güncelle.

## Mustafa'nın çalışma kuralları
- Token kullanımını düşük tut, kapsamı dar tut.
- Aynı anda tek oturum çalışır; yeni küçük istekler çalışan oturuma eklenir.
- Ağır hesap ve testler GitHub Actions'ta koşar; her test ~10 satırlık özet yazar, yalnızca özet okunur, uzun kayıt ve tablolar okunmaz.
- Birleştirmeden önce bütün testler (`pytest -q`) ve sayfa duman testi (`tests/test_arayuz_duman.py`) geçmeli.
- main'e birleştirme ve canlıya alma için Mustafa'nın onayı gerekir. Not dosyaları (DURUM.md, MIMARI.md, CLAUDE.md) ve yalnız test dalları sormadan yüklenebilir.
- Ölçütler sonuçlara bakmadan önce `config/on_kayit.yaml`'a yazılır, sonradan değiştirilmez.
- Geçmeyen kural ek göstergeyle kurtarılmaz.
- Sonuç üç sınıf (Mustafa, 12.12.2026): rastgele yüzdelik >= %95 (ve diğer ölçütler) canlıya aday; %90-95 "izlemede": kural dondurulur, 10.12.2026 sonrası gerçek sonucu 12 ay izlenir, tutarsa aday olur; %90 altı elenir. Aynı testte birden çok aday yarışıyorsa eşik yükselir (ör. %99).
- Az ve büyük test: yılda birkaç önceden planlanmış test, mümkün olan en uzun veriyle; küçük gösterge denemeleri yapılmaz.
- Hatalı veriyle çalışılmaz (Mustafa, 12.12.2026): veriyle ilgili bir test ya da veri adımı (indirme, eksik/eski veri, veri hesabını sınayan test) kırmızıyken model testi başlatılmaz; başlamışsa sonucu kullanılmaz. Her test özeti veri kaynağını ve kapsamasını yazar.
- Son 10 yıl ana sonuçtur; uzun geçmiş arka plan bilgisidir.
- Canlı skor, takip listesi ve sepet ancak ön kayıtlı test ve onayla değişir.
- Her sonuç notunun sonunda: "Yatırım tavsiyesi değildir."

## Token tasarrufu
- `data/` altındaki CSV'leri ve rapor dosyalarını açma; gerekirse yalnız ilk 5 satırına bak.
- Dosyayı bütün okuma: önce fonksiyonu ya da bölümü ara (grep), yalnız o kısmı oku.
- Test koşularında yalnız geçti/kaldı özetine bak, tam log okuma.
- Arayüzle ilgili küçük istekleri biriktir, tek seferde yap ve tek test turunda birleştir.
- Biten işleri `DURUM_ARSIV.md`'ye taşı; `DURUM.md` kısa kalsın.

## Teknik notlar
- Bellekteki hazır rapor paketi 30 dk tutulur: `Rapor`'a alan eklerken eski nesnelerle de çalışan kod yaz (`sirket_raporu.rapor_guncelle`).
- PR açıklaması Türkçe: önce "Before:", sonra "After:", sonra kısa "How".
