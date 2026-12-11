# borsapy – yerel kopya

Bu klasör, Said Sürücü'nün [borsapy](https://github.com/saidsurucu/borsapy) kütüphanesinin
**0.6.0** sürümünün kopyasıdır. Tek değişiklik aşağıdaki TEFAS yaması. Orijinal proje silinse veya PyPI'dan kaldırılsa da
borsa-takip çalışmaya devam etsin diye repoya alındı.

- Kaynak: PyPI, `borsapy-0.6.0.tar.gz`
- SHA-256: `2ffe5f7bccf46171588a1ec3ac13a8f6ef8be258bc803ad4b75f14c3110f020d`
- Alınma tarihi: 2026-12-08
- Lisans: Apache-2.0 (bkz. `LICENSE`). Kişisel kullanım içindir.
- Çıkarılanlar: `docs/`, `tests/`, `.github/` (kütüphanenin çalışması için gerekmez).

## Yeni sürümü kontrol etmek

```bash
python scripts/borsapy_guncelle.py          # PyPI'daki son sürümü ve kurulabilir olup olmadığını gösterir
python scripts/borsapy_guncelle.py 0.11.0   # o sürümü indirir, bu klasörle farkını raporlar
```

Yükseltme kararı her zaman elle verilir; betik dosyaları değiştirmez.

## Yama: TEFAS (2026-12-08)

TEFAS Nisan 2026'da API'sini değiştirdi (`/api/DB` kapandı), 0.6.0 hiç fon verisi alamıyordu. 0.11.0'a tam geçiş
mümkün değil: bağımlılığı `tradingview-screener` PyPI'dan kaldırılmış. Bu yüzden yalnızca şu iki dosya 0.11.0'dan
(PyPI `borsapy-0.11.0.tar.gz`, SHA-256 `a40b3182d35bb5bd71be66485a96f7c9d283ce7afd3a93c50013d8d6cd25f152`) olduğu gibi alındı:

- `borsapy/_providers/tefas.py` (yeni `/api/funds` uç noktaları)
- `borsapy/_providers/base.py` (geriye uyumlu: `verify` ve `cookies` parametreleri eklendi)

Yeni API'nin sınırları: fiyat geçmişi en fazla 5 yıl; `FundSize` ve `Investors` geçmişi yok (NaN / 0).
Bugünkü büyüklük `Fund(kod).info["fund_size"]` ile alınabiliyor.

## Yama: hacimsiz endeks mumları (2026-12-09)

`borsapy/_providers/tradingview.py` `get_history`: TradingView sektör endeksleri (XKMYA, XHOLD, XULAS, XGIDA...) için
hacim yayınlamaz, mumlar 5 alanlı gelir. 0.6.0 yalnızca 6 alanlı mumları kabul ettiği için bu endekslerde hiç veri
dönmüyor ("No data received"), makro/sektör görünüm puanı neredeyse tüm hisselerde boş kalıyordu. Artık 5 alanlı mum
kabul edilir, hacim NaN yazılır (0 değil: 0 "işlem olmadı" demektir). Test: `tests/test_akil_sagligi.py`.

## Yama: temettüye göre düzeltilmiş fiyat (2026-12-11)

`borsapy/_providers/tradingview.py` `get_history` ve `borsapy/ticker.py` `Ticker.history` için isteğe bağlı
`adjustment` parametresi eklendi (varsayılan `"splits"`, eski davranış değişmedi). `adjustment="dividends"`,
TradingView'dan temettüye göre de geriye doğru düzeltilmiş seriyi ister. Aynı haftadaki iki serinin oranı temettü
katkısını verir; bölünme düzeltmesi iki seride aynı olduğu için orana girmez. Kullanan: `src/toplam_getiri.py`
(toplam getiri, `src/adil_test.py`). TradingView bir hisse için temettü düzeltmesi vermezse İş Yatırım temettüleri
kullanılır.
