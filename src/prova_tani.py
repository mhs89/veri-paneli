"""Yalnız test dalı: prova, seçimde ve kayıtta kullanılmayan İş Yatırım temettü sorgusu atlanarak."""
from src import prova
from src import toplam_getiri as tg

tg.isy_verisi = lambda k: ({}, {})
raise SystemExit(prova.main())
