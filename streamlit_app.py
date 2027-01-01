"""Borsa Takip – telefondan kullanılabilen web arayüzü.

Yerelde:  streamlit run streamlit_app.py
Bulutta:  Streamlit Community Cloud bu dosyayı ana dosya olarak çalıştırır (bkz. README, "Telefondan kullanım").
"""
from __future__ import annotations

import os
import json
import threading
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import streamlit as st


def src_modullerini_tazele(onek: str = "src.", kayit: dict | None = None) -> list[str]:
    """Streamlit Cloud kod güncellenince streamlit_app.py'yi yeniden çalıştırır ama daha önce yüklenmiş src/
    modüllerini bellekte eski hâlleriyle tutabiliyor (10.12.2026: Özet 'AttributeError: kapiya_gore_dagilim' ile
    çöktü; aynı gün 'neden düştü' bölümünde de oldu). Her çalıştırmanın başında, dosyası değişen modül yeniden
    yüklenir. Kayıt süreç boyunca sys üzerinde tutulur (bu dosya her çalıştırmada baştan yürütülür).
    Kayıtsız modül: ilk kontrolde ya da dosyası önceki kontrolden sonra değiştiyse yeniden yüklenir.
    Döndürür: yeniden yüklenen modül adları."""
    import importlib

    kayit = kayit if kayit is not None else sys.__dict__.setdefault("_veri_paneli_src_mtime", {})
    onceki = kayit.get("__kontrol__")          # önceki kontrolün zamanı (None: bu süreçte ilk kontrol)
    simdi_zaman = time.time()
    yenilenen = []
    for ad in sorted(k for k in list(sys.modules) if k.startswith(onek)):
        mod = sys.modules.get(ad)
        dosya = getattr(mod, "__file__", None)
        if not dosya or not os.path.exists(dosya):
            continue
        mt = os.path.getmtime(dosya)
        eski = kayit.get(ad)
        if eski is None:
            bayat = onceki is None or mt >= onceki
        else:
            bayat = mt != eski
        if bayat:
            try:
                importlib.reload(mod)
                yenilenen.append(ad)
            except Exception as e:
                print(f"[uyari] {ad} yeniden yüklenemedi: {type(e).__name__}: {e}", file=sys.stderr)
        kayit[ad] = mt
    # İkinci tur: 'from src.x import y' ile alınan adlar, x yeniden yüklendikten sonra yeni hâline bağlansın
    for ad in yenilenen:
        try:
            importlib.reload(sys.modules[ad])
        except Exception as e:
            print(f"[uyari] {ad} ikinci yeniden yükleme: {type(e).__name__}: {e}", file=sys.stderr)
    kayit["__kontrol__"] = simdi_zaman
    if yenilenen:
        print(f"[bilgi] güncellenen modüller yeniden yüklendi: {', '.join(yenilenen)}", file=sys.stderr)
    return yenilenen


# Testlerde yapılmaz: monkeypatch ile kurulan sahte veriler silinmesin
if "pytest" not in sys.modules:
    src_modullerini_tazele()

from src import sirket_raporu as sr  # noqa: E402  (tazelemeden sonra)
from src.kurum_tahmin import ONERI_RENK, oneri_grubu, tahmin_ozeti  # noqa: E402

KOK = Path(__file__).resolve().parent
# Testler sahte rapor klasörü verebilsin (açık repoda raporlar/ yok; gizli depodan iner)
RAPORLAR = Path(os.environ.get("RAPOR_KLASORU") or KOK / "raporlar")

_KOD_PARCASI = re.compile(r"(`+[^`]*`+)")


def dolar_kacir(metin, html: bool = False):
    """Metindeki $ işaretlerini düz yazı yapar. Streamlit iki $ arasını LaTeX matematik olarak çiziyor
    (15.12.2026: "Diğer göstergeler: Ons altın ($), Gram gümüş, Ons gümüş ($)" başlığı eğik ve bitişik çıktı).
    html: HTML içeren markdown'da ters bölü görünür kalabileceği için &#36; kullanılır. Kod parçaları (`...`)
    olduğu gibi kalır. Metin olmayan değer dokunulmadan döner."""
    if not isinstance(metin, str) or "$" not in metin:
        return metin
    yerine = "&#36;" if html else r"\$"
    parcalar = _KOD_PARCASI.split(metin)
    for i in range(0, len(parcalar), 2):
        parcalar[i] = re.sub(r"(?<!\\)\$", lambda _: yerine, parcalar[i])
    return "".join(parcalar)


def _dolar_kacan(islev, html_parametresi: bool = False):
    def sarili(*a, **k):
        html = html_parametresi and bool(k.get("unsafe_allow_html"))
        if a:
            a = (dolar_kacir(a[0], html=html), *a[1:])
        for anahtar in ("body", "label"):
            if anahtar in k:
                k[anahtar] = dolar_kacir(k[anahtar], html=html)
        return islev(*a, **k)

    sarili._dolar_kacan = True
    sarili.__doc__ = islev.__doc__
    return sarili


# Uygulamada matematik yazısı yok: yazı basan Streamlit işlevlerinde $ her zaman düz işaret olsun. Bir kez sarılır
# (bu dosya her çalıştırmada baştan yürütülür).
for _ad in ("markdown", "caption", "expander", "info", "warning", "success", "error", "subheader", "toast"):
    _islev = getattr(st, _ad, None)
    if _islev is not None and not getattr(_islev, "_dolar_kacan", False):
        setattr(st, _ad, _dolar_kacan(_islev, html_parametresi=_ad in ("markdown", "caption")))

st.set_page_config(page_title="Borsa Takip", page_icon="📈", layout="centered", initial_sidebar_state="collapsed")

st.markdown(
    """
    <style>
    .block-container {padding-top: 3.9rem; padding-bottom: 3rem; max-width: 760px;}
    .kart {border-radius: 14px; padding: 14px 16px; margin: 8px 0; border: 1px solid rgba(128,128,128,.25);}
    .kart h3 {margin: 0 0 4px 0; font-size: 1.05rem;}
    .kart p {margin: 0; font-size: .95rem; line-height: 1.45;}
    /* Az renk (22.12.2026): kart zemini nötr, durum rengi yalnız soldaki çizgide */
    .kart.uygun, .kart.sinirda, .kart.uygun_degil, .kart.elendi, .kart.veri_yok {background: rgba(128,128,128,.07);
        border-left-width: 4px;}
    .kart.uygun {border-left-color: #16a34a;} .kart.sinirda {border-left-color: #ca8a04;}
    .kart.uygun_degil, .kart.elendi {border-left-color: #dc2626;} .kart.veri_yok {border-left-color: #94a3b8;}
    .nokta {display: inline-block; width: 9px; height: 9px; border-radius: 50%; background: #94a3b8; margin-right: 8px;}
    .nokta.iyi {background: #16a34a;} .nokta.orta {background: #ca8a04;} .nokta.zayif {background: #dc2626;}
    .madde {padding: 8px 0; border-bottom: 1px solid rgba(128,128,128,.15); font-size: .95rem; line-height: 1.45;}
    .kucuk {font-size: .8rem; opacity: .7;}
    div[data-testid="stMetricValue"] {font-size: 1.3rem;}
    /* Açılış ekranı: tek karar kartı */
    .karar {background: rgba(128,128,128,.07);}
    .karar .ust {display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: .8rem;
        opacity: .75;}
    .karar .karar-baslik {font-size: 1.3rem; font-weight: 700; line-height: 1.25; margin: 8px 0 2px 0;}
    .karar .aciklama {font-size: .8rem; opacity: .85; margin-top: 6px; line-height: 1.45;}
    .dagilim {margin: 2px 0 6px 0;}
    .karar .reel {border-radius: 10px; padding: 10px 12px; margin-top: 12px; background: rgba(79,143,232,.10);}
    .karar .reel-ust {display: flex; justify-content: space-between; align-items: baseline; font-weight: 600;}
    .karar .reel-ust b {font-size: 1.25rem; font-variant-numeric: tabular-nums;}
    .karar .reel-hesap {font-size: .82rem; opacity: .85; line-height: 1.45; margin-top: 2px;}
    table.tb.isaret td {vertical-align: top;} table.tb.isaret td small {opacity: .75;}
    table.tb.isaret td:nth-child(2) {white-space: normal;}
    .cubuk {display: flex; gap: 2px; height: 12px; border-radius: 6px; overflow: hidden; margin: 14px 0 8px 0;}
    .paylar {display: flex; justify-content: space-between; gap: 8px; font-size: .95rem;}
    .paylar span {display: inline-flex; align-items: center; gap: 6px; white-space: nowrap;}
    .paylar i {width: 10px; height: 10px; border-radius: 3px; display: inline-block;}
    .paylar b {font-variant-numeric: tabular-nums;}
    .karar .uyari {border-radius: 10px; padding: 8px 10px; margin-top: 10px; background: rgba(234,179,8,.14);
        font-size: .95rem; line-height: 1.45;}
    .poz-satir {display: flex; justify-content: space-between; align-items: center; padding: 10px 2px;
        border-bottom: 1px solid rgba(128,128,128,.15); font-size: 1.05rem;}
    .poz-satir .sag {text-align: right;} .poz-satir .kucuk {font-size: .8rem; opacity: .7;}
    .ozet-kart {background: rgba(128,128,128,.07);}
    .ozet-kart .satir {padding: 2px 0 10px 0; margin-bottom: 8px; border-bottom: 1px solid rgba(128,128,128,.15);}
    .ozet-kart .aciklama {font-size: .8rem; opacity: .8; margin-top: 3px; line-height: 1.45;}
    .ozet-kart .dagilim {display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 6px;}
    .ozet-kart .dagilim span {text-align: center; border-radius: 12px; padding: 8px 4px; font-size: .8rem;
        background: rgba(128,128,128,.12); line-height: 1.3;}
    .ozet-kart .dagilim b {display: block; font-size: 1.3rem;}
    .etiket {display:inline-block; padding:2px 9px; margin:2px 4px 2px 0; border-radius:999px; font-size: .8rem;
  background:rgba(127,127,127,.15); border:1px solid rgba(127,127,127,.3);}
    /* Markdown tabloları telefonda taşmasın: yatay kaydırma */
    div[data-testid="stMarkdownContainer"] table {display: block; overflow-x: auto; white-space: nowrap; font-size: .8rem;}
    /* Sayfa menüsü: yedi başlık, tek satır; açık sayfa mavi ve altı çizili */
    /* Telefonda da yan yana kalan düğme çifti */
    .st-key-hisse_dugmeler [data-testid="stHorizontalBlock"], .st-key-kap_suz [data-testid="stHorizontalBlock"] {flex-wrap: nowrap !important; gap: .5rem;}
    .st-key-hisse_dugmeler [data-testid="stColumn"], .st-key-kap_suz [data-testid="stColumn"] {min-width: 0 !important; width: auto !important; flex: 1 1 0 !important;}
    .st-key-hisse_dugmeler button p {font-size: .95rem; white-space: nowrap;}
    .st-key-sayfa [role="radiogroup"] {display: grid !important; grid-template-columns: repeat(7, auto); gap: 0;
        width: 100%; justify-content: space-between; border-bottom: 1px solid var(--cizgi);}
    .st-key-sayfa [role="radiogroup"] button {min-width: 0; margin: 0 0 -1px 0 !important; border: none !important;
        border-bottom: 3px solid transparent !important; border-radius: 0 !important; background: transparent !important;
        padding: 6px 2px; justify-content: center;}
    .st-key-sayfa button p {font-size: .95rem; white-space: nowrap; color: var(--gri);}
    .st-key-sayfa [role="radiogroup"] button[data-selected="true"] {border-bottom-color: var(--mavi) !important;
        background: transparent !important;}
    .st-key-sayfa [role="radiogroup"] button[data-selected="true"] p {color: var(--mavi) !important; font-weight: 700;}
    /* Rapor metinlerindeki başlıklar sayfa başlığını ezmesin */
    div[data-testid="stMarkdownContainer"] h1 {font-size: 1.3rem; padding: .6rem 0 .3rem 0;}
    div[data-testid="stMarkdownContainer"] h2 {font-size: 1.3rem; padding: .5rem 0 .25rem 0;}
    div[data-testid="stMarkdownContainer"] h3 {font-size: 1.05rem;}
    /* ---- Ortak tasarım dili: okunur yazı, dokunmaya uygun düğmeler, yuvarlak kartlar ---- */
    html {font-size: 17px;}
    [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {font-size: .8rem; line-height: 1.5;}
    div[data-testid="stMarkdownContainer"] p, div[data-testid="stMarkdownContainer"] li {line-height: 1.55;}
    div[data-testid="stMarkdownContainer"] h5 {font-size: 1.05rem; margin-top: .9rem; padding-bottom: .2rem;}
    button[data-testid^="stBaseButton"] {min-height: 2.75rem; border-radius: 12px;}
    [data-testid="stExpander"] details {border-radius: 14px;}
    [data-testid="stExpander"] summary {padding-top: .75rem; padding-bottom: .75rem;}
    [data-testid="stExpander"] summary p {font-weight: 400; font-size: 1.05rem;}
    [data-testid="stAlertContainer"] {border-radius: 12px; padding: .7rem .9rem;}
    [data-testid="stAlertContainer"] p {font-size: .95rem;}
    [data-testid="stTextInputRootElement"], [data-baseweb="select"] > div {border-radius: 12px;}
    .kart {border-radius: 16px; padding: 14px 16px; margin: 10px 0;}
    .kart h3 {padding: 0 !important; line-height: 1.35;}
    .kart p:empty {display: none;}
    /* Hisse üst kartı: kod, ad, büyük fiyat */
    /* Yapışkanlık kabın dış sarmalayıcısına verilir (yoksa yalnız kendi kutusu içinde kalır) */
    div:has(> [class*="st-key-hisse_serit"]) {position: sticky; top: 3.75rem; z-index: 99;}
    [class*="st-key-hisse_serit"] {padding: 4px 0 6px 0;}
    .hisse-baslik {display: flex; justify-content: space-between; align-items: baseline; gap: 10px;
        border-bottom: 1px solid var(--cizgi); padding-bottom: 6px; font-variant-numeric: tabular-nums;}
    .hisse-baslik .kod {font-size: 1.45rem; font-weight: 800; line-height: 1.2;}
    .hisse-baslik .sag {white-space: nowrap;}
    .hisse-baslik .fiyat {font-size: 1.45rem; font-weight: 700; margin-right: 6px;}
    .hisse-baslik .birim {font-size: .8rem; font-weight: 400; color: var(--gri);}
    .hisse-alt {color: var(--gri); font-size: .85rem; margin: -4px 0 4px 0;}
    @media (max-width: 640px) {
        .block-container {padding-top: 3.9rem; padding-left: .8rem; padding-right: .8rem;}
        h3 {font-size: 1.3rem !important;}
        .st-key-sayfa [role="radiogroup"] button {padding: 6px 0 !important;}   /* yedi başlık 320 px'e de sığar */
        .st-key-sayfa [role="radiogroup"] button p {font-size: clamp(.7rem, 3.85vw, .86rem); overflow: visible;}
        .kart h3 {font-size: 1.05rem !important;}
        .kart p, .madde {font-size: .95rem;}
        /* Dönem ve kalem seçimleri tek satıra sığsın */
        [data-testid="stButtonGroup"] button {padding: .2rem .5rem !important; min-height: 2.3rem;}
        [data-testid="stButtonGroup"] button p {font-size: .82rem;}
    }
    /* ---- Satır düğmesi: başlık solda, kısa bilgi sağda, ok en sağda (22.12.2026 sade düzen) ---- */
    [class*="st-key-satir_"] button {width: 100%; min-height: 3.1rem; padding: .35rem .15rem; border: none !important;
        border-top: 1px solid rgba(128,128,128,.22) !important; border-radius: 0; background: transparent !important;
        box-shadow: none !important; justify-content: flex-start;}
    [class*="st-key-satir_"] button > div, [class*="st-key-satir_"] button > div > span,
    [class*="st-key-satir_"] button [data-testid="stMarkdownContainer"] {width: 100%; min-width: 0;}
    [class*="st-key-satir_"] button p {display: flex; align-items: center; width: 100%; gap: 10px; text-align: left;
        font-size: 1.05rem; line-height: 1.35;}
    [class*="st-key-satir_"] button p > span {margin-left: auto; font-size: .95rem; text-align: right;
        overflow: hidden; text-overflow: ellipsis;}
    [class*="st-key-satir_"] button p::after {content: "›"; opacity: .5; font-size: 1.3rem; line-height: 1;}
    [class*="st-key-satir_"] button p:not(:has(> span))::after {margin-left: auto;}
    [class*="st-key-satir_uyari"] button {border-left: 4px solid var(--turuncu) !important; padding-left: .6rem;}
    [class*="st-key-satir_uyari"] button p {color: var(--turuncu); font-weight: 600;}
    /* Açılır bölümler satır düğmeleriyle aynı görünsün */
    [data-testid="stExpander"] details {border: none; border-top: 1px solid rgba(128,128,128,.22); border-radius: 0;
        background: transparent;}
    [data-testid="stExpander"] summary {padding-left: .15rem; padding-right: .15rem; background: transparent !important;}
    [data-testid="stExpanderDetails"] {padding-left: .15rem; padding-right: .15rem;}
    button[data-testid="stBaseButton-primary"] {background: #2563eb; border-color: #2563eb; color: #fff;}
    [data-testid="stButtonGroup"] button[data-selected="true"] {border-color: #3b82f6 !important; color: inherit !important;
        background: rgba(59,130,246,.14) !important;}
    [data-testid="stButtonGroup"] button[data-selected="true"] p {color: inherit !important; font-weight: 600;}
    /* ---- Açık ve okunur düzen (22.12.2026, Mustafa "yazı renkleri farklılaştırılmalı"): renklerin görevi ----
       başlık mavi, ana rakam koyu ve kalın, açıklama gri, artış yeşil, düşüş kırmızı, uyarı turuncu */
    .bolum {color: var(--mavi); font-size: 1.12rem; font-weight: 700; line-height: 1.3; margin: 1.5rem 0 .15rem 0;}
    .bolum small {color: var(--gri); font-size: .8rem; font-weight: 400; margin-left: 8px;}
    .altbaslik {font-size: .95rem; font-weight: 700; margin: .7rem 0 0 0;}
    .artis {color: var(--yesil); font-weight: 600; white-space: nowrap;} .dusus {color: var(--kirmizi); font-weight: 600;
        white-space: nowrap;}
    .sonuk {color: var(--gri);} .uyarirenk {color: var(--turuncu); font-weight: 600;}
    [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p, .kucuk {color: var(--gri) !important;
        opacity: 1 !important;}
    div[data-testid="stMarkdownContainer"] table.tb {display: table; width: 100%; border-collapse: collapse;
        font-size: .95rem; white-space: normal; margin: 0; border: none;}
    table.tb th, table.tb td {border: none !important; border-bottom: 1px solid var(--cizgi) !important; text-align: right !important;
        padding: 8px 0 8px 8px !important; font-variant-numeric: tabular-nums; vertical-align: baseline;}
    table.tb th {color: var(--gri) !important; font-size: .8rem; font-weight: 400 !important; padding: 4px 0 4px 8px !important;}
    table.tb th:first-child, table.tb td:first-child {text-align: left !important; padding-left: 0 !important;}
    table.tb td b {font-weight: 700;}
    table.tb.yazi td:last-child {text-align: left !important; padding-left: 14px !important;}
    table.tb tr.simdi td, table.tb td .simdi {font-weight: 700;}
    /* Dokununca hisse açılan tablo satırı: düğmenin yazısı dört sütunlu ızgara */
    .hisse-tablo-baslik, [class*="st-key-hissetablo_"] button p {display: grid !important; width: 100%; align-items: baseline;
        grid-template-columns: 1.25fr 1.2fr 1fr .65fr 14px; column-gap: 6px; text-align: right;
        font-variant-numeric: tabular-nums;}
    .hisse-tablo-baslik {color: var(--gri); font-size: .8rem; padding: 4px 0; border-bottom: 1px solid var(--cizgi);
        margin-bottom: 0;}
    .hisse-tablo-baslik span:first-child, [class*="st-key-hissetablo_"] button p > :first-child {text-align: left;}
    [class*="st-key-hissetablo_"] {gap: 0 !important;}
    [class*="st-key-hissetablo_"] button {min-height: 2.75rem; padding: .2rem 0; border: none !important; border-radius: 0;
        border-bottom: 1px solid var(--cizgi) !important; background: transparent !important; box-shadow: none !important;}
    [class*="st-key-hissetablo_"] button > div, [class*="st-key-hissetablo_"] button > div > span,
    [class*="st-key-hissetablo_"] button [data-testid="stMarkdownContainer"] {width: 100%; min-width: 0;}
    [class*="st-key-hissetablo_"] button p {font-size: .95rem; line-height: 1.35;}
    [class*="st-key-hissetablo_"] button p > * {white-space: nowrap;}
    [class*="st-key-hissetablo_"] button p > :nth-child(2) {font-weight: 500;}
    [class*="st-key-hissetablo_"] button p::after {content: "›"; color: var(--gri);}
    /* Haber ve KAP satırı: başlık altında gri kaynak ve tarih */
    .haber {padding: 8px 0; border-bottom: 1px solid var(--cizgi); font-size: .95rem; line-height: 1.4; overflow-wrap: anywhere;}
    .haber a {color: inherit !important; text-decoration: none;} .haber a:hover {text-decoration: underline;}
    .haber small {display: block; color: var(--gri); font-size: .8rem; margin-top: 1px;}
    /* Hisse üstü: puan ve sonuç; adil değer çubuğu; gerekçeler */
    .sonuc {display: flex; align-items: center; gap: 14px; margin: 2px 0 4px 0;}
    .sonuc .puan {font-size: 1.9rem; font-weight: 800; line-height: 1.1; white-space: nowrap; font-variant-numeric: tabular-nums;}
    .sonuc .puan small {font-size: .85rem; font-weight: 400; color: var(--gri);}
    .sonuc .cumle {font-size: 1rem; line-height: 1.4;}
    .adil {margin: 4px 0 2px 0;}
    .adil .serit {position: relative; height: 10px; border-radius: 5px; background: var(--cizgi); margin: 26px 0 6px 0;}
    .adil .bant {position: absolute; top: 0; height: 10px; border-radius: 5px; background: var(--mavi);}
    .adil .im {position: absolute; top: -5px; width: 4px; height: 20px; margin-left: -2px; border-radius: 2px;
        background: var(--yazi); box-shadow: 0 0 0 2px var(--zemin);}
    .adil .imyazi {position: absolute; top: -25px; font-size: .8rem; font-weight: 700; white-space: nowrap;}
    .adil .uclar {position: relative; height: 1.35rem; font-size: .9rem; font-variant-numeric: tabular-nums;}
    .adil .uclar span {position: absolute; white-space: nowrap; font-weight: 700;}
    .neden {padding: 7px 0 7px 22px; position: relative; border-bottom: 1px solid var(--cizgi); font-size: .95rem;
        line-height: 1.4;}
    .neden i {position: absolute; left: 2px; font-style: normal; font-weight: 800;}
    .borcdurum {font-size: 1.05rem; line-height: 1.5; margin: 2px 0 10px;} .borcdurum b {white-space: normal;}
    .borckaynak {margin: 12px 0 10px;}
    .neden.iyi i {color: var(--yesil);} .neden.zayif i {color: var(--kirmizi);}
    .neden small {color: var(--gri); font-size: .8rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


def renk_stili() -> None:
    """Renk görevleri için değişkenler; açık ve koyu temada ayrı tonlar (yazı zemin karşıtlığı en az 4,5)."""
    acik = ("--mavi: #1d4ed8; --yesil: #15803d; --kirmizi: #b91c1c; --turuncu: #b45309; --gri: #5b6472; "
            "--cizgi: rgba(100,110,130,.24); --yazi: #111827; --zemin: #ffffff;")
    koyu = ("--mavi: #7eb0ff; --yesil: #4ade80; --kirmizi: #ff8f8f; --turuncu: #fbbf24; --gri: #a7b0bd; "
            "--cizgi: rgba(160,170,190,.26); --yazi: #f9fafb; --zemin: rgb(23,22,20);")
    try:
        tema = st.context.theme.type   # ilk çalıştırmada bilinmeyebilir: o zaman cihaz ayarı
    except Exception:
        tema = None
    kok = {"light": f":root {{{acik}}}", "dark": f":root {{{koyu}}}"}.get(
        tema, f":root {{{acik}}} @media (prefers-color-scheme: dark) {{:root {{{koyu}}}}}")
    st.markdown(f"<style>{kok}</style>", unsafe_allow_html=True)


# ---------------------------------------------------------------- erişim

def _sir(ad: str, varsayilan=None):
    try:
        return st.secrets.get(ad, varsayilan)
    except Exception:  # secrets dosyası hiç yoksa
        return varsayilan


def giris_kontrolu() -> bool:
    """Streamlit'te UYGULAMA_SIFRESI tanımlıysa şifre ister. Tanımlı değilse açık geçer."""
    sifre = _sir("UYGULAMA_SIFRESI")
    if not sifre or st.session_state.get("giris"):
        return True
    st.title("Borsa Takip")
    girilen = st.text_input("Şifre", type="password")
    if st.button("Giriş", type="primary", use_container_width=True):
        if girilen == sifre:
            st.session_state["giris"] = True
            st.rerun()
        st.error("Şifre yanlış.")
    return False


KISISEL_ANAHTARLAR = ("favoriler", "favori_sha", "sektor_notlari", "sektor_not_sha", "bildirim", "bildirim_sha")


def google_girisi_kurulu() -> bool:
    """Streamlit Secrets'ta [auth] bölümü varsa Google ile giriş açılır."""
    try:
        return "auth" in st.secrets
    except Exception:
        return False


def _eposta() -> str | None:
    """Google ile giriş yapmış kullanıcının e-postası (küçük harf); giriş yoksa None."""
    try:
        kullanici = getattr(st, "user", None)
        if not kullanici or not kullanici.get("is_logged_in"):
            return None
        eposta = kullanici.get("email")
        return str(eposta).strip().lower() if eposta else None
    except Exception:
        return None


def sahip_mi() -> bool:
    """Uygulama sahibi mi? Google girişindeki e-posta, Secrets'taki SAHIP_EPOSTA ile aynı olmalı.

    Sahip; haftalık portföy raporuna giren ana portföyü, kişisel raporları ve GitHub taramasını görür.
    SAHIP_EPOSTA tanımlı değilse kimse sahip sayılmaz (kişisel veri gizli kalır).

    Geçiş dönemi: Secrets'ta [auth] (Google girişi) yoksa uygulama tek kişilik çalışır, herkes sahip
    sayılır (PR 32 öncesindeki gibi). Google girişi kurulunca ayrım kendiliğinden devreye girer.
    """
    if not google_girisi_kurulu():
        return True
    eposta, sahip_eposta = _eposta(), _sir("SAHIP_EPOSTA")
    return bool(eposta and sahip_eposta and eposta == str(sahip_eposta).strip().lower())


def kullanici_yollari() -> tuple[str, str, str] | None:
    """Giriş yapan kullanıcının portföy ve favori dosyaları. Herkesin kendi dosyası vardır, karışmaz.

    Sahip mevcut portfoy/pozisyonlar.yaml ve portfoy/favoriler.yaml dosyalarını kullanır (haftalık rapor
    bunları okur). Diğer kullanıcılar portfoy/kullanicilar/<e-postanın özeti>/ altında saklanır; dosya
    adında e-posta görünmez. Giriş yoksa None: portföy yalnızca tarayıcı oturumunda durur.
    """
    from src import portfoy_kayit as pk

    if not google_girisi_kurulu():  # tek kişilik mod
        return pk.YOL, pk.FAVORI_YOL, pk.SEKTOR_NOT_YOL
    eposta = _eposta()
    if not eposta:
        return None
    if sahip_mi():
        return pk.YOL, pk.FAVORI_YOL, pk.SEKTOR_NOT_YOL
    klasor = pk.kullanici_klasoru(eposta, _sir("KULLANICI_TUZU"))
    return f"{klasor}/pozisyonlar.yaml", f"{klasor}/favoriler.yaml", f"{klasor}/sektor_notlari.yaml"


def _kisisel_temizle() -> None:
    for k in KISISEL_ANAHTARLAR:
        st.session_state.pop(k, None)


def kimlik_degisti_mi() -> None:
    """Aynı tarayıcıda giriş/çıkış olursa önceki kişinin portföyü ekranda kalmasın."""
    kimlik = _eposta() or ""
    if "_kimlik" in st.session_state and st.session_state["_kimlik"] != kimlik:
        _kisisel_temizle()
    st.session_state["_kimlik"] = kimlik


def giris_bolumu(yer: str) -> None:
    if not google_girisi_kurulu():
        return
    eposta = _eposta()
    if eposta:
        k1, k2 = st.columns([3, 1])
        k1.caption(f"{eposta}" + (" · sahip" if sahip_mi() else ""))
        if k2.button("Çıkış", key=f"cikis_{yer}"):
            _kisisel_temizle()
            st.logout()
        return
    if st.button("Google ile giriş yap", key=f"giris_{yer}", use_container_width=True):
        st.login()


# ---------------------------------------------------------------- hazır veri (yeniden başlatmada kaybolmaz)

@st.cache_resource(ttl=1800, show_spinner=False)
def hazir_paket() -> dict:
    """GitHub'daki hazır veri paketi (hazir-veri dalı, günde 2 kez Actions üretir). Alınamazsa {}.

    Yerelde hazir_cikti/hazir.pkl.gz varsa (betik elle çalıştırıldıysa) o da okunur, yenisi geçerli olur.
    """
    from src import hazir_veri as hv

    kayitlar: dict = {}
    yerel = hv.yerel_yol()
    if yerel.exists():
        kayitlar.update(hv.paket_oku(yerel.read_bytes()))
    token = _sir("GITHUB_TOKEN")
    if token:
        try:
            from src import portfoy_kayit as pk

            repo, _ = pk.kisisel_repo(sr.ayarlari_oku()["github"])  # paket favori/portföy kodlarını içerir
            istek = urllib.request.Request(
                f"https://api.github.com/repos/{repo}/contents/{hv.DOSYA_ADI}?ref={hv.DAL}",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw"})
            with urllib.request.urlopen(istek, timeout=30) as y:
                uzak = hv.paket_oku(y.read())
            for ad, (veri, zaman) in uzak.items():
                if ad not in kayitlar or kayitlar[ad][1] < zaman:
                    kayitlar[ad] = (veri, zaman)
        except Exception as e:
            print(f"[uyari] hazır veri paketi indirilemedi: {type(e).__name__}: {e}", file=sys.stderr)
    return kayitlar


def _yerel_dosya(ad: str) -> Path | None:
    from src import hazir_veri as hv

    klasor = hv.yerel_klasor()
    return klasor / f"{re.sub(r'[^A-Za-z0-9_]', '_', ad)}.pkl.gz" if klasor else None


def yerel_kaydet(ad: str, veri) -> None:
    """Canlı hesaplanan sonucu diske de yazar: uygulama aynı makinede yeniden başlarsa kaybolmaz."""
    from src import hazir_veri as hv

    try:
        dosya = _yerel_dosya(ad)
        if dosya is None:
            return
        dosya.parent.mkdir(parents=True, exist_ok=True)
        dosya.write_bytes(hv.paket_yaz({ad: (veri, datetime.now(TR_SAAT))}))
    except Exception:
        pass


def hazir_kayit(ad: str):
    """(veri, zaman): paketteki ya da diskteki en yeni taze kayıt; yoksa None."""
    from src import hazir_veri as hv

    adaylar = []
    try:
        k = hv.kayit_al(hazir_paket(), ad)
        if k:
            adaylar.append(k)
    except Exception:
        pass
    try:
        dosya = _yerel_dosya(ad)
        if dosya is not None and dosya.exists():
            k = hv.kayit_al(hv.paket_oku(dosya.read_bytes()), ad)
            if k:
                adaylar.append(k)
    except Exception:
        pass
    return max(adaylar, key=lambda k: k[1]) if adaylar else None


# ---------------------------------------------------------------- önbellekli veri

@st.cache_data(ttl=6 * 3600, show_spinner=False)
def piyasa_oranlari() -> pd.DataFrame:
    hazir = hazir_kayit("ortak_oranlar")
    return hazir[0] if hazir is not None else sr.piyasa_oranlari()


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def sektor_listesi() -> list[dict]:
    hazir = hazir_kayit("ortak_sektorler")
    return hazir[0] if hazir is not None else sr.sektorler()


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def evren():
    """Tüm BIST oranları (sektör içi puanlama için). Alınamazsa None: puanlar mutlak eşiklerle çıkar."""
    from src import evren as ev

    hazir = hazir_kayit("ortak_evren")
    if hazir is not None:
        return hazir[0]
    try:
        return ev.evren_verisi(tanilama=False)
    except Exception:
        return None


@st.cache_data(ttl=3600, show_spinner=False)
def veri_dogrulama() -> dict:
    """Hazır veri paketindeki çapraz veri kontrolü {kod: {durum, aciklama, fiyat_tarihi}}; yoksa {}.

    Kontrol GitHub'da paket üretilirken yapılır; burada ağ çağrısı yoktur."""
    hazir = hazir_kayit("dogrulama")
    return hazir[0] if hazir is not None and isinstance(hazir[0], dict) else {}


def dogrulama_kaydi(kod: str) -> dict | None:
    try:
        return veri_dogrulama().get(kod)
    except Exception:
        return None


def dogrulama_rozeti(kod: str) -> None:
    """Hisse sayfasında: veri şüpheli / eski / oranlar farklı uyarısı (tutarlıysa hiçbir şey göstermez)."""
    from src import capraz_kontrol as ck

    r = ck.rozet(dogrulama_kaydi(kod))
    if r is None:
        return
    baslik, aciklama = r
    durum = dogrulama_kaydi(kod)["durum"]
    metin = f"**{baslik}.** {aciklama}"
    if durum in ("şüpheli", "eski"):
        st.warning(metin + " Kararı vermeden önce fiyatı aracı kurumunuzdan kontrol edin.")
    else:
        st.caption(metin)


@st.cache_data(ttl=3600, show_spinner=False)
def rapor(kod: str, _ilerleme=None) -> sr.Rapor:
    """_ilerleme(oran, metin): adım bildirimi (önbellek anahtarına girmez; önbellekteyse hiç çağrılmaz)."""
    bildir = _ilerleme or (lambda oran, metin: None)
    # Birbirinden bağımsız üç ortak veri aynı anda alınır (önbellekteyse anında döner)
    isler = {ad: arka_plan(f) for ad, f in (("oranlar", piyasa_oranlari), ("liste", sektor_listesi), ("evren", evren))}

    def sonuc(ad):
        try:
            return isler[ad].result()
        except Exception:
            return None

    bildir(0.03, "Tüm BIST oranları (ilk açılışta 1–2 dk)")
    evren_df = sonuc("evren")
    bildir(0.20, "Sektör oranları")
    oranlar = sonuc("oranlar")
    bildir(0.25, "Sektör listesi")
    liste = sonuc("liste")
    _ILERLEME.adim = bildir  # puan kartının iç adımları (fiyat, kurum, bilanço) aynı çubuğa yazılır
    _canli_veriyi_on_yukle(kod)
    tms29_hazirla()
    try:
        return sr.olustur(kod, oranlar=oranlar, sektor_listesi=liste, evren_df=evren_df, ilerleme=bildir)
    finally:
        _ILERLEME.adim = None


# ---------------------------------------------------------------- canlı rapor hızı
# Ölçüm (09.12.2026, KTLEV canlı rapor 577 sn): puan kartı ve rapor aynı hissenin verisini (İş Yatırım şirket
# kartı, temettü, 3 mali tablo, kurum hedefleri, KAP künyesi) sırayla ve her biri için yeni bir borsapy.Ticker ile
# alıyordu; Ticker kendi önbelleğini paylaşmadığı için aynı sayfalar tekrar indiriliyordu.
# Çözüm: (1) aynı hisse için birkaç dakika aynı Ticker nesnesi kullanılır, (2) bu veriler raporun başında
# aynı anda istenir; puan kartı sırası gelince hazır bulur. Skor ve kurallar değişmez.

TICKER_OMRU = 300      # sn: aynı hissenin Ticker nesnesi bu süre paylaşılır
TICKER_AZAMI = 60      # bellekte en fazla bu kadar hisse (tarama sırasında şişmesin)
FIYAT_TAZELIK = 15 * 60  # sn: seans içinde disk fiyat önbelleği bu süreden eskiyse yeniden alınır


def _ortak_ticker_fabrikasi(asil, omur: float = TICKER_OMRU, azami: int = TICKER_AZAMI, saat=time.time):
    """borsapy.Ticker yerine: aynı sembol için `omur` saniye aynı nesneyi döndürür."""
    from collections import OrderedDict

    bellek: OrderedDict = OrderedDict()
    kilit = threading.Lock()

    def Ticker(sembol, *a, **k):
        if a or k or not isinstance(sembol, str):
            return asil(sembol, *a, **k)
        anahtar = sembol.upper().strip()
        simdi = saat()
        with kilit:
            kayit = bellek.get(anahtar)
            if kayit is not None and simdi - kayit[1] < omur:
                bellek.move_to_end(anahtar)
                return kayit[0]
            t = asil(sembol)
            bellek[anahtar] = (t, simdi)
            bellek.move_to_end(anahtar)
            while len(bellek) > azami:
                bellek.popitem(last=False)
            return t

    Ticker._ortak = True
    Ticker._asil = asil
    return Ticker


def fiyat_onbellegi_bayat_mi(yazilma: datetime, simdi: datetime, tazelik: float = FIYAT_TAZELIK) -> bool:
    """Günlük fiyat dosyası (gün içinde bir kez yazılır) bayatladı mı? Saatler İstanbul saatidir.

    Hafta içi seans (10:00–18:20) başladıktan sonra, dosya son fiyat değişiminden `tazelik` saniyeden daha
    önce yazılmışsa bayattır. Sabah seans öncesi yazılan dosya dünkü kapanışı taşır; bu yüzden gün içinde
    hisse sayfası eski fiyatı (ör. KTLEV 13,30 iken 12,16) gösteriyordu.
    """
    if simdi.weekday() >= 5:
        return False
    acilis = simdi.replace(hour=10, minute=0, second=0, microsecond=0)
    kapanis = simdi.replace(hour=18, minute=20, second=0, microsecond=0)
    if simdi < acilis:
        return False
    son_degisim = min(simdi, kapanis)
    return (son_degisim - yazilma).total_seconds() > tazelik


def _taze_fiyat_sarmalayicisi(asil, yol_bul):
    """veri.fiyat_gecmisi: seans içinde bayat disk önbelleğini silip yeniden alır (aynı imza)."""
    if getattr(asil, "_taze", False):
        return asil
    tz = ZoneInfo("Europe/Istanbul")

    def fiyat_gecmisi(kod, periyot="5y", onbellek=True):
        if onbellek:
            try:
                yol = yol_bul(kod, periyot)
                if yol.exists():
                    yazilma = datetime.fromtimestamp(yol.stat().st_mtime, tz)
                    if fiyat_onbellegi_bayat_mi(yazilma, datetime.now(tz)):
                        yol.unlink(missing_ok=True)
            except Exception:
                pass
        return asil(kod, periyot, onbellek)

    fiyat_gecmisi._taze = True
    return fiyat_gecmisi


@st.cache_resource(show_spinner=False)
def canli_yamalari_kur() -> bool:
    """Ortak Ticker ve taze fiyat (uygulama açılışında bir kez). Testlerde kurulmaz (sahte veriyi bozmasın)."""
    if "pytest" in sys.modules:
        return False
    try:
        import borsapy as bp

        if not getattr(bp.Ticker, "_ortak", False):
            bp.Ticker = _ortak_ticker_fabrikasi(bp.Ticker)
        _borsapy_tek_ucus()
    except Exception:
        pass
    try:
        from src import veri

        veri.fiyat_gecmisi = _taze_fiyat_sarmalayicisi(veri.fiyat_gecmisi, veri._onbellek_yolu)
    except Exception:
        pass
    _sureli_mali_tablolar()
    return True


@st.cache_resource(ttl=12 * 3600, show_spinner=False)
def tms29_hazirla() -> bool:
    """TMS 29 tek çeyrek / son 12 ay düzeltmesi için aylık TÜFE (12 saatte bir). Alınamazsa düzeltmesiz."""
    if "pytest" in sys.modules:
        return False
    try:
        from src import tms29

        return tms29.yuklu_mu() or tms29.yukle()
    except Exception:
        return False


@st.cache_resource(show_spinner=False)
def _on_yukleme_havuzu() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=16, thread_name_prefix="on_yukleme")


_CANLI_RAPOR = {"sayi": 0}
_CANLI_KILIT = threading.Lock()


def _canli_veriyi_on_yukle(kod: str) -> list:
    """Puan kartı ve raporun tek tek bekleyeceği ağ isteklerini aynı anda başlatır (sonuçları beklemez).

    Hepsi borsapy'nin kendi önbelleğine ya da ortak Ticker nesnesine yazılır; sırayla çalışan
    puan kartı aynı veriyi istediğinde beklemez. Hata olursa sessizce geçer (puan kartı kendisi yeniden dener).
    """
    try:
        import borsapy as bp
        from src import metrikler, sektor_durumu, veri
    except Exception:
        return []
    t = bp.Ticker(kod)
    banka = kod in metrikler.BANKALAR
    isler = [
        lambda: t.info._load_extended(), lambda: t.info._load_dividends(),
        lambda: t.analyst_price_targets, lambda: t.recommendations_summary, lambda: t.recommendations,
        lambda: t.quarterly_income_stmt, lambda: t.quarterly_cashflow, lambda: t.quarterly_balance_sheet,
        lambda: sr.mali_tablolar(kod, banka), lambda: sektor_durumu.sektor_puani(kod),
        lambda: veri.fiyat_gecmisi(kod, "2y"), lambda: veri.endeks_gecmisi("XU100", "2y"),
    ]
    # Mali tablolar birkaç biçimde (sanayi, banka, diğer finans) sırayla denenir; KTLEV gibi finans şirketlerinde
    # yanlış biçim denemeleri dakikalar sürüyordu. Hepsi aynı anda istenir, sıralı deneme hazır bulur.
    for grup in sr._grup_sirasi(banka):
        isler.append(lambda g=grup: sr.uzun_ceyrekler(kod, g))
        for ad, ceyrek in (("get_balance_sheet", True), ("get_income_stmt", False), ("get_income_stmt", True)):
            isler.append(lambda g=grup, ad=ad, c=ceyrek: getattr(t, ad)(quarterly=c, financial_group=g))

    def calis(f):
        try:
            return f()
        except Exception:
            return None

    return [_on_yukleme_havuzu().submit(calis, f) for f in isler]


def _kopya(x):
    if isinstance(x, pd.DataFrame):
        return x.copy()
    if isinstance(x, tuple):
        return tuple(_kopya(v) for v in x)
    if isinstance(x, dict):
        return dict(x)
    return x


def _tek_ucus(fn, omur: float = 300, bekleme: float = 240, saat=time.time):
    """Aynı argümanla aynı anda gelen çağrılar tek ağ isteğini paylaşır; sonuç `omur` saniye saklanır.

    Ölçümde ön yükleme ile puan kartı aynı İş Yatırım sayfasını aynı anda ayrı ayrı istiyordu (ilk istek
    bitmeden ikincisi başlıyordu). Hata saklanmaz: o an bekleyenler aynı hatayı alır, sonraki çağrı yeniden dener.
    """
    if getattr(fn, "_tek_ucus", False):
        return fn
    bellek: dict = {}
    kilit = threading.Lock()

    def sarili(*a, **k):
        try:
            anahtar = repr((a, sorted(k.items())))
        except Exception:
            return fn(*a, **k)
        simdi = saat()
        with kilit:
            for eski in [x for x, v in bellek.items() if v["bitis"] is not None and simdi - v["bitis"] >= omur]:
                bellek.pop(eski, None)
            kayit = bellek.get(anahtar)
            sahip = kayit is None
            if sahip:
                kayit = {"olay": threading.Event(), "bitis": None, "sonuc": None, "hata": None}
                bellek[anahtar] = kayit
        if sahip:
            try:
                kayit["sonuc"] = fn(*a, **k)
            except BaseException as e:
                kayit["hata"] = e
            finally:
                kayit["bitis"] = saat()
                if kayit["hata"] is not None:
                    with kilit:
                        if bellek.get(anahtar) is kayit:
                            bellek.pop(anahtar, None)
                kayit["olay"].set()
        elif not kayit["olay"].wait(bekleme):
            return fn(*a, **k)
        if kayit["hata"] is not None:
            raise kayit["hata"]
        return _kopya(kayit["sonuc"])

    sarili._tek_ucus = True
    sarili.__wrapped__ = fn
    return sarili


def _sureli_mali_tablolar() -> None:
    """sr.mali_tablolar: ön yüklemede alınan tablolar rapor içinde tekrar indirilmesin (10 dk, eşzamanlı tek istek)."""
    sr.mali_tablolar = _tek_ucus(sr.mali_tablolar, 600)
    sr.uzun_ceyrekler = _tek_ucus(sr.uzun_ceyrekler, 600)


def _borsapy_tek_ucus() -> None:
    """borsapy'nin yavaş İş Yatırım / hedeffiyat / KAP isteklerini tek uçuşlu yapar (yalnız bu uygulamada)."""
    from borsapy import ticker as bt
    from borsapy._providers import hedeffiyat, isyatirim, kap

    hedefler = [(isyatirim.IsYatirimProvider, ("_fetch_financial_table", "get_financial_statements",
                                               "get_company_metrics", "get_dividends", "get_recommendations")),
                (hedeffiyat.HedeFiyatProvider, ("get_price_targets", "get_recommendations_summary")),
                (type(kap.get_kap_provider()), ("get_company_details",)),
                (bt.EnrichedInfo, ("_load_extended", "_load_dividends"))]
    for sinif, adlar in hedefler:
        for ad in adlar:
            f = getattr(sinif, ad, None)
            if f is not None:
                setattr(sinif, ad, _tek_ucus(f))


@st.cache_resource(show_spinner=False)
def _havuz() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=8, thread_name_prefix="veri")


@st.cache_resource(show_spinner=False)
def _rapor_havuzu() -> ThreadPoolExecutor:
    """Hisse raporları için ayrı havuz (rapor içindeki ortak veri işleri _havuz'da çalışır; kilitlenmesin)."""
    return ThreadPoolExecutor(max_workers=4, thread_name_prefix="rapor")


def arka_plan(fn, *a):
    """Önbellekli bir veri fonksiyonunu ayrı iş parçacığında başlatır (oturum bağlamıyla)."""
    try:
        from streamlit.runtime.scriptrunner import add_script_run_ctx, get_script_run_ctx

        ctx = get_script_run_ctx()
    except Exception:
        ctx = None

    def calis():
        if ctx is not None:
            add_script_run_ctx(threading.current_thread(), ctx)
        return fn(*a)

    return _havuz().submit(calis)


ISITMA_ARALIGI = 55 * 60


ISITMA_ESZAMANLI = 3
ISITMA_GECIKME = 45


def _isit_hisse(kod: str) -> None:
    from src import metrikler

    # Kullanıcı canlı rapor beklerken arka plan ısıtması aynı kaynaklara yüklenmesin (en fazla 5 dk bekler)
    bekle_bitis = time.time() + 300
    while _CANLI_RAPOR["sayi"] > 0 and time.time() < bekle_bitis:
        time.sleep(2)
    try:
        if hazir_kayit(f"rapor_{kod}") is None:  # hazır pakette tazesi varsa yeniden hesaplanmaz
            yerel_kaydet(f"rapor_{kod}", rapor(kod))
        temel_veri(kod, kod in metrikler.BANKALAR)
    except Exception:
        pass


def _isit_ortak() -> None:
    """Sayfaların ilk açılışta beklettiği ortak veriler (şirket listesi, sektör/endeks üyeleri, KAP akışı…)."""
    isler = [hisse_listesi, sirket_adlari, sektor_haritasi, piyasa_ozeti, dis_etken_serileri,
             lambda: endeks_1y("XU100"), lambda: kuresel_veri(bekle=0)]
    isler += [lambda e=e: endeks_uyeleri(e) for e in ENDEKS_FILTRELERI.values()]

    def calis(f):
        try:
            f()
        except Exception:
            pass

    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="isitma_ortak") as havuz:
        list(havuz.map(calis, isler))
    calis(lambda: kap_listesi(3))  # hisse listesi ve endeks üyeleri hazır olunca


def _isit_dongu() -> None:
    """Ortak verileri ve takip listesindeki hisselerin raporlarını arka planda hazır tutar.

    Uygulama yeniden başlayınca (yeni sürüm) önbellek boşalır: hisseler 3'erli paralel hazırlanır,
    ortak veriler (tüm BIST) ilk hissenin raporu içinde zaten aynı anda alınır.
    """
    # İlk açan kullanıcının sayfasıyla aynı kaynaklara yüklenip onu yavaşlatmasın diye biraz beklenir
    time.sleep(ISITMA_GECIKME)
    while True:
        bas = time.time()
        _isit_ortak()
        try:
            kodlar = takip_listesi()
        except Exception:
            kodlar = []
        try:
            with ThreadPoolExecutor(max_workers=ISITMA_ESZAMANLI, thread_name_prefix="isitma") as havuz:
                list(havuz.map(_isit_hisse, kodlar))
        except Exception:
            pass
        time.sleep(max(ISITMA_ARALIGI - (time.time() - bas), 60))


@st.cache_resource(show_spinner=False)
def isiticiyi_baslat() -> bool:
    """Uygulama açılınca bir kez başlar; testlerde çalışmaz."""
    if "pytest" in sys.modules:
        return False
    threading.Thread(target=_isit_dongu, name="isitici", daemon=True).start()
    return True


_ILERLEME = threading.local()


def _ilerleme_izleyicisini_kur() -> None:
    """metrikler.topla'yı, o an çalışan oturuma 'şu hisse başladı' haberi veren ince bir sarmalayıcıyla değiştirir.

    Haber yalnızca aynı iş parçacığında bir dinleyici kayıtlıysa gider; diğer oturumları etkilemez.
    Tarama kodu değişmez, skor hesabı aynen çalışır.
    """
    from src import metrikler

    if getattr(metrikler.topla, "_izleniyor", False):
        return
    asil = metrikler.topla

    def sarili(kod, *a, **k):
        dinleyici = getattr(_ILERLEME, "dinleyici", None)
        if dinleyici:
            try:
                dinleyici(kod)
            except Exception:
                pass
        return asil(kod, *a, **k)

    sarili._izleniyor = True
    metrikler.topla = sarili

    # Hisse raporu: puan kartının her veri adımı (etiketiyle) yüzde çubuğuna yazılır
    asil_guvenli = metrikler._guvenli

    def guvenli(fn, varsayilan=None, etiket=None):
        adim = getattr(_ILERLEME, "adim", None)
        if adim and etiket:
            for anahtar, (oran, metin) in PUAN_ADIMLARI.items():
                if anahtar in etiket:
                    try:
                        adim(oran, metin)
                    except Exception:
                        pass
                    break
        return asil_guvenli(fn, varsayilan, etiket)

    metrikler._guvenli = guvenli

    # 1. aşama (tüm BIST oranları): her oran sorgusunu bildirir; uygulamada önbellek hazırsa onu kullanır
    from src import evren as ev

    if getattr(ev._ekran, "_izleniyor", False):
        return
    asil_ekran, asil_evren = ev._ekran, ev.evren_verisi

    def ekran(*a, **k):
        asama = getattr(_ILERLEME, "asama", None)
        if asama:
            try:
                asama()
            except Exception:
                pass
        return asil_ekran(*a, **k)

    def evren_verisi(*a, **k):
        if getattr(_ILERLEME, "onbellek", False):
            _ILERLEME.onbellek = False  # evren() içeride yine bu fonksiyonu çağırır: asıl hesaba gitsin
            try:
                hazir = evren()
            finally:
                _ILERLEME.onbellek = True
            if hazir is not None and not hazir.empty:
                return hazir.copy()
        return asil_evren(*a, **k)

    ekran._izleniyor = True
    ev._ekran, ev.evren_verisi = ekran, evren_verisi
    try:
        _yavas_cagrilari_sakla()
    except Exception:
        pass


_SURELI_BELLEK: dict = {}


def _sureli(fn, saniye: float = 12 * 3600):
    """Ağ çağrısı yapan saf bir fonksiyonu süreç içinde belli süre saklar (sonuç None ise saklamaz)."""
    if getattr(fn, "_sureli", False):
        return fn

    def sarili(*a):
        anahtar = (fn.__module__, fn.__name__, a)
        k = _SURELI_BELLEK.get(anahtar)
        if k and time.time() - k[1] < saniye:
            return k[0]
        sonuc = fn(*a)
        if sonuc is not None:
            _SURELI_BELLEK[anahtar] = (sonuc, time.time())
        return sonuc

    sarili._sureli = True
    return sarili


def _yavas_cagrilari_sakla() -> None:
    """Her hisse raporunda yeniden alınan ama gün içinde değişmeyen veriler (katılım fonu getirisi). TÜFE'yi src/resmi_veri saklar."""
    from src import getiri

    getiri.fon_getirisi_12ay = _sureli(getiri.fon_getirisi_12ay)
    _sureli_mali_tablolar()


PUAN_ADIMLARI = {  # metrikler/tarama etiketindeki ifade -> (oran, ekrandaki adım)
    "info": (0.34, "Şirket bilgileri ve oranlar"), "analist hedefi": (0.42, "Kurum hedef fiyatları"),
    "fiyat geçmişi": (0.50, "Fiyat geçmişi"), "teknik": (0.56, "Teknik göstergeler"),
    "kurum önerileri": (0.61, "Kurum önerileri"), "İş Yatırım önerisi": (0.64, "Kurum önerileri"),
    "sektör görünümü": (0.67, "Sektör görünümü"), "bilanço": (0.72, "Bilanço puanı"),
}


def _sure(sn: float) -> str:
    sn = int(max(sn, 0))
    return f"{sn // 60} dk {sn % 60:02d} sn" if sn >= 60 else f"{sn} sn"


TARAMA_ES_ZAMANLI = 3  # arayüzde hisseler aynı anda puanlanır (GitHub taraması sırayla kalır)


def hazir_tarama(kodlar: tuple[str, ...]) -> tuple[pd.DataFrame, datetime] | None:
    """Hazır veri paketindeki (Actions, hafta içi 06:30 ve 18:45) şirket raporlarının puan satırları.

    Takip listesinin raporları pakette hazır; puan satırı tarama.puanla'nın aynı çıktısıdır. Canlı tarama
    sürerken bunlar hemen gösterilir. Döndürür: (satırlar, en eski kaydın zamanı) ya da hiçbiri yoksa None."""
    satirlar, zamanlar = [], []
    for kod in kodlar:
        try:
            k = hazir_kayit(f"rapor_{kod}")
        except Exception:
            k = None
        skor = getattr(k[0], "skor", None) if k else None
        if isinstance(skor, dict) and skor.get("kod"):
            satirlar.append(skor)
            zamanlar.append(k[1])
    if not satirlar:
        return None
    df = pd.DataFrame(satirlar).sort_values("skor", ascending=False, na_position="last")
    return df, min(zamanlar)


def tarama_calistir(kodlar: tuple[str, ...], bildir=None, onizleme=None) -> pd.DataFrame:
    """Taramayı çalıştırır. bildir(oran, metin, alt): ilerleme haberi (verilmezse ekrana çubuk çizilir).

    onizleme(df, zaman): takip listesi taramasında hazır paketteki puanlar varsa canlı tarama başlamadan verilir."""
    from src import tarama, temel_skor

    _ilerleme_izleyicisini_kur()
    tum_bist = kodlar == ("__TUM_BIST__",)
    if tum_bist:
        ayar = temel_skor.kurallari_oku().get("tarama", {})
        toplam = ayar.get("aday_sayisi", 40) + ayar.get("disi_aday_sayisi", 20) + len(tarama.takip_listesi())
    else:
        toplam = len(kodlar)

    if bildir is None:
        cubuk, bilgi = st.progress(0.0, text="Hazırlanıyor…"), st.empty()

        def bildir(oran, metin, alt=""):
            cubuk.progress(oran, text=metin)
            if alt:
                bilgi.caption(alt)
            else:
                bilgi.empty()

    if onizleme is not None and not tum_bist:
        try:
            hazir = hazir_tarama(kodlar)
            if hazir is not None:
                onizleme(*hazir)
        except Exception as e:
            print(f"[uyari] hazır tarama: {type(e).__name__}: {e}", file=sys.stderr)

    baslangic = time.time()
    durum = {"bitti": 0, "ilk": None, "suren": []}
    kilit = threading.Lock()

    def yaz() -> None:
        simdi = time.time()
        bitti = durum["bitti"]
        hisse_basi = (simdi - durum["ilk"]) / bitti if bitti and durum["ilk"] else None
        kalan = f" · tahmini {_sure(hisse_basi * max(toplam - bitti, 0))} kaldı" if hisse_basi else ""
        ust = "en fazla " if tum_bist else ""
        oran = min(bitti / toplam, 1.0) if toplam else 0.0
        on = "2. aşama: " if tum_bist else ""
        suren = ", ".join(durum["suren"][-TARAMA_ES_ZAMANLI:])
        bildir(oran, f"{on}{bitti}/{ust}{toplam} hisse bitti (%{oran * 100:.0f})"
                     f"{' · şimdi: ' + suren if suren else ''}{kalan}",
               f"Geçen süre {_sure(simdi - baslangic)}.")

    def dinleyici(kod: str) -> None:  # hisse başladı
        with kilit:
            if durum["ilk"] is None:
                durum["ilk"] = time.time()
            if kod not in durum["suren"]:
                durum["suren"].append(kod)
            yaz()

    def hisse_bitti(kod: str) -> None:  # hisse bitti ya da süre aşımıyla atlandı
        with kilit:
            durum["bitti"] += 1
            if kod in durum["suren"]:
                durum["suren"].remove(kod)
            yaz()

    from src import evren as ev

    olcut_sayisi = len(ev.OLCUTLER)
    asama_durum = {"n": 0}

    def asama() -> None:
        asama_durum["n"] += 1
        n = min(asama_durum["n"], olcut_sayisi)
        bildir((n - 1) / olcut_sayisi,
               f"1. aşama: tüm BIST'in oranları alınıyor · {n}/{olcut_sayisi} (%{(n - 1) / olcut_sayisi * 100:.0f})",
               f"Geçen süre {_sure(time.time() - baslangic)}.")

    def havuz_baslat() -> None:  # puanlama havuzundaki her iş parçacığı ilerlemeyi aynı yere bildirir
        _ILERLEME.dinleyici, _ILERLEME.asama, _ILERLEME.onbellek = dinleyici, asama, False

    if tum_bist:
        bildir(0.0, "1. aşama: tüm BIST'in oranları alınıyor…")
    _ILERLEME.dinleyici, _ILERLEME.asama, _ILERLEME.onbellek = dinleyici, asama, tum_bist
    tarama.ES_ZAMANLI.sayi, tarama.ES_ZAMANLI.baslatici = TARAMA_ES_ZAMANLI, havuz_baslat
    tarama.ES_ZAMANLI.bitti = hisse_bitti
    try:
        if tum_bist:
            df, _ = tarama.evren_taramasi()
        else:
            df = tarama.puanla(list(kodlar), evren_df=evren())
    finally:
        _ILERLEME.dinleyici = _ILERLEME.asama = None
        _ILERLEME.onbellek = False
        tarama.ES_ZAMANLI.sayi, tarama.ES_ZAMANLI.baslatici, tarama.ES_ZAMANLI.bitti = 1, None, None
    atlanan = list(df.attrs.get("atlanan") or [])
    bildir(0.99, "Bilgi etiketleri…")
    try:
        df = tarama_etiketleri(df)
    except Exception as e:
        print(f"[uyari] tarama etiketleri: {type(e).__name__}: {e}", file=sys.stderr)
    df.attrs["atlanan"] = atlanan
    bildir(1.0, f"Bitti · {len(df)} hisse · {_sure(time.time() - baslangic)}")
    return df


# ---------------------------------------------------------------- tarama: sunucuda arka planda
# 11.12.2026: tarama sayfanın içinde çalışıyordu; geri tuşu, başka sayfaya geçmek ya da telefon ekranının
# kapanması taramayı yarıda kesiyordu. Artık sunucuda ayrı iş parçacığında sürer; kişi başına son iş saklanır,
# sayfaya dönünce ilerleme ya da sonuç görünür.

@st.cache_resource(show_spinner=False)
def _tarama_isleri() -> dict:
    return {"kilit": threading.Lock(), "isler": {}}


def _tarama_anahtari() -> str:
    if "pytest" in sys.modules:  # testler birbirinin taramasını görmesin (depo süreç boyunca paylaşılır)
        return st.session_state.setdefault("_tarama_test_anahtari", f"test_{time.time_ns()}")
    return _eposta() or "ortak"


TARAMA_OLU_SN = 10 * 60  # bu kadar süre hiç ilerleme haberi gelmeyen tarama durmuş sayılır


def tarama_isi() -> dict | None:
    is_ = _tarama_isleri()["isler"].get(_tarama_anahtari())
    if is_ and is_["durum"] == "calisiyor" and time.time() - is_.get("son_haber", is_["baslangic"]) > TARAMA_OLU_SN:
        # Takılan tarama sonsuza dek "sürüyor" görünüp yeni taramayı engellemesin
        is_.update(durum="hata", bitis=time.time(),
                   hata=f"{TARAMA_OLU_SN // 60} dakikadır ilerleme yok, tarama durduruldu")
    return is_


def tarama_baslat(kodlar: tuple[str, ...]) -> bool:
    """Taramayı arka planda başlatır; bu kişinin süren bir taraması varsa yenisini başlatmaz."""
    depo, anahtar = _tarama_isleri(), _tarama_anahtari()
    with depo["kilit"]:
        eski = depo["isler"].get(anahtar)
        if eski and eski["durum"] == "calisiyor":
            return False
        is_ = {"kodlar": kodlar, "durum": "calisiyor", "oran": 0.0, "metin": "Hazırlanıyor…", "alt": "",
               "baslangic": time.time(), "son_haber": time.time(), "bitis": None, "df": None, "hata": None,
               "onizleme": None}
        depo["isler"][anahtar] = is_

    def bildir(oran, metin, alt=""):
        is_.update(oran=float(oran), metin=metin, alt=alt, son_haber=time.time())

    def onizleme(df, zaman):
        is_["onizleme"] = (df, zaman)

    def calis():
        try:
            df = tarama_calistir(kodlar, bildir, onizleme)
            if kodlar == TUM_BIST:  # her tüm BIST taraması canlı listeyi de yeniler (dondurulmuş listeye dokunmaz)
                bildir(0.99, "Canlı liste hazırlanıyor (tedbir ve düşen bıçak kontrolü)…")
                try:
                    canli_liste_guncelle(df)
                except Exception as e:
                    print(f"[uyari] canlı liste: {type(e).__name__}: {e}", file=sys.stderr)
            if is_["durum"] != "calisiyor":  # durmuş sayıldıysa (ilerleme yok) geç gelen sonuç yine de gösterilir
                is_["hata"] = None
            is_["df"] = df
            is_["durum"] = "bitti"
        except Exception as e:
            is_["hata"] = f"{type(e).__name__}: {e}"
            is_["durum"] = "hata"
        finally:
            is_["bitis"] = time.time()

    if "pytest" in sys.modules:  # testlerde aynı akışta biter
        calis()
    else:
        threading.Thread(target=calis, name=f"tarama_{anahtar}", daemon=True).start()
    return True


TUM_BIST = ("__TUM_BIST__",)


@st.cache_resource(show_spinner=False)
def _canli_liste() -> dict:
    """Tüm oturumların paylaştığı son canlı liste; uygulama yeniden başlarsa diskteki kayıttan okunur."""
    from src import canli_takip

    return {"veri": canli_takip.canli_oku()}


def canli_liste_guncelle(df: pd.DataFrame) -> dict:
    """Tüm BIST taramasının sonucundan canlı listeyi kurar ve saklar (haftalık taramayla aynı kurallar)."""
    from src import canli_takip

    bul, _ = canli_takip.etiket_bulucu()
    kalan, cikan = canli_takip.canli_secim(df, bul)
    veri = canli_takip.canli_kaydet(kalan, cikan, datetime.now(TR_SAAT))
    _canli_liste()["veri"] = veri
    return veri


@st.fragment(run_every=10)
def canli_liste_bolumu() -> None:
    """Listeler > Takip listesi: canlı liste ("Şimdi yenile" ile bugünkü skorlar). Bilgi içindir; getiri kayıtlı sepetle ölçülür.
    15.12.2026: telefonda yer kaplamasın diye açılır bölümde; yenileme sürerken açık durur."""
    veri = _canli_liste()["veri"]
    is_ = tarama_isi()
    suruyor = bool(is_ and is_["durum"] == "calisiyor")
    sayi = f" · {len(veri.get('kalan') or [])} hisse" if veri else ""
    with st.expander(f"Canlı liste (bilgi){sayi}", expanded=suruyor):
        _canli_liste_icerik(veri, is_, suruyor)


def _canli_liste_icerik(veri: dict | None, is_: dict | None, suruyor: bool) -> None:
    esik = sr.ayarlari_oku()["kriter_karari"]["uygun_skor"]
    if veri:
        zaman = datetime.fromisoformat(veri["zaman"]).astimezone(TR_SAAT)
        kalan, cikan = veri.get("kalan") or [], veri.get("cikan") or []
        st.caption(f"Canlı · {zaman:%d.%m.%Y %H:%M} itibarıyla · {len(kalan)} hisse. Skoru {_sayi_tr(esik, 1)} "
                   "ve üstü, düşen bıçak olmayanlar; haftalık taramayla aynı kurallar.")
        if kalan:
            st.markdown("".join(f"<span class='etiket'><b>{u['kod']}</b> {_sayi_tr(u['skor'], 2)}</span>"
                                for u in kalan), unsafe_allow_html=True)
        else:
            st.caption("Bu yenilemede eşiği geçen hisse çıkmadı.")
        if cikan:
            st.caption("Çıkarıldı (düşen bıçak): " + ", ".join(u["kod"] for u in cikan))
    else:
        tarih, _ = kriter_listesi()
        st.caption("Henüz yenilenmedi. Şimdilik geçerli liste haftalık taramanınki"
                   + (f" ({tarih})" if tarih else "") + ".")
    if suruyor and is_.get("kodlar") == TUM_BIST:
        st.progress(min(max(is_["oran"], 0.0), 1.0), text=is_["metin"])
        st.caption(f"Yenileniyor, geçen süre {_sure(time.time() - is_['baslangic'])}. Sunucuda sürer; sayfadan "
                   "çıkabilirsiniz.")
    elif suruyor:
        st.caption("Aşağıdaki Tarama bölümünde süren bir tarama var; bitince yenileyebilirsiniz.")
    if st.button("Şimdi yenile (tüm BIST, 5–15 dk)", key="canli_yenile", use_container_width=True,
                 disabled=suruyor, help="Tüm BIST'i bugünkü verilerle tarar ve canlı listeyi kurar. "
                                        "Kayıtlı sepeti ve getiri kaydını değiştirmez."):
        tarama_baslat(TUM_BIST)
        st.rerun(scope="fragment")
    st.caption("Canlı liste bilgi içindir. Sepetin getirisi kayıtlı sepetle ölçülür.")


@st.fragment(run_every=2)
def tarama_ilerlemesi() -> None:
    """Süren taramanın çubuğu (2 sn'de bir). Bitince sayfa sonuçla yeniden çizilir."""
    is_ = tarama_isi()
    if not is_:
        return
    if is_["durum"] == "calisiyor":
        st.progress(min(max(is_["oran"], 0.0), 1.0), text=is_["metin"])
        st.caption(f"Geçen süre {_sure(time.time() - is_['baslangic'])}. Tarama sunucuda sürüyor: başka sayfaya "
                   "geçebilir, geri tuşuna basabilir ya da telefonu kapatabilirsiniz; dönünce sonucu burada görürsünüz.")
    elif st.session_state.get("tarama_gosterilen") != is_["bitis"]:
        st.rerun()


def tarama_etiketleri(df: pd.DataFrame) -> pd.DataFrame:
    """'etiket' ve 'etiket_aciklama' sütunları (src.etiketler; skora girmez). Bilanço sürprizi haftalık taramada."""
    from src import etiketler, veri

    if df.empty or "kod" not in df:
        return df
    df = df.copy()
    df["etiket"], df["etiket_aciklama"] = "", ""
    df["oynaklik"] = float("nan")   # yalnız bilgi (13.12.2026): skora, takip listesine, sepete girmez
    sira = etiketler.piyasa_degeri_sirasi(evren())
    endeks = veri.endeks_gecmisi("XU100", "5y")
    if endeks is None or endeks.empty:
        return df
    e = endeks["Close"]

    def bir(i_kod):
        i, kod = i_kod
        try:
            o = etiketler.fiyat_olcumleri(veri.fiyat_gecmisi(kod, "5y")["Close"], e)
        except Exception:
            return i, "", "", None
        dt = bool(df.at[i, "deger_tuzagi"]) if "deger_tuzagi" in df and pd.notna(df.at[i, "deger_tuzagi"]) else None
        try:   # ana ad için reel kâr (12.12.2026: kartlarda ana ad ve düşen bıçak uyarısı görünsün)
            o["reel_kar"] = etiketler.temel_canli(kod, False)[2]
        except Exception:
            o["reel_kar"] = None
        et = etiketler.tum_etiketler(o, sira.get(kod), dt, None)
        return i, ", ".join(et), " ".join(etiketler.aciklama(t, o) for t in et), o.get("oynaklik")

    with ThreadPoolExecutor(max_workers=8) as h:
        for i, et, ac, oyn in h.map(bir, list(df["kod"].items())):
            df.at[i, "etiket"], df.at[i, "etiket_aciklama"] = et, ac
            if oyn is not None:
                df.at[i, "oynaklik"] = oyn
    return df


@st.cache_data(ttl=3600, show_spinner=False)
def kriter_listesi() -> tuple[str | None, list[dict]]:
    """Son tam BIST taramasında kriterlerimize uyan hisseler (skor ≥ uygun eşiği).

    Kaynak: haftalık taramanın dondurduğu data/takip/liste_<tarih>.csv (en yenisi). Spekülatif / tedbirli
    hisseler taramanın ön filtresinde zaten elenir. Dönüş: (GG.AA.YYYY, [{kod, skor, bolum}]).
    """
    from src import canli_takip

    try:
        listeler = canli_takip.listeler()
    except Exception:
        return None, []
    if not listeler:
        return None, []
    tarih = max(listeler)
    df = listeler[tarih]
    esik = sr.ayarlari_oku()["kriter_karari"]["uygun_skor"]
    df = df[pd.to_numeric(df["skor"], errors="coerce") >= esik].sort_values("skor", ascending=False)
    # Düşen bıçaklar listeden çıkarılır ama gizlenmez (12.12.2026, testi geçen tek kural)
    def _ana(kod):
        et = hisse_etiketleri(kod, None)
        return et[0].get("etiket") if et else None
    df, engelli = canli_takip.veri_ayir(df)   # rakamı KAP ile tutmayan ya da boş gelen: düzelene kadar listede yok
    kalan, cikan = canli_takip.bicak_ayir(df, _ana)
    sonuc = [{"kod": str(r["kod"]).upper(), "skor": float(r["skor"]), "bolum": r.get("bolum")}
             for _, r in kalan.iterrows()]
    sonuc += [{"kod": str(r["kod"]).upper(), "skor": float(r["skor"]), "bolum": r.get("bolum"),
               "cikarildi": "düşen bıçak"} for _, r in cikan.iterrows()]
    sonuc += [{"kod": k, "skor": None, "bolum": None, "cikarildi": "rakamı doğrulanamadı"} for k in engelli]
    return tarih.strftime("%d.%m.%Y"), sonuc


def takip_listesi() -> list[str]:
    """Takip listesi: son tüm BIST taramasında kriterlere uyan, düşen bıçak olmayan hisseler (kayıt yoksa boş)."""
    _, uyanlar = kriter_listesi()
    return [u["kod"] for u in uyanlar if not u.get("cikarildi")]


# ---------------------------------------------------------------- görünüm parçaları

def kart(sinif: str, baslik: str, metin: str) -> None:
    baslik = re.sub(r"^[🟢🟡🔴⚪✅❌⛔❔]\s*", "", baslik)   # durum rengi kartın sol çizgisinde, ayrıca işaret yok
    st.markdown(f'<div class="kart {sinif}"><h3>{baslik}</h3><p>{metin}</p></div>', unsafe_allow_html=True)


def bolum(baslik: str, ek: str = "") -> None:
    """Sayfadaki düz bölüm başlığı (mavi). ek: yanında gri kısa bilgi. İçerik altında açık durur."""
    st.markdown(f"<div class='bolum' role='heading' aria-level='2'>{baslik}"
                + (f"<small>{ek}</small>" if ek else "") + "</div>", unsafe_allow_html=True)


def alt_baslik(baslik: str) -> None:
    st.markdown(f"<div class='altbaslik' role='heading' aria-level='3'>{baslik}</div>", unsafe_allow_html=True)


def fark_metni(v, basamak: int = 1) -> str:
    """Oran -> '+%1,2' / '−%0,4': artı ve eksi işareti her zaman yazar (renk tek başına anlam taşımaz)."""
    if not isinstance(v, (int, float)) or pd.isna(v):
        return "–"
    d = round(v * 100, basamak)
    return ("+" if d > 0 else "−" if d < 0 else "") + "%" + _sayi_tr(abs(d), basamak)


def fark_html(v, basamak: int = 1, ters: bool = False) -> str:
    """Artış yeşil, düşüş kırmızı. ters: artışın kötü olduğu kalem (borç)."""
    metin = fark_metni(v, basamak)
    yon = {"+": 1, "−": -1}.get(metin[0], 0) * (-1 if ters else 1)
    return f"<span class='{ {1: 'artis', -1: 'dusus'}.get(yon, 'sonuk') }'>{metin}</span>"


def tablo(satirlar: list, basliklar: list[str] | None = None, sinif: str = "") -> None:
    """Hizalı küçük tablo: ilk sütun solda, rakamlar sağda. Hücreler hazır HTML'dir (dış metin çağıranda kaçırılır)."""
    if not satirlar:
        return
    bas = "" if not basliklar else "<thead><tr>" + "".join(f"<th>{b}</th>" for b in basliklar) + "</tr></thead>"
    govde = "".join("<tr>" + "".join(f"<td>{h}</td>" for h in s) + "</tr>" for s in satirlar)
    st.markdown(f"<table class='tb {sinif}'>{bas}<tbody>{govde}</tbody></table>", unsafe_allow_html=True)


def eksi(metin: str) -> str:
    """Hesap modüllerinden gelen metinde rakamın önündeki kısa çizgi gerçek eksi olur: '-%4,8' -> '−%4,8'."""
    return re.sub(r"(?<![\w%.,-])-(?=%?\d)", "−", metin or "")


def _md_fark(v) -> str:
    m = fark_metni(v)
    return f":green[{m}]" if m[0] == "+" else f":red[{m}]" if m[0] == "−" else f":gray[{m}]"


def hisse_satirlari(anahtar: str, satirlar: list[dict], gun: str = "Bugün") -> None:
    """Hisse tablosu: Hisse, Fiyat, Bugün, Puan. Satıra dokununca hissenin sayfası açılır.
    satirlar: [{kod, fiyat, degisim, puan}]; bilinmeyen değer '–' görünür."""
    st.markdown(f"<div class='hisse-tablo-baslik'><span>Hisse</span><span>Fiyat</span><span>{gun}</span>"
                "<span>Puan</span></div>", unsafe_allow_html=True)
    with st.container(key=f"hissetablo_{anahtar}"):
        for x in satirlar:
            kod = str(x["kod"])
            st.button(f"**{kod}** **{_sayi_tr(x.get('fiyat'))}** {_md_fark(x.get('degisim'))} "
                      f"**{_sayi_tr(x.get('puan'), 1)}**", key=f"satir_dugme_{anahtar}_{kod}",
                      use_container_width=True, on_click=hisseye_git, args=(kod,))


def _aciklama(baslik: str, *metinler: str) -> None:
    """Uzun 'nasıl hesaplandı' açıklaması: sayfada yalnız başlığı durur."""
    with st.expander(baslik):
        for m in metinler:
            if m:
                st.markdown(m)


PUAN_NOTU = {"uygun": "kriterlere uyuyor", "sinirda": "sınırda", "uygun_degil": "kriterlere uymuyor",
             "elendi": "ön filtrede elendi", "veri_yok": "veri yetersiz"}


def hisse_basligi(kod: str, ad: str | None, fiyat, degisim, sektor: str | None, anahtar: str = "hisse_serit") -> None:
    """Hisse sayfasının üst şeridi: kod, fiyat ve günlük değişim (kaydırınca üstte kalır); altında ad ve sektör."""
    import html as _h
    fiyat_html = (f'<span class="fiyat">{_sayi_tr(fiyat, 2)} <span class="birim">TL</span></span> '
                  f'{fark_html(degisim) if degisim is not None else ""}') if fiyat else ""
    alt = " · ".join(x for x in [ad if ad and ad.strip().upper() != kod.upper() else "",
                                  sektor or "Sektör bulunamadı"] if x)
    with st.container(key=anahtar):
        st.markdown(f'<style>.st-key-{anahtar} {{background: var(--zemin);}}</style>'
                    f'<div class="hisse-baslik"><span class="kod">{kod}</span><span class="sag">{fiyat_html}</span></div>',
                    unsafe_allow_html=True)
    st.markdown(f'<div class="hisse-alt">{_h.escape(alt)}</div>', unsafe_allow_html=True)


NOKTA_SINIF = {"iyi": "iyi", "olumlu": "iyi", "orta": "orta", "zayif": "zayif", "olumsuz": "zayif"}


def _nokta(durum: str | None) -> str:
    """Durum noktası (yeşil, sarı, kırmızı; bilgi gri). Renk körlüğü için adı da yazar (title)."""
    sinif = NOKTA_SINIF.get(durum or "", "")
    return f'<i class="nokta {sinif}" title="{ {"iyi": "iyi", "orta": "orta", "zayif": "zayıf"}.get(sinif, "bilgi") }"></i>'


def maddeler(liste: list[sr.Madde]) -> None:
    html = "".join(
        f'<div class="madde">{_nokta(m.durum)}<b>{m.baslik}</b><br>{m.metin}</div>' for m in liste
    )
    st.markdown(html, unsafe_allow_html=True)


def _fmt(v, basamak=2):
    return "–" if v is None or (isinstance(v, float) and pd.isna(v)) else f"{v:.{basamak}f}".replace(".", ",")


def sektor_bicimi(t: pd.DataFrame, bicim: dict, vurgula):
    """Özkaynağı eksi satırda PD/DD ve ROE sayı yerine "özkaynak eksi" (NETAS −20,17 ve %31 görünüyordu, 28.12.2026)."""
    s = t.style.apply(vurgula, axis=1).format(bicim, na_rep="–")
    eksi = t.index[pd.to_numeric(t["PD/DD"], errors="coerce") <= 0] if "PD/DD" in t else []
    kolon = [c for c in ("PD/DD", "ROE %") if c in t]
    return s.format(lambda v: sr.EKSI_HUCRE, subset=pd.IndexSlice[list(eksi), kolon]) if len(eksi) else s


def sektor_tablosu_goster(r: sr.Rapor) -> None:
    if r.sektor_tablosu.empty:
        st.info("Sektör tablosu alınamadı.")
        return
    t = sr.sirket_adi_doldur(r.sektor_tablosu, sirket_adlari)   # boş "Şirket" sütunu (13.12.2026); liste yalnız gerekirse
    t.index.name = "Hisse"
    t = t.rename(columns={"name": "Şirket", "fk": "F/K", "pddd": "PD/DD", "fd_favok": "FD/FAVÖK",
                          "roe": "ROE %", "piyasa_degeri": "Piy. değ. (mn TL)", "temettu": "Temettü %"})
    sutunlar = [c for c in ["F/K", "PD/DD", "FD/FAVÖK", "ROE %", "Temettü %", "Piy. değ. (mn TL)", "Şirket"] if c in t]
    t = t[sutunlar]
    medyan = {c: v for c, v in zip(["F/K", "PD/DD", "FD/FAVÖK", "ROE %", "Piy. değ. (mn TL)", "Temettü %"],
                                    [r.medyanlar.get(k) for k in ("fk", "pddd", "fd_favok", "roe", "piyasa_degeri", "temettu")])}
    t.loc["SEKTÖR ORT."] = [medyan.get(c) if c != "Şirket" else "medyan" for c in sutunlar]

    def vurgula(satir):
        if satir.name == r.kod:
            return ["background-color: rgba(59,130,246,.25); font-weight: 600"] * len(satir)
        if satir.name == "SEKTÖR ORT.":
            return ["font-style: italic; background-color: rgba(148,163,184,.18)"] * len(satir)
        return [""] * len(satir)

    bicim = {c: "{:,.2f}" for c in sutunlar if c not in ("Şirket", "Piy. değ. (mn TL)")}
    if "F/K" in bicim:   # zarar eden şirkette negatif F/K yerine "Zararda"
        bicim["F/K"] = lambda v: "–" if pd.isna(v) else ("Zararda" if v <= 0 else f"{v:,.2f}")
    bicim["Piy. değ. (mn TL)"] = "{:,.0f}"
    st.dataframe(sektor_bicimi(t, bicim, vurgula), use_container_width=True)


def bilanco_rakamlari(b: dict) -> None:
    if not b:
        return
    satirlar = [
        ("Toplam varlık", b.get("toplam_varlik")), ("Özkaynak", b.get("ozkaynak")),
        ("Finansal borç", b.get("finansal_borc")), ("Nakit", b.get("nakit")), ("Net borç", b.get("net_borc")),
        ("Son yıl satış", b.get("satis")), ("Son yıl net kâr", b.get("net_kar")),
    ]
    df = pd.DataFrame([(a, sr._tl(v)) for a, v in satirlar if v is not None], columns=["Kalem", "Tutar"])
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.caption(f"Bilanço dönemi: {b.get('donem') or '–'}. Gelir tablosu yılı: {b.get('yil') or '–'}.")


# ---------------------------------------------------------------- sekmeler

# Yedi sayfa (22.12.2026, Mustafa "iç içe olmuş, çok saklamışsın"; Emtia ayrıca "gene bir ekranda olsa iyiydi"): içerik açık durur, düz başlıklar altında kaydırılarak
# okunur; her bilginin tek yeri vardır (liste MIMARI.md > Arayüz). Yalnız Diğer'de parça seçimi var (`alt_sayfa`).
SAYFALAR = ["Bugün", "Hisse", "Listeler", "Piyasa", "Emtia", "Fonlar", "Diğer"]


DIGER = {"raporlar": "Raporlar", "haberler": "Haberler", "sektor": "Sektörler", "bildirimler": "Bildirimler",
         "kor": "Kör bilanço", "veri": "Veri sağlığı", "yardim": "Yardım"}


TASINAN = {"takip": "Listeler", "sepet": "Bugün", "dayananlar": "Listeler", "hareketler": "Listeler",
           "tarama": "Listeler", "piyasa": "Piyasa", "emtia": "Emtia", "fonlar": "Fonlar"}


def sayfaya_git(sayfa: str, alt: str | None = None) -> None:
    """Düğme geri çağrısı: sayfayı (Diğer'de ayrıca parçasını) açar."""
    st.session_state["sayfa"] = sayfa
    st.session_state["alt_sayfa"] = alt if sayfa == "Diğer" and alt in DIGER else None


def alta_git(alt: str) -> None:
    sayfaya_git("Diğer" if alt in DIGER else TASINAN.get(alt, SAYFALAR[0]), alt)


def _menu_degisti() -> None:
    """Açık sayfanın düğmesine yeniden dokunmak seçimi boşaltır; o zaman aynı sayfada kalınır."""
    if not st.session_state.get("sayfa"):
        st.session_state["sayfa"] = st.session_state.get("_son_sayfa") or SAYFALAR[0]


def _hisse_fiyatlari() -> tuple[dict, dict, str]:
    """(fiyat, günlük değişim, sütun başlığı): bütün hisseler tek istekle. Son işlem günü bugün değilse başlık o gündür."""
    df, _ = gun_hareketleri_verisi()
    if df is None or df.empty:
        return {}, {}, "Bugün"
    gun = max((g for g in df["gun"] if g is not None and not pd.isna(g)), default=None) if "gun" in df else None
    baslik = "Bugün" if gun is None or gun == datetime.now(TR_SAAT).date() else f"{gun:%d.%m}"
    return df["fiyat"].to_dict(), df["degisim"].to_dict(), baslik


def satir_dugmesi(baslik: str, sag: str = "", anahtar: str = "", **dugme) -> bool:
    """Tam genişlikte satır: başlık solda, kısa bilgi sağda (gri), ok en sağda. Görünüm `.st-key-satir_*` stilinde."""
    with st.container(key=f"satir_{anahtar}"):
        return st.button(f"{baslik} :gray[{sag}]" if sag else baslik, key=f"satir_dugme_{anahtar}",
                         use_container_width=True, **dugme)


def hisseye_git(kod: str) -> None:
    """Başka bir sayfadan tek hisse raporuna geçer (düğme geri çağrısı)."""
    if st.session_state.get("sorgu_kodu") != kod:
        st.session_state["hisse_acik"] = None   # yeni hisse sade üst ekranla açılsın
    st.session_state["sorgu_kodu"] = kod
    sayfaya_git(SAYFALAR[1])
    # Kutuda eski bir hisse adı kalıp raporla çelişmesin
    st.session_state["hisse_secim"] = None
    st.session_state.pop("arama_secenekleri", None)


def _kutudan_ara() -> None:
    """Kutudaki seçimi yükler ve kutuyu boşaltır: aynı hisse yeniden seçilince de çalışır."""
    secim = st.session_state.get("hisse_secim")
    if not secim:
        return
    if " · " in secim:
        hisseye_git(_secimden_kod(secim))
    else:
        st.session_state["aranan"] = secim
        st.session_state["hisse_secim"] = None


def rapor_dugmesi(kod: str, anahtar: str) -> None:
    st.button(f"{kod} raporunu aç", key=anahtar, on_click=hisseye_git, args=(kod,), use_container_width=True)


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def sirket_ara(sorgu: str) -> pd.DataFrame:
    import borsapy as bp

    return bp.search_companies(sorgu).head(8)


def aramayi_coz(sorgu: str) -> tuple[str | None, pd.DataFrame]:
    """Kod veya şirket adı → (kesin kod ya da None, seçenekler)."""
    q = sorgu.strip()
    kod_gibi = re.fullmatch(r"[A-Za-z0-9]{3,6}", q) is not None
    try:
        sonuc = sirket_ara(q)
    except Exception:
        sonuc = pd.DataFrame(columns=["ticker", "name"])
    if not sonuc.empty:   # işlem görmeyenler (ör. ADBNK) seçenek olmasın; kesin kod yazılırsa sayfa nedenini söyler
        sonuc = sonuc[~sonuc["ticker"].astype(str).map(islem_gormeyen)].reset_index(drop=True)
    if not sonuc.empty and q.upper() in set(sonuc["ticker"].astype(str).str.upper()):
        return q.upper(), sonuc
    if kod_gibi and sonuc.empty:
        return q.upper(), sonuc
    if len(sonuc) == 1:
        return str(sonuc["ticker"].iloc[0]).upper(), sonuc
    return None, sonuc


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def sirket_ciftleri() -> list[tuple[str, str]]:
    """(kod, şirket adı) KAP listesi: hazır pakette varsa oradan (ilk açılış beklemesin)."""
    hazir = hazir_kayit("ortak_sirketler")
    if hazir is not None and hazir[0]:
        return list(hazir[0])
    import borsapy as bp

    df = bp.companies()
    return [(str(r["ticker"]).strip().upper(), str(r.get("name") or "").strip()) for _, r in df.iterrows()]


def islem_goren_kodlar() -> set[str]:
    """Borsada işlem gören kodlar: tüm BIST tarama ekranı (evren) + endeks üyeleri (BIST Tüm dahil). Alınamazsa boş küme."""
    try:
        ev = evren()
        kodlar = {str(k).upper() for k in ev.index} if ev is not None else set()
    except Exception:
        kodlar = set()
    if not kodlar:  # evren yoksa endeks üyeleri tek başına eksik kalır: hiç süzme yapılmasın
        return set()
    from src import hazir_veri as hv

    for e in hv.ENDEKSLER:
        k = hazir_kayit(f"ortak_endeks_{e}")
        if k is not None and k[0]:
            uyeler = k[0]
        else:  # pakette yoksa (ör. yeni eklenen XUTUM) canlı al; günde bir kez (hisse_listesi önbelleği)
            try:
                from src import evren as ev_mod
                uyeler = ev_mod.endeks_uyeleri(e)
            except Exception:
                uyeler = ()
        kodlar |= {str(x).upper() for x in uyeler}
    return kodlar


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def islem_goren_kume() -> frozenset:
    return frozenset(islem_goren_kodlar())


def islem_gormeyen(kod: str) -> bool:
    """Borsada işlem görmeyen kod (ör. ADBNK): sayfası fiyat/teknik veri bulamayıp "invalid symbol" hatası veriyordu.
    Küme alınamazsa False (engelleme yok)."""
    try:
        from src import hazir_veri as hv
        return hv.islem_gormuyor(kod, islem_goren_kume())
    except Exception:
        return False


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def hisse_listesi() -> list[str]:
    """Borsada işlem gören BIST şirketleri, 'KOD · Şirket Adı' biçiminde (KAP listesi). Alınamazsa takip listesi.

    KAP listesindeki işlem görmeyen şirketler (ör. yalnız tahvil ihraç edenler) aramada çıkmaz: fiyat ve
    teknik veri olmadığı için sayfaları hata veriyordu."""
    try:
        from src import hazir_veri as hv

        ciftler, _ = hv.islem_gorenleri_suz(sirket_ciftleri(), islem_goren_kodlar())
        etiketler = []
        for kod, ad in ciftler:
            # KAP adları büyük harf ve çoğunlukla Türkçe karaktersiz; hem Türkçe hem sade yazımla bulunsun
            sade = sr.normalize_metin(ad)
            etiket = f"{kod} · {ad.title()}"
            if sade and sade.lower() not in etiket.lower():
                etiket += f" ({sade})"
            etiketler.append(etiket)
        if etiketler:
            return sorted(set(etiketler))
    except Exception:
        pass
    return takip_listesi()


def _secimden_kod(secim: str) -> str:
    return secim.split(" · ", 1)[0].strip()


@st.cache_data(ttl=900, show_spinner=False)  # fiyata bağlı: seans içinde 15 dk'dan eski kalmasın
def seviye_analizi(kod: str) -> dict | None:
    try:
        from src import seviyeler
    except ImportError:
        return None
    return seviyeler.analiz(kod)


@st.cache_data(ttl=3600, show_spinner=False)
def sektor_ozeti(kod: str) -> dict | None:
    try:
        from src import sektor_durumu
    except ImportError:
        return None
    return sektor_durumu.ozet(kod)


ALIM_CEVABI = {
    "Alım bölgesi": "✅ Evet: yükselen trendde ve desteğe yakın.",
    "Trend yukarı (desteğe uzak)": "🟡 Henüz değil: trend yukarı ama fiyat desteğin epey üstünde.",
    "Pahalı / uzak": "🔴 Hayır: fiyat ortalamalarının çok üstünde, geri çekilme beklenebilir.",
    "Trend aşağı": "🔴 Hayır: düşüş trendi sürüyor.",
    "Kararsız": "⚪ Net değil: fiyat ortalamaların arasında, belirgin trend yok.",
}


def piyasa_rejimi_bilgisi() -> str | None:
    """BIST 100 40 haftalık ortalamanın üstünde mi (yukselis / dusus / bilinmiyor).
    Piyasa ve faiz sayfasındaki işaretle aynı kaynak (piyasa_kapisi): iki ekran farklı sayı göstermesin."""
    try:
        return piyasa_kapisi().get("rejim")
    except Exception:
        return None


def rsi_etiketi(rsi) -> tuple[str, str, str] | None:
    """Haftalık RSI için (kart sınıfı, başlık, açıklama). Yalnızca bilgi; puanı etkilemez."""
    if not isinstance(rsi, (int, float)) or pd.isna(rsi):
        return None
    deger = f"Haftalık RSI {rsi:.0f}".replace(".", ",")
    if rsi >= 70:
        return "uygun_degil", f"🔴 Aşırı ısınmış ({deger})", "Fiyat kısa sürede çok yükseldi; geri çekilme olabilir. Yeni alım için acele etmeyin."
    if rsi <= 30:
        return "uygun", f"🟢 Aşırı satım bölgesinde ({deger})", "Düşüş yorulmuş olabilir; ama dönüş işareti gelmeden alım için acele etmeyin."
    if rsi <= 35:
        return "sinirda", f"🟡 Aşırı satıma yakın ({deger})", "Satış baskısı yüksek; 30'un altına inerse aşırı satım bölgesine girer."
    return "veri_yok", f"⚪ Nötr ({deger})", "Ne aşırı ısınmış ne aşırı satılmış."


def _emojisiz(m: str) -> str:
    return re.sub(r"[🟢🟡🔴⚪✅❌⛔❔]\s*", "", m or "")


def periyot_notu(d: dict) -> str:
    """Göstergelerin hangi periyottan ve hangi tarihten geldiğini tek satırda söyler (tek 40h ort. kaynağı)."""
    t = d.get("veri_tarihi")
    tarih = f" · son kapanış {t:%d.%m.%Y}" if t is not None and hasattr(t, "strftime") else ""
    ort = d.get("ort40h")
    rsi = d.get("rsi_haftalik")
    parca = [f"40 haftalık ort. {_fmt(ort)}" if ort is not None else None,
             f"haftalık RSI {rsi:.0f}" if isinstance(rsi, (int, float)) and not pd.isna(rsi) else None]
    return ("Haftalık göstergeler (6-12 ay vade kuralı): " + " · ".join(p for p in parca if p)
            + " (40 haftalık basit ortalama, Cuma kapanışlı haftalık mumlar" + tarih + "). "
            "Teknik'teki günlük osilatörler ve fiyat grafiğinin dönem düğmeleri bu kurala girmez.")


def seviye_bolumu(kod: str) -> None:
    """Hisse > Fiyat ve seviyeler: destek, direnç ve ortalamalar tek merdivende (yüksekten düşüğe), altında alım
    bölgesi, giriş koşulu ve haftalık RSI. Hesap src/seviyeler.py; yalnız bilgi."""
    try:
        d = seviye_analizi(kod)
    except Exception as e:
        st.caption(f"Seviyeler hesaplanamadı: {e}")
        return
    if not d:
        st.caption("Destek ve direnç hesabı alınamadı.")
        return
    fiyat = d.get("fiyat")
    satirlar = [("Direnç", x.get("seviye")) for x in (d.get("direncler") or [])]
    satirlar += [("Destek", x.get("seviye")) for x in (d.get("destekler") or [])]
    satirlar += [("40 haftalık ortalama", d.get("ort40h")), ("200 günlük ortalama", d.get("ort200g")),
                 ("50 günlük ortalama", d.get("ort50g")), ("Şu an", fiyat)]
    html = []
    for ad, v in sorted((x for x in satirlar if x[1]), key=lambda x: -x[1]):
        if ad == "Şu an":
            html.append([f"<b>{ad}</b>", f"<b>{_sayi_tr(v)}</b>", ""])
        else:
            html.append([ad, f"<b>{_sayi_tr(v)}</b>", fark_metni(v / fiyat - 1, 0) if fiyat else "–"])
    tablo(html, ["Seviye", "TL", "Fiyata uzaklık"])
    from src import seviyeler

    bolge = d.get("bolge") or "Kararsız"
    try:
        g = seviyeler.giris_zamani(d, piyasa_rejimi_bilgisi())
    except Exception:
        g = None
    ozet = [["Alım bölgesi mi?", _emojisiz(ALIM_CEVABI.get(bolge, bolge))]]
    if g:
        ozet.append(["Giriş zamanı", _emojisiz(g["baslik"])
                     + (f". Bölge {_sayi_tr(g['giris_alt'])} ile {_sayi_tr(g['giris_ust'])} TL" if g.get("giris_alt") else "")])
    rsi = rsi_etiketi(d.get("rsi_haftalik"))
    if rsi:
        ozet.append(["Haftalık RSI", f"{d['rsi_haftalik']:.0f}, " + _emojisiz(rsi[1]).split(" (")[0].lower()])
    st.markdown("<div style='height:.5rem'></div>", unsafe_allow_html=True)
    tablo(ozet, sinif="yazi")
    try:
        yorum = seviyeler.metin(d)
    except Exception:
        yorum = f"**{bolge}.** {d.get('yorum') or ''}"
    _aciklama("Seviyeler nasıl hesaplanıyor", yorum, f"**{_emojisiz(g['baslik'])}.** {g['aciklama']}" if g else "",
              rsi[2] if rsi else "", periyot_notu(d),
              "Seviyeler geçmiş fiyat hareketlerinden hesaplanır, kesin değildir. Günlük osilatör sayımı bu kurala girmez.")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def kurum_raporlari(kod: str) -> dict | None:
    try:
        from src import kurum_raporlari as kr
    except ImportError:
        return None
    return kr.liste(kod)


FIYAT_ONBELLEK_DK = 15  # günlük fiyat dosyası en çok 15 dk eski kalır (seans içi değişim güncel olsun)


@st.cache_data(ttl=900, show_spinner=False)
def fiyat_gecmisi_1y(kod: str) -> pd.DataFrame | None:
    from src import veri
    veri.onbellek_tazele(kod, "1y", FIYAT_ONBELLEK_DK)
    df = veri.fiyat_gecmisi(kod, "1y")
    return df if isinstance(df, pd.DataFrame) and not df.empty else None


@st.cache_data(ttl=900, show_spinner=False)
def fiyat_gecmisi_2y(kod: str) -> pd.DataFrame | None:
    """Fiyat grafiği için 2 yıl: son 1 yılın her gününde 200 günlük ortalama hesaplanabilsin."""
    from src import veri
    veri.onbellek_tazele(kod, "2y", FIYAT_ONBELLEK_DK)
    df = veri.fiyat_gecmisi(kod, "2y")
    return df if isinstance(df, pd.DataFrame) and not df.empty else None


@st.cache_data(ttl=900, show_spinner=False)
def gercek_fiyat_gecmisi(kod: str, yil: int = 1) -> pd.DataFrame | None:
    """O günlerde gerçekten işlem gören TL fiyat (grafikler ve geçmiş piyasa değeri). Puanın ve teknik ölçülerin okuduğu seri
    büyük temettü düşüşünü zarar saymamak için siler; burada düşüş yerindedir."""
    from src import veri
    df = fiyat_gecmisi_2y(kod) if yil == 2 else fiyat_gecmisi_1y(kod)
    return None if df is None else veri.gercek_fiyat(df)


def buyuk_temettu_notu(ham: pd.DataFrame | None, bas) -> str:
    """Grafikteki büyük temettü düşüşünün tek cümlelik açıklaması; `bas`tan sonra yoksa boş."""
    tem = [(pd.Timestamp(g), c) for g, c in (getattr(ham, "attrs", {}).get("gercek_temettu") or []) if pd.Timestamp(g) >= pd.Timestamp(bas)]
    if not tem:
        return ""
    return (" ".join(f"{g:%d.%m.%Y}: o günkü düşüşün %{(1 - c) * 100:.0f} kadarı ödenen büyük temettüdür." for g, c in tem)
            + " Bu kısım zarar değildir; puan, ortalamalar, destek ve dirençler onu saymaz.")


ORT200_GUN = 200


def yillik_fiyat_serisi(df: pd.DataFrame | None) -> pd.DataFrame | None:
    """Son 1 yılın kapanışı ve 200 günlük ortalaması (tarih, fiyat, ort200). Veri yoksa None;
    ortalama için yeterli geçmiş olmayan günlerde ort200 boş kalır."""
    if not isinstance(df, pd.DataFrame) or "Close" not in df:
        return None
    kapanis = pd.to_numeric(df["Close"], errors="coerce").dropna()
    if len(kapanis) < 2:
        return None
    tarih = pd.to_datetime(kapanis.index)
    if getattr(tarih, "tz", None) is not None:
        tarih = tarih.tz_localize(None)
    seri = pd.DataFrame({"tarih": tarih, "fiyat": kapanis.values}).sort_values("tarih")
    # Büyük temettü: ortalama, temettü düşüşünü zarar saymayan seriden alınır ve her günün kendi fiyat düzeyine çevrilir
    kat = pd.Series(1.0, index=seri.index)
    for g, c in df.attrs.get("gercek_temettu") or []:
        kat[seri["tarih"] < pd.Timestamp(g)] /= c
    seri["ort200"] = (seri["fiyat"] / kat).rolling(ORT200_GUN, min_periods=ORT200_GUN).mean() * kat
    seri = seri[seri["tarih"] > seri["tarih"].iloc[-1] - pd.DateOffset(years=1)]
    return seri.reset_index(drop=True) if len(seri) >= 2 else None


HACIM_ORT_GUN = 20
HACIM_GRAFIK_AY = 3  # telefonda çubuklar ayırt edilsin diye son 3 ay (13.12.2026)
# Son gün hacmi / 20 günlük ortalama sınıfları (yalnız okuma kolaylığı, test edilmiş eşik değil)
HACIM_SEVIYE = ((0.7, "düşük"), (1.5, "normal"), (2.0, "yüksek"), (float("inf"), "çok yüksek"))
HACIM_TREND_ESIK = 0.20  # son 3 ay ortalaması önceki 3 aya göre ±%20 dışındaysa artıyor / azalıyor


def _hacim_tablosu(df: pd.DataFrame | None) -> pd.DataFrame | None:
    """Tarih sıralı günlük hacim, kapanış, 20 günlük ortalama ve günün yönü. Veri yoksa None."""
    if not isinstance(df, pd.DataFrame) or "Volume" not in df or "Close" not in df:
        return None
    t = pd.DataFrame({"hacim": pd.to_numeric(df["Volume"], errors="coerce"),
                      "kapanis": pd.to_numeric(df["Close"], errors="coerce")}).dropna()
    if len(t) < 2 or float(t["hacim"].sum()) <= 0:
        return None
    tarih = pd.to_datetime(t.index)
    if getattr(tarih, "tz", None) is not None:
        tarih = tarih.tz_localize(None)
    seri = pd.DataFrame({"tarih": tarih, "hacim": t["hacim"].values, "kapanis": t["kapanis"].values}).sort_values("tarih")
    seri["ort20"] = seri["hacim"].rolling(HACIM_ORT_GUN, min_periods=HACIM_ORT_GUN).mean()
    seri["yon"] = (seri["kapanis"].diff() >= 0).map({True: "Yükseliş", False: "Düşüş"})
    return seri.iloc[1:].reset_index(drop=True)


def hacim_serisi(df: pd.DataFrame | None, ay: int = HACIM_GRAFIK_AY) -> pd.DataFrame | None:
    """Son `ay` ayın günlük hacmi, 20 günlük ortalaması (öncesindeki günlerle hesaplanır) ve günün yönü
    (kapanış önceki günden yüksekse 'Yükseliş'). Yalnız bilgi; hacim sinyali testten geçmedi, puana girmez."""
    seri = _hacim_tablosu(df)
    if seri is None:
        return None
    seri = seri[seri["tarih"] > seri["tarih"].iloc[-1] - pd.DateOffset(months=ay)]
    return seri.drop(columns="kapanis").reset_index(drop=True) if len(seri) >= 2 else None


def hacim_yorumu(df: pd.DataFrame | None) -> str | None:
    """Tek satır: son gün hacmi 20 günlük ortalamanın kaç katı ve hangi sınıfta; son 3 ayın ortalaması önceki 3 aya
    göre artıyor / azalıyor / yatay. Yalnız bilgi, puana girmez."""
    seri = _hacim_tablosu(df)
    if seri is None or pd.isna(seri["ort20"].iloc[-1]) or seri["ort20"].iloc[-1] <= 0:
        return None
    kat = float(seri["hacim"].iloc[-1] / seri["ort20"].iloc[-1])
    seviye = next(ad for ust, ad in HACIM_SEVIYE if kat < ust)
    cumle = f"Son gün hacmi ortalamanın {kat:.1f} katı: {seviye}.".replace(".", ",", 1)
    son = seri["tarih"].iloc[-1]
    s3 = seri.loc[seri["tarih"] > son - pd.DateOffset(months=HACIM_GRAFIK_AY), "hacim"]
    o3 = seri.loc[(seri["tarih"] <= son - pd.DateOffset(months=HACIM_GRAFIK_AY))
                  & (seri["tarih"] > son - pd.DateOffset(months=2 * HACIM_GRAFIK_AY)), "hacim"]
    if len(s3) >= 20 and len(o3) >= 20 and o3.mean() > 0:
        degisim = s3.mean() / o3.mean() - 1
        yuzde = f"%{abs(degisim) * 100:.0f}"
        if degisim >= HACIM_TREND_ESIK:
            cumle += f" Son 3 ayda hacim artıyor (önceki 3 aya göre {yuzde} fazla)."
        elif degisim <= -HACIM_TREND_ESIK:
            cumle += f" Son 3 ayda hacim azalıyor (önceki 3 aya göre {yuzde} az)."
        else:
            cumle += " Son 3 ayda hacim önceki 3 ayla aynı düzeyde."
    return cumle


def _hacim_yazisi(v) -> str:
    v = float(v)
    for bolen, ek in ((1e9, " mr"), (1e6, " mn"), (1e3, " bin")):
        if abs(v) >= bolen:
            return f"{v / bolen:.1f}{ek}".replace(".", ",")
    return f"{v:.0f}"


def hacim_ust_sinir(seri: pd.DataFrame) -> float:
    """Grafik tavanı: birkaç dev hacim günü diğer çubukları ezmesin diye %95'lik dilim (ve 20g ortalamanın tepesi)
    biraz üstü; bunu aşan günler tavanda kesilir."""
    o = seri["ort20"].max()
    ust = max(float(seri["hacim"].quantile(0.95)), 0.0 if pd.isna(o) else float(o))
    return ust * 1.1 if ust > 0 else float(seri["hacim"].max()) or 1.0


def hacim_grafigi(df: pd.DataFrame | None) -> None:
    """Fiyat grafiğinin altında son 3 ayın günlük hacim çubukları (yükseliş günü yeşil, düşüş günü kırmızı),
    20 günlük ortalama ve tek satırlık yorum. Telefonda okunsun diye (13.12.2026): lejant yok (renkler yazıda),
    yükseklik büyük, tavan %95'lik dilimde."""
    try:
        seri = hacim_serisi(df)
        yorum = hacim_yorumu(df)
    except Exception as e:
        print(f"[uyari] hacim_grafigi: {type(e).__name__}: {e}", file=sys.stderr)
        seri, yorum = None, None
    if seri is None:
        return
    import altair as alt

    tavan = hacim_ust_sinir(seri)
    kesik = int((seri["hacim"] > tavan).sum())
    x = alt.X("tarih:T", title=None, axis=alt.Axis(format="%d.%m", labelOverlap=True, tickCount=4))
    olcek = alt.Scale(domain=[0, tavan], nice=False, clamp=True)
    y = alt.Y("hacim:Q", title=None, scale=olcek,
              axis=alt.Axis(labelExpr="datum.value >= 1e9 ? format(datum.value/1e9, '.1f') + ' mr' "
                                      ": datum.value >= 1e6 ? format(datum.value/1e6, '.1~f') + ' mn' "
                                      ": datum.value >= 1e3 ? format(datum.value/1e3, '.0f') + ' bin' "
                                      ": format(datum.value, '.0f')", tickCount=3, labelPadding=4))
    cubuk = alt.Chart(seri).mark_bar(opacity=0.85, clip=True).encode(
        x=x, y=y, color=alt.Color("yon:N", legend=None,
                                  scale=alt.Scale(domain=["Yükseliş", "Düşüş"], range=["#16a34a", "#dc2626"])))
    ort = alt.Chart(seri.dropna(subset=["ort20"])).mark_line(color="#f59e0b", strokeWidth=2, clip=True).encode(
        x=x, y=alt.Y("ort20:Q", scale=olcek))
    v = seri.copy()
    v["etiket"] = [f"{t:%d.%m.%Y} · hacim {_hacim_yazisi(h)}" + (f" (20g ort. {_hacim_yazisi(o)})" if pd.notna(o) else "")
                   for t, h, o in zip(pd.to_datetime(v["tarih"]), v["hacim"], v["ort20"])]
    alt_baslik("Hacim, son 3 ay")
    grafik_goster(alt.layer(cubuk, ort, *dokun_katmanlari(v, x, "tarih")).properties(height=140))
    son = seri.iloc[-1]
    satir = "Yeşil çubuk: fiyatın yükseldiği gün, kırmızı: düştüğü gün; turuncu çizgi 20 günlük ortalama."
    if pd.notna(son["ort20"]) and son["ort20"] > 0:
        satir += (f" Son gün {_hacim_yazisi(son['hacim'])} adet, ortalama {_hacim_yazisi(son['ort20'])}.")
    if kesik:
        satir += f" Ortalamanın çok üstündeki {kesik} gün tepeden kesik gösterilir."
    if yorum:
        st.markdown(yorum)
    st.caption(satir)


def _grafik_yazi_rengi() -> str:
    """Grafik içi yazı rengi: koyu temada açık, açık temada koyu; tema bilinmiyorsa ikisinde de okunan gri."""
    try:
        tema = st.context.theme.type
    except Exception:
        tema = None
    return {"dark": "#e2e8f0", "light": "#334155"}.get(tema, "#8b95a5")


def grafik_goster(grafik) -> None:
    """Bütün Altair grafikleri buradan çizilir. Her işaretin baloncuğu (tooltip) kapatılır: telefonda dokununca açılan
    baloncuk sayfa kaydırılınca ekranda kalıp aşağı geliyordu (13.12.2026). Değer, grafik içi yazıyla gösterilir
    (dokun_katmanlari) ve parmak kalkınca temizlenir."""
    spec = grafik.to_dict()

    def kapat(d):
        if isinstance(d, dict):
            if "mark" in d:
                d["mark"] = {"type": d["mark"]} if isinstance(d["mark"], str) else d["mark"]
                d["mark"]["tooltip"] = None
            enc = d.get("encoding")
            if isinstance(enc, dict):
                enc.pop("tooltip", None)
            for v in d.values():
                kapat(v)
        elif isinstance(d, list):
            for v in d:
                kapat(v)
    kapat(spec)
    spec.setdefault("config", {}).setdefault("mark", {})["tooltip"] = None
    st.vega_lite_chart(spec, use_container_width=True)


def dokun_katmanlari(veri: pd.DataFrame, x, alan: str, y=None, nokta_rengi: str = "#3b82f6") -> list:
    """Dokununca / üzerine gelince en yakın nokta: dikey çizgi, (y verilirse) nokta ve grafiğin sol üstünde
    `veri["etiket"]` yazısı. Baloncuk yerine grafik içi yazı: telefonda baloncuk ekranda kalıyordu; seçim parmak
    kalkınca ya da grafikten çıkınca temizlenir (12.12.2026, tüm grafiklerde ortak)."""
    import altair as alt

    secim = alt.selection_point(nearest=True, on="pointerover, pointermove, pointerdown", fields=[alan], empty=False,
                                clear="pointerout, pointerup, pointercancel, touchend")
    taban = alt.Chart(veri).encode(x=x)
    katmanlar = [taban.mark_rule(opacity=0).add_params(secim),
                 taban.mark_rule(color="#94a3b8").transform_filter(secim)]
    if y is not None:
        katmanlar.append(taban.mark_point(filled=True, size=50, color=nokta_rengi).encode(y=y).transform_filter(secim))
    katmanlar.append(alt.Chart(veri).mark_text(align="left", baseline="top", fontSize=12, fontWeight="bold",
                                               color=_grafik_yazi_rengi(), x=4, y=2)
                     .encode(text="etiket:N").transform_filter(secim))
    return katmanlar


def fiyat_grafigi_bolumu(kod: str) -> pd.DataFrame | None:
    """Hisse sayfasında son 1 yıl fiyat ve 200 günlük ortalama (düşen bıçak kuralının ölçtüğü çizgi). Döner: ham geçmiş
    (hacim grafiği seviyelerin altında çizilir)."""
    ham = None
    try:
        ham = gercek_fiyat_gecmisi(kod, 2)
        seri = yillik_fiyat_serisi(ham)
    except Exception as e:  # veri alınamazsa sayfanın geri kalanı etkilenmesin
        print(f"[uyari] fiyat_grafigi {kod}: {type(e).__name__}: {e}", file=sys.stderr)
        seri = None
    if seri is None:
        st.caption("Bu hissenin fiyat geçmişi şu an alınamadı; grafik gösterilemiyor.")
        return None
    import altair as alt

    uzun = seri.melt(id_vars="tarih", value_vars=["fiyat", "ort200"], var_name="seri", value_name="deger").dropna()
    uzun["seri"] = uzun["seri"].map({"fiyat": "Fiyat", "ort200": "200 günlük ort."})
    alt_s, ust_s = float(uzun["deger"].min()), float(uzun["deger"].max())
    pay = (ust_s - alt_s) * 0.06 or 1
    renk = alt.Color("seri:N", title=None, legend=alt.Legend(orient="bottom"),
                     scale=alt.Scale(domain=["Fiyat", "200 günlük ort."], range=["#3b82f6", "#f59e0b"]))
    x = alt.X("tarih:T", title=None, axis=alt.Axis(format="%m.%Y", labelOverlap=True, tickCount=6))
    y = alt.Y("deger:Q", title=None, scale=alt.Scale(domain=[alt_s - pay, ust_s + pay], nice=False))
    cizgi = alt.Chart(uzun).mark_line().encode(
        x=x, y=y, color=renk,
        strokeDash=alt.condition(alt.datum.seri == "Fiyat", alt.value([1, 0]), alt.value([5, 4])))
    # Dokununca / üzerine gelince en yakın gün: dikey çizgi, nokta ve tarih-fiyat kutusu (12.12.2026)
    fiyat = seri[["tarih", "fiyat", "ort200"]].dropna(subset=["fiyat"]).copy()
    fiyat["etiket"] = [f"{t:%d.%m.%Y} · {_fmt(f)} TL" + (f" (200g ort. {_fmt(o)})" if pd.notna(o) else "")
                       for t, f, o in zip(pd.to_datetime(fiyat["tarih"]), fiyat["fiyat"], fiyat["ort200"])]
    # Yılın en yüksek ve en düşük kapanışı
    uc = pd.concat([fiyat.loc[[fiyat["fiyat"].idxmax()]].assign(ad="En yüksek"),
                    fiyat.loc[[fiyat["fiyat"].idxmin()]].assign(ad="En düşük")])
    uc["yazi"] = [f"{a} {_fmt(v)}" for a, v in zip(uc["ad"], uc["fiyat"])]
    uc_y = alt.Y("fiyat:Q", scale=alt.Scale(domain=[alt_s - pay, ust_s + pay], nice=False))
    yazi_rengi = _grafik_yazi_rengi()
    uc_nokta = alt.Chart(uc).mark_point(filled=True, size=40, color=yazi_rengi).encode(x=x, y=uc_y)
    orta = fiyat["tarih"].iloc[len(fiyat) // 2]
    uc_yazi = [alt.Chart(uc.loc[[i]]).mark_text(fontSize=11, color=yazi_rengi, dy=-10 if r["ad"] == "En yüksek" else 12,
                                                 align="right" if r["tarih"] > orta else "left")
               .encode(x=x, y=uc_y, text="yazi:N") for i, r in uc.iterrows()]
    grafik = alt.layer(cizgi, uc_nokta, *uc_yazi, *dokun_katmanlari(fiyat, x, "tarih", uc_y))
    grafik_goster(grafik.properties(height=260))
    if pd.isna(seri["ort200"].iloc[-1]):
        st.caption("200 günlük ortalama için yeterli fiyat geçmişi yok; yalnız fiyat gösteriliyor.")
    if not_ := buyuk_temettu_notu(ham, seri["tarih"].iloc[0]):
        st.caption(not_)
    return ham


def tahmin_grafigi(fiyatlar: pd.DataFrame, ozet: dict) -> None:
    """Son 1 yıl fiyat + son fiyattan en yüksek / ortalama / en düşük hedefe kesikli çizgiler."""
    import altair as alt

    kapanis = fiyatlar["Close"].dropna()
    if kapanis.empty:
        return
    gecmis = pd.DataFrame({"tarih": pd.to_datetime(kapanis.index).tz_localize(None), "fiyat": kapanis.values})
    son_t, son_f = gecmis["tarih"].iloc[-1], float(gecmis["fiyat"].iloc[-1])
    ileri = son_t + pd.Timedelta(days=120)
    hedefler = [("En yüksek", ozet["en_yuksek"], "#1f9d55"), ("Ortalama", ozet["ort"], "#8a8f98"),
                ("En düşük", ozet["en_dusuk"], "#d64545")]
    cizgiler = pd.DataFrame([{"ad": ad, "tarih": t, "fiyat": f, "renk": renk}
                             for ad, h, renk in hedefler for t, f in ((son_t, son_f), (ileri, h))])
    uclar = pd.DataFrame([{"ad": ad, "tarih": ileri, "fiyat": h, "renk": renk,
                           "etiket": f"{_fmt(h)}"} for ad, h, renk in hedefler])
    degerler = list(gecmis["fiyat"]) + [h for _, h, _ in hedefler]
    alt_s, ust_s = min(degerler), max(degerler)
    pay = (ust_s - alt_s) * 0.08 or 1
    y = alt.Y("fiyat:Q", title=None, scale=alt.Scale(domain=[alt_s - pay, ust_s + pay], nice=False))
    x = alt.X("tarih:T", title=None, axis=alt.Axis(format="%m.%Y", labelOverlap=True))
    taban = alt.Chart(gecmis).mark_line(color="#3b82f6").encode(x=x, y=y)
    kesik = alt.Chart(cizgiler).mark_line(strokeDash=[4, 4]).encode(
        x=x, y=y, detail="ad:N", color=alt.Color("renk:N", scale=None))
    noktalar = alt.Chart(uclar).mark_circle(size=70).encode(x=x, y=y, color=alt.Color("renk:N", scale=None))
    yazilar = alt.Chart(uclar).mark_text(align="left", dx=6, fontSize=11).encode(
        x=x, y=y, text="etiket:N", color=alt.Color("renk:N", scale=None))
    gecmis["etiket"] = [f"{t:%d.%m.%Y} · {_fmt(f)} TL" for t, f in zip(gecmis["tarih"], gecmis["fiyat"])]
    grafik = alt.layer(taban, kesik, noktalar, yazilar, *dokun_katmanlari(gecmis, x, "tarih", y))
    grafik_goster(grafik.properties(height=230))


def _oneri_rozeti(grup: str, metin: str) -> str:
    import html as _h
    renk, zemin = ONERI_RENK.get(grup, ONERI_RENK["–"])
    return (f"<span style='background:{zemin};color:{renk};border-radius:6px;padding:1px 8px;"
            f"font-weight:600;font-size:.85em'>{_h.escape(metin or grup)}</span>")


def kurum_raporlari_bolumu(kod: str, r=None) -> None:
    import html as _h

    bolum("Kurum tahminleri")
    try:
        k = kurum_raporlari(kod)
    except Exception as e:
        st.caption(f"Aracı kurum raporları alınamadı: {e}")
        return
    if k is None:
        return
    raporlar = k.get("raporlar") or []
    fiyatlar = None
    try:
        fiyatlar = gercek_fiyat_gecmisi(kod)
    except Exception:
        pass
    fiyat = float(fiyatlar["Close"].dropna().iloc[-1]) if fiyatlar is not None else None
    o = tahmin_ozeti(raporlar, fiyat)
    if not o["n"]:
        from src.sirket_kutusu import kurum_satiri
        st.caption("Bu hisse için kurum hedef fiyatı bulunamadı. " + (kurum_satiri(r.metrik) if r is not None else ""))
        rapor_linkleri(raporlar)
    else:
        pot = (o["ort"] / fiyat - 1) if fiyat else None
        satir = [["Ortalama hedef", f"<b>{_fmt(o['ort'])}</b>", fark_html(pot, 0)]]
        for ad, c in (("En yüksek", "en_yuksek"), ("En düşük", "en_dusuk")):
            satir.append([ad, f"<b>{_fmt(o[c])}</b>", fark_html(o[c] / fiyat - 1, 0) if fiyat else "–"])
        tablo(satir, [f"{o['n']} kurum: {o['sayac']['AL']} al, {o['sayac']['TUT']} tut, {o['sayac']['SAT']} sat", "TL",
                      "Fiyata göre"])
        if fiyatlar is not None:
            try:
                tahmin_grafigi(fiyatlar, o)
            except Exception as e:
                st.caption(f"Grafik çizilemedi: {e}")
        alt_baslik("Aracı kurum analizleri, " + ("tüm kayıtlar (son 3 ayda yok)" if o["tum_donem"] else "son 3 ay"))
        satirlar = []
        for x in o["satirlar"]:
            link = (f" · <a href='{_h.escape(x['link'])}' target='_blank'>rapor ↗</a>"
                    if isinstance(x.get("link"), str) and x["link"].startswith("http") else "")
            satirlar.append(
                f"<div class='madde'><b>{_h.escape(str(x['kurum']))}</b> {_oneri_rozeti(x['grup'], x['oneri'])}"
                f"<br><span class='kucuk'>{x['tarih_metni']}{link}</span>"
                f"<span style='float:right'>Hedef <b>{_fmt(x['hedef'])}</b> · "
                f"{fark_html(x['potansiyel'], 0)}</span></div>")
        _haber_satirlari(satirlar, "", "Diğer kurumlar")
        st.caption("Hedefler kurumların kendi tahminleridir, genelde 12 aylıktır.")
    if k.get("sayfa"):
        st.link_button("Tüm kurum raporlarını aç", k["sayfa"], use_container_width=True)


def rapor_linkleri(raporlar: list[dict], en_fazla: int = 15) -> None:
    """Hedef fiyatı olmayan kurum raporlarını da kurum, tarih, öneri ve rapor bağlantısıyla listeler."""
    import html as _h

    satirlar = []
    for r in raporlar[:en_fazla]:
        link = r.get("link")
        bag = (f" · <a href='{_h.escape(link)}' target='_blank'>rapor ↗</a>"
               if isinstance(link, str) and link.startswith("http") else "")
        oneri = r.get("oneri")
        satirlar.append(f"<div class='madde'><b>{_h.escape(str(r.get('kurum') or '–'))}</b>"
                        + (f" {_oneri_rozeti(oneri_grubu(oneri), oneri)}" if oneri else "")
                        + f"<br><span class='kucuk'>{_h.escape(str(r.get('tarih') or '–'))}{bag}</span></div>")
    if satirlar:
        alt_baslik("Kurum raporları")
        _haber_satirlari(satirlar, "", "Önceki raporlar")


# 25.12.2026 ölçümü (DURUM.md "Büyük anlaşmadan sonra fiyat ölçüldü"): yalnız %5'i geçenler; küçük anlaşmalar ölçülmedi.
ANLASMA_OLCUMU = ("Son 10 yılda tutarı piyasa değerinin %5'ini geçen 365 anlaşma ölçüldü: 3 ay sonra hisse, anlaşmaların %42'sinde "
                  "BIST 100'ü geçti; aynı günlerde sıradan hisselerde de oran %42. Büyük anlaşma tek başına alım nedeni değil.")


def kap_anlasma_bolumu(kod: str) -> None:
    """Son 1 yılın KAP anlaşma bildirimleri ve piyasa değerine oranı. Bilgi; puana girmez."""
    from src import kap_anlasma as ka
    try:
        kayitlar = sorted(kap_anlasmalari(kod, 365).values(), key=lambda r: (str(r.get("tarih")), str(r.get("saat"))),
                          reverse=True)
    except Exception:
        return
    if not kayitlar:
        return
    alt_baslik(f"KAP anlaşmaları (son 1 yıl, {len(kayitlar)})")
    satirlar = []
    for r in kayitlar[:10]:
        try:
            tarih = datetime.strptime(str(r.get("tarih")), "%Y-%m-%d").strftime("%d.%m.%Y")
        except ValueError:
            tarih = str(r.get("tarih") or "")
        tur = r.get("tur") if isinstance(r.get("tur"), str) else "KAP"
        satirlar.append(haber_html(ka.satir_metni(r) or "Tutar okunamadı", f"{tur}, {tarih}", ka.KAP_URL.format(no=r["no"])))
    _haber_satirlari(satirlar, "", "Önceki anlaşmalar")
    st.caption("Tutar bildirimdeki ilk tutardır; döviz o günün kuruyla TL'ye çevrilir.")
    st.caption(ANLASMA_OLCUMU)


@st.cache_data(ttl=3600, show_spinner=False)
def kap_sinyali(kod: str) -> dict | None:
    try:
        from src import kap_sinyalleri
    except ImportError:
        return None
    return kap_sinyalleri.hisse(kod)


def adil_deger_nedeni(s: dict) -> str:
    """Adil değer çıkmadığında nedeni sade dille."""
    modeller = s.get("modeller") or []
    kullanilan = [m for m in modeller if m.get("kullanildi")]
    uc = [m for m in modeller if not m.get("kullanildi")]
    if not modeller:
        return ("Şirketin kârı, özkaynağı ya da çarpanları hesap için uygun değil (ör. zarar ediyor ya da veri eksik); "
                "bu yüzden hiçbir model sonuç veremedi.")
    if uc:
        oranlar = ", ".join(f"{m['potansiyel'] * 100:+.0f}%" for m in uc)
        ters = any(m["potansiyel"] > 0 for m in modeller) and any(m["potansiyel"] < 0 for m in modeller)
        metin = (f"{len(modeller)} modelden {len(uc)} tanesi aşırı uçta kaldı ({oranlar}). Fiyat son aylarda çok sert "
                 "hareket ettiği ya da kâr çok dalgalı olduğu için modeller birbirinden çok uzak çıktı")
        metin += ", hatta biri ucuz biri pahalı diyor" if ters else ""
        return metin + "; güvenilir bir adil değer verilemiyor."
    if len(kullanilan) < 2:
        return "Yalnızca bir model sonuç verdi; tek modelle adil değer verilmiyor (en az 2 model gerekir)."
    return s.get("neden") or "Yeterli veri yok."


UYGUN_EMSAL_YOK = "tüm likit hisseler"
BELIRSIZ_FARK = 0.5   # modeller arası fark bundan büyükse tek adil fiyat verilmez


def adil_deger_duzelt(s: dict, fiyat: float | None, sektor: str | None = None) -> dict:
    """Uygun benzer şirket bulunamayan (tüm piyasaya düşen) sektör modellerini ve sektöre uygun olmayan
    modelleri (finans/holdingde FAVÖK, GYO'da PD/DD dışı) çıkarır; ortancayı yeniden hesaplar."""
    from src import adil_aralik as aa

    s = dict(s)
    modeller = []
    for m in s.get("modeller") or []:
        m = dict(m)
        ad = m.get("model") or ""
        if m.get("kullanildi") and UYGUN_EMSAL_YOK in (m.get("emsal") or ""):
            m["kullanildi"] = False
            m["neden"] = "uygun benzer şirket yok, kullanılmadı"
        elif m.get("kullanildi") and ((sektor in aa.FAVOKSUZ and "FAVÖK" in ad)
                                      or (sektor in aa.YALNIZ_PDDD and "PD/DD" not in ad)):
            m["kullanildi"] = False
            m["neden"] = f"{sektor} şirketlerinde bu model anlamlı değil, kullanılmadı"
        modeller.append(m)
    s["modeller"] = modeller
    gecerli = [m["potansiyel"] for m in modeller if m["kullanildi"]]
    s["model_sayisi"] = len(gecerli)
    if len(gecerli) >= 2:
        import numpy as np
        s["potansiyel"] = float(np.median(gecerli))
        s["belirsizlik"] = float(max(gecerli) - min(gecerli))
        s["adil_fiyat"] = fiyat * (1 + s["potansiyel"]) if fiyat else None
    else:
        s["potansiyel"] = s["adil_fiyat"] = s["belirsizlik"] = None
    return s


@st.cache_data(ttl=3600, show_spinner=False)
def finans_varsayimlari() -> dict | None:
    """Gerekçeli PD/DD için özkaynak maliyeti ve büyüme (10 yıllık tahvil, enflasyon beklentisi)."""
    from src import finans_adil
    return finans_adil.varsayimlari_getir()


def bolum_fiyati(kod: str, r) -> float | None:
    """Başlıktaki anlık fiyat (son_fiyat); alınamazsa rapordaki kapanış (finans_adil_gerekceli: tutarlı fiyat)."""
    try:
        f = son_fiyat(kod)[0]
    except Exception:
        f = None
    return f or r.metrik.get("kapanis")


def _adil_evreni():
    """evren() kopyası, 'sektor' sütunu iş modeline göre alt sektörle: sektör endeksinde olmayan hisseler emsalsiz
    kalmasın (yalnızca adil değer bilgi ekranı için)."""
    from src import adil_aralik as aa

    ev = evren()
    if ev is not None and "sektor" in ev:
        try:
            ev = ev.copy()
            ev["sektor"] = ev["sektor"].fillna(ev.index.to_series().map(sektor_haritasi()))
            alt = aa.alt_sektor_haritasi()
            ev["sektor"] = ev.index.to_series().map(alt).fillna(ev["sektor"])
        except Exception:
            pass
    return ev


def adil_aralik_hesabi(kod: str, r, ev) -> tuple[dict, float | None]:
    """(adil_aralik.hesapla sonucu, kullanılan fiyat): üstteki kutu ve Adil değer bölümü aynı hesabı gösterir."""
    from src import adil_aralik as aa
    from src import temel_ozet as to

    fiyat = bolum_fiyati(kod, r)
    from src import finans_adil

    nb = (r.bilanco or {}).get("net_borc") if not r.banka else None
    trend = tekrar = None
    try:
        tv = temel_veri(kod, r.banka)
        gs = to.gelir_serileri(tv.get("gelir"))
        trend = aa.marj_trendi(gs)
        if "net_kar" in gs:
            tekrar = finans_adil.tek_seferlik(gs["net_kar"])
        if nb is None and not r.banka:
            nb = (tv.get("info") or {}).get("netDebt")
    except Exception:
        pass
    varsayim = None
    try:
        if ev is not None and "sektor" in ev and finans_adil.finans_mi(ev["sektor"].get(kod)):
            varsayim = finans_varsayimlari()
    except Exception:
        pass
    return aa.hesapla(kod, ev, fiyat, nb, trend, tekrar=tekrar, varsayim=varsayim), fiyat


def adil_aralik_bolumu(kod: str, r, ev) -> None:
    """Sektöre göre adil değer aralığı (iş modeline göre benzerler, marj ve son 3 bilanço)."""
    s, fiyat = adil_aralik_hesabi(kod, r, ev)
    alt_baslik("Sektöre göre adil aralık")
    if s.get("tek_seferlik"):
        st.warning(s["tek_seferlik"], icon="⚠️")
    if not s["modeller"]:
        st.markdown(s["neden"] or "Aralık verilemiyor.")
        return
    if s.get("alt") is None:
        st.markdown(s["neden"] if veri_uyarisi(kod) else
                    "Tek bir aralık verilmedi; yöntemlerin fiyatları ve nedeni sayfanın başında. Hesapları:")
    else:
        _adil_aralik_ozeti(s, fiyat)
    satirlar = []
    for m in s["modeller"]:
        a, o, u = m["bant"]
        soluk = "" if m.get("kullanildi", True) else "opacity:.45;"
        ek = "" if m.get("kullanildi", True) else f" (fiyata göre {m['potansiyel'] * 100:+.0f}%, aşırı uçta, kullanılmadı)"
        satirlar.append(f"<div style='{soluk}margin:2px 0'>• <b>{m['model']}</b>: {_fmt(m['fiyatlar'][0])} – "
                        f"{_fmt(m['fiyatlar'][2])} TL<span class='kucuk'> · normal bant {_fmt(a)}–{_fmt(u)}, "
                        f"hedef {_fmt(m['hedef'])}, şu an {_fmt(m['simdi'])} · {m['kaynak']}{ek}</span></div>")
    st.markdown("".join(satirlar), unsafe_allow_html=True)
    st.caption(f"Benzer şirketler: {', '.join(s['uyeler'][:12])}. {s['yontem']}")


def hareket_yorumu_verisi(kod: str, alt: float | None, ust: float | None) -> dict:
    from src import hareket_analizi as ha
    from src import hareket_yorumu as hy
    from src import teknik

    df = fiyat_gecmisi_2y(kod)
    if df is None or "Close" not in df:
        return hy.yorumla(None, alt, ust)
    kapanis = pd.to_numeric(df["Close"], errors="coerce").dropna()
    rsi = hacim = None
    try:
        rsi = float(teknik.rsi(kapanis).dropna().iloc[-1])
    except Exception:
        pass
    try:
        hacim = ha.hacim_orani(df, hy.GUN)
    except Exception:
        pass
    kap = []
    try:
        if len(kapanis) > hy.GUN:
            bas = pd.Timestamp(kapanis.index[-1 - hy.GUN]).tz_localize(None) if getattr(
                kapanis.index, "tz", None) else pd.Timestamp(kapanis.index[-1 - hy.GUN])
            kap = [ha.olay_siniflandir({**b, "tur": "kap"}) for b in kap_bildirim_listesi(kod)
                   if b.get("tarih") is not None and pd.Timestamp(b["tarih"]) >= bas]
    except Exception:
        pass
    return hy.yorumla(kapanis, alt, ust, rsi, hacim, kap)


def hareket_yorumu_satiri(kod: str, alt: float | None, ust: float | None) -> None:
    """Son 1 ayın hareketi: adil aralığa mı yaklaşıyor, spekülatif mi (yalnız bilgi, eşikler src/hareket_yorumu.py)."""
    from src import hareket_yorumu as hy
    try:
        y = hareket_yorumu_verisi(kod, alt, ust)
    except Exception as e:
        print(f"[uyari] hareket yorumu {kod}: {type(e).__name__}: {e}", file=sys.stderr)
        return
    sinif = {hy.YAKLASIYOR: "artis", "Spekülatif olabilir": "uyarirenk"}.get(y["etiket"], "sonuk")
    st.markdown(f"<div class='madde'><span class='{sinif}'>{y['etiket']}</span> {y['metin']}</div>", unsafe_allow_html=True)


def _adil_aralik_ozeti(s: dict, fiyat: float | None) -> None:
    from src import adil_aralik as aa

    c1, c2 = st.columns(2)
    c1.metric("Adil aralık", f"{_fmt(s['alt'])} – {_fmt(s['ust'])} TL")
    c2.metric("Belirsizlik", s["belirsizlik"].capitalize())
    satir = orta_deger_satiri(s.get("orta"), fiyat)
    if satir:
        st.caption(satir)
    st.markdown(aa.ozet_metni(s, fiyat))


def orta_deger_satiri(orta: float | None, fiyat: float | None) -> str | None:
    """'Orta değer 0,75 TL; fiyat bunun %25 üstünde.' Ok ve işaret yok (eski 'orta nokta -20%' yukarı okla
    karışık okunuyordu). Orta değer modellerin orta tahminidir, aralığın tam ortası değildir."""
    if not orta or not fiyat:
        return None
    fark = fiyat / orta - 1
    yer = "üstünde" if fark > 0.005 else "altında" if fark < -0.005 else "hizasında"
    oran = f"%{abs(fark) * 100:.0f} " if yer != "hizasında" else ""
    return (f"Orta değer {_fmt(orta)} TL (modellerin orta tahmini, aralığın tam ortası değil); "
            f"fiyat bunun {oran}{yer}.")


def adil_deger_bolumu(kod: str, r) -> None:
    """Adil değer: yalnızca bilgi; puanı ve kararı etkilemez."""
    from src.adil_deger import TEST_NOTU, canli_adil_deger

    nb = (r.bilanco or {}).get("net_borc") if not r.banka else None
    ev = _adil_evreni()
    st.caption(TEST_NOTU)
    try:
        adil_aralik_bolumu(kod, r, ev)
    except Exception as e:
        st.caption(f"Adil aralık hesaplanamadı: {e}")
    try:
        sektor = ev["sektor"].get(kod) if ev is not None and "sektor" in ev else None
        fiyat = bolum_fiyati(kod, r)   # aralıkla aynı (başlıktaki) fiyat; eder_denetimi 15.12.2026
        s = adil_deger_duzelt(canli_adil_deger(kod, ev, fiyat=fiyat, net_borc_tl=nb), fiyat, sektor)
    except Exception as e:
        st.info(f"Adil değer hesaplanamadı: {e}")
        return
    alt_baslik("Diğer modeller (bugünkü sektör çarpanları ve kendi geçmişi)")
    if s.get("potansiyel") is None:
        st.markdown(f"**Ortak sonuç çıkmadı.** {adil_deger_nedeni(s)}")
    elif (s.get("belirsizlik") or 0) > BELIRSIZ_FARK:
        st.markdown(f"**Belirsiz.** Modeller birbirinden {s['belirsizlik'] * 100:.0f} puan ayrışıyor; "
                    "tek bir adil fiyat vermek yanıltıcı olur. Yukarıdaki hesaba bakın.")
    else:
        c1, c2 = st.columns(2)
        c1.metric("Modellerin ortancası", f"{s['potansiyel'] * 100:+.0f}%")
        c2.metric("Adil fiyat", f"{_fmt(s['adil_fiyat'])} TL" if s.get("adil_fiyat") else "–")
        st.caption(f"{s['model_sayisi']} model kullanıldı. Modeller arası fark {s['belirsizlik'] * 100:.0f} puan.")
    if s.get("modeller"):
        satirlar = []
        for m in s["modeller"]:
            renk = "" if m["kullanildi"] else "opacity:.45;"
            ek = "" if m["kullanildi"] else f" ({m.get('neden') or 'aşırı uçta, kullanılmadı'})"
            hedef = f" · hedef çarpan {_fmt(m['hedef_carpan'])}" if m.get("hedef_carpan") else ""
            emsal = f" · {m['emsal']}" if m.get("emsal") else ""
            satirlar.append(f"<div style='{renk}margin:2px 0'>• <b>{m['model']}</b>: {m['potansiyel'] * 100:+.0f}%"
                            f"<span class='kucuk'>{hedef}{emsal}{ek}</span></div>")
        st.markdown("".join(satirlar), unsafe_allow_html=True)
    if r.banka:
        st.caption("Bankalarda yalnızca F/K ve PD/DD modelleri çalışır.")


def sekme_hisse() -> None:
    liste = hisse_listesi()
    # Tam liste geldiyse yalnızca listeden seçilir; liste alınamadıysa serbest yazıya izin verilir
    st.selectbox("Hisse kodu veya şirket adı", liste, index=None, key="hisse_secim", on_change=_kutudan_ara,
                 label_visibility="collapsed",
                 placeholder="Hisse ara: THYAO veya turk hava…", accept_new_options=len(liste) < 100)
    aranan = (st.session_state.pop("aranan", "") or "").strip()
    if aranan:
        kod, secenekler = aramayi_coz(aranan)
        if kod:
            st.session_state["sorgu_kodu"] = kod
            st.session_state.pop("arama_secenekleri", None)
        elif not secenekler.empty:
            st.session_state["arama_secenekleri"] = secenekler
            st.session_state.pop("sorgu_kodu", None)
        else:
            st.session_state.pop("arama_secenekleri", None)
            st.warning(f"“{aranan}” için hisse bulunamadı. Kodu kontrol edin (ör. THYAO).")
    secenekler = st.session_state.get("arama_secenekleri")
    if isinstance(secenekler, pd.DataFrame) and not secenekler.empty and not st.session_state.get("sorgu_kodu"):
        st.markdown("**Hangisini kastettiniz?**")
        for _, r in secenekler.iterrows():
            st.button(f"{r['ticker']} · {str(r['name']).title()}", key=f"sec_{r['ticker']}",
                      on_click=hisseye_git, args=(str(r["ticker"]).upper(),), use_container_width=True)

    kod = st.session_state.get("sorgu_kodu")
    if not kod:
        st.caption("Hisse kodunu ya da şirket adının birkaç harfini yaz, listeden seç. Takip listesindeki hisseler "
                   "Listeler sayfasında.")
        return
    if islem_gormeyen(kod) and not st.session_state.get(f"yine_de_{kod}"):
        # 15.12.2026: ADBNK gibi işlem görmeyen kodlar (adres, eski bağlantı, KAP listesi) "invalid symbol" hatası
        # yerine açıklama gösterir. Yeni halka arz gibi henüz listelere girmemiş kodlar için "Yine de aç".
        st.info(f"{kod} borsada işlem görmüyor (yalnız tahvil ihraç ediyor ya da payları borsada işlem görmüyor), "
                "bu yüzden fiyatı ve raporu yok.")
        if st.button("Yine de aç", key=f"yine_de_ac_{kod}"):
            st.session_state[f"yine_de_{kod}"] = True
            st.rerun()
        return

    from src import metrikler

    # Adil değer kutusunun verisi rapora paralel başlar; bölümlerin verisi bölüm açılınca istenir
    arka_plan(temel_veri, kod, kod in metrikler.BANKALAR)
    # Önce hazır veri (günde 2 kez hazırlanır; yeniden başlatmada kaybolmaz). "Canlı güncelle" ile baştan hesaplanır
    hazir = None if st.session_state.get(f"canli_{kod}") else hazir_kayit(f"rapor_{kod}")
    if hazir is not None:
        r, zaman = hazir
        hisse_raporu_goster(kod, r, zaman)
        return
    _ilerleme_izleyicisini_kur()
    is_, durum = canli_rapor_baslat(kod)
    # Puan kartı arkada hazırlanırken ad ve fiyat hemen gösterilir (İş Yatırım'ı beklemez)
    on = st.empty()
    with on.container():
        on_gorunum(kod)
        cubuk = st.empty()
    try:
        while not is_.done():
            gecen = int(time.time() - durum["bas"])
            cubuk.progress(durum["oran"], text=f"Puan kartı · %{durum['oran'] * 100:.0f} · "
                                               f"{durum.get('metin') or 'Hazırlanıyor'}… ({gecen} sn)")
            time.sleep(0.4)
        r = is_.result()
    except Exception as e:
        cubuk.empty()
        st.error(f"{kod} için rapor hazırlanamadı: {e}")
        return
    on.empty()
    yerel_kaydet(f"rapor_{kod}", r)
    hisse_raporu_goster(kod, r, None)


# Aynı hissenin canlı raporu tek kez hesaplanır: sayfa yeniden çalışınca (Ara'ya basmak, sekme değişimi) yeni iş
# açılmaz, sürmekte olana bağlanılır. Eskiden ikinci iş önbellek kilidinde beklerken çubuk %0'da kalıyordu.
_UCUSTAKI: dict[str, tuple] = {}


def canli_rapor_baslat(kod: str):
    """(future, ilerleme durumu). Sürmekte olan iş varsa onu döndürür."""
    with _CANLI_KILIT:
        kayit = _UCUSTAKI.get(kod)
        if kayit and not kayit[0].done():
            return kayit
        durum = {"oran": 0.0, "bas": time.time()}

        def ilerleme(oran: float, metin: str) -> None:  # arka plandaki rapor işinden çağrılır
            durum["oran"], durum["metin"] = max(durum["oran"], min(oran, 1.0)), metin

        _CANLI_RAPOR["sayi"] += 1
        is_ = _rapor_havuzu().submit(rapor, kod, ilerleme)
        _UCUSTAKI[kod] = (is_, durum)

    def bitti(_):
        with _CANLI_KILIT:
            _CANLI_RAPOR["sayi"] = max(_CANLI_RAPOR["sayi"] - 1, 0)

    is_.add_done_callback(bitti)
    return is_, durum


def on_gorunum(kod: str) -> None:
    """Rapor beklenirken: kod, şirket adı, anlık fiyat ve günlük değişim (yalnız fiyat verisi gerekir)."""
    fiyat = degisim = None
    try:
        fiyat, degisim = son_fiyat(kod)
    except Exception:
        pass
    try:
        ad = sirket_adlari().get(kod)
    except Exception:
        ad = None
    try:
        from src import adil_aralik as aa

        alt = sr.kisa_alt_sektor(aa.alt_sektor_haritasi().get(kod.upper()))
    except Exception:
        alt = None
    hisse_basligi(kod, ad.title() if isinstance(ad, str) else None, fiyat, degisim, alt or hisse_sektoru(kod),
                  anahtar="hisse_serit_on")


def _canli_guncelle(kod: str) -> None:
    st.session_state[f"canli_{kod}"] = True
    # Fiyata bağlı bölümler (alım bölgesi, seviyeler, grafik, son fiyat) da bu hisse için baştan alınır
    for fn, args in ((seviye_analizi, (kod,)), (fiyat_gecmisi_1y, (kod,)), (fiyat_gecmisi_2y, (kod,)),
                     (gercek_fiyat_gecmisi, (kod,)), (gercek_fiyat_gecmisi, (kod, 2)), (son_fiyat, (kod,)), (rapor, (kod,))):
        try:
            fn.clear(*args)
        except Exception:
            pass


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def hisse_etiketleri(kod: str, deger_tuzagi: bool | None) -> list[dict]:
    """Bilgi etiketleri (skora girmez): hazır pakette varsa oradan, yoksa canlı."""
    from src import etiketler

    hazir = hazir_kayit(f"etiket_{kod}")
    if hazir is not None and hazir[0] is not None:
        return hazir[0]
    sira = etiketler.piyasa_degeri_sirasi(evren()).get(kod)
    sonuc = etiketler.hisse_etiketleri(kod, sira, deger_tuzagi=deger_tuzagi)
    yerel_kaydet(f"etiket_{kod}", sonuc)
    return sonuc


def veri_notlari(skor) -> list[str]:
    """Skor kartının veri güvenilirliği notları (src/veri_guvenilirligi): '; ' ile ayrılmış metin -> liste."""
    if not isinstance(skor, dict):
        return []
    metin = skor.get("veri_notlari")
    if not isinstance(metin, str):
        return []
    return [n.strip() for n in metin.split(";") if n.strip()]


def etiket_bolumu(kod: str, r) -> None:
    try:
        liste = hisse_etiketleri(kod, (r.skor or {}).get("deger_tuzagi") if isinstance(r.skor, dict) else None)
    except Exception:
        return
    if not liste:
        return
    rozetler = " ".join(f"<span class='etiket'>{e['etiket']}</span>"
                        for e in liste)
    st.markdown(rozetler, unsafe_allow_html=True)
    with st.expander("Etiketler ne demek?"):
        for e in liste:
            st.markdown(f"**{e['etiket']}:** {e['ne_demek']} " + (f"<span class='kucuk'>{e['aciklama']}</span>"
                        if e.get("aciklama") else ""), unsafe_allow_html=True)
        st.caption("Bilgi etiketleridir; skoru ve kararı etkilemez. Geçmiş sonuçlar: raporlar/kazanan_analizi_*.md.")


def _hepsini_baslat(*isler) -> None:
    """Birbirini beklemesin diye bir bölümün ağ verilerini aynı anda ister; bölüm çizilirken önbellekten gelir."""
    for fn, args in isler:
        try:
            arka_plan(fn, *args)
        except Exception:
            pass


def neden_bolumu(kod: str, r, aralik: dict | None, fiyat: float | None, dosya: dict | None) -> None:
    """Hisse > Neden alınır / Neden alınmaz (en çok üçer satır, önemlisi önce) ve fikri değiştirecek sınırlar. KAP
    tedbiri, eleme ve puan uyarılarının tek yeri burasıdır; ilk üçe girmeyenler ve rakamlar açıklamada."""
    from src import bilanco_analisti as ba, hisse_dosyasi as hd, hisse_ekrani as he

    analiz = (dosya or {}).get("analiz")
    kalan = ""
    from src import ortak_para
    bedelli = ortak_para.bekleyen_gerekcesi(((dosya or {}).get("ortak") or {}).get("bekleyen"))
    for baslik, liste, sinif, bos in zip(("Neden alınır", "Neden alınmaz"),
                                         dosya_gerekceleri(kod, r, analiz, ((dosya or {}).get("borc") or {}).get("ozet"), bedelli),
                                         ("iyi", "zayif"), (hd.YOK_ALMA, hd.YOK_ALMAMA)):
        bolum(baslik)
        ilk = hd.sec(liste)
        if ilk:
            st.markdown(he.neden_html(ilk, sinif), unsafe_allow_html=True)
        else:
            st.caption(ba._bas(bos) + ".")
        kalan += he.neden_html([g for g in liste if g not in ilk], sinif)
    top = (dosya or {}).get("toparlanma") or {"durum": "yok"}
    sinirlar = hd.sinirlar(analiz, aralik, fiyat, top["durum"] == "tamam" and top["satirlar"][0]["durum"] != "ölçülemedi")
    if sinirlar or top["durum"] != "yok":
        alt_baslik("Fikrimi ne değiştirir")
    if top["durum"] == "tamam":
        st.markdown(f"<div class='borcdurum'><b class='{top['renk']}'>{top['yargi']}.</b></div>", unsafe_allow_html=True)
        tablo(he.toparlanma_satirlari(top), ["Düzeliyor mu", "Geçen yıla göre", "Sonuç"])
        if top["notlar"]:
            st.caption(" ".join(top["notlar"]))
        else:
            st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)      # iki tablo bitişmesin
    elif top["durum"] == "uygulanmaz":
        st.caption(top["neden"])
    if sinirlar:
        tablo(he.sinir_satirlari(sinirlar), ["Ölçü", "Şimdi", "Şu olursa"])
        st.caption("Yeşil: almama nedeni zayıflar. Kırmızı: alma nedeni zayıflar.")
    if not analiz or analiz["durum"] == "yok":
        st.caption("Son bilanço KAP'tan okunamadı; nedenler günlük rapordan.")
    st.caption(ba.NOT)
    if top["durum"] == "tamam":
        from src import toparlanma
        _aciklama("Düzelip düzelmediğine nasıl bakılıyor", *toparlanma.ACIKLAMA)
    tamam = bool(analiz) and analiz["durum"] == "tamam"
    eski = bool(analiz) and analiz["durum"] == "eski"
    with st.expander("Gerekçelerin rakamları"):
        if kalan:
            st.markdown(kalan, unsafe_allow_html=True)
        maddeler([m for m in list(r.bilanco_maddeleri) + list(r.oran_maddeleri)
                  if not (eski or tamam and m.baslik in ANALIST_MADDELERI)])
        if eski:
            st.caption(analiz["sonuc"])


# Bilanço analistinin yeni bilançoyla anlattığı konular, rapordaki eski maddelerle ikinci kez gösterilmez
ANALIST_MADDELERI = {"Kâr ve satışlar", "Son 4 çeyrek faaliyet kârı", "Borç durumu", "Kâr kalitesi",
                     "Esas faaliyet ve finansman"}


def adil_cubugu(alt: float, ust: float, fiyat: float | None) -> str:
    """Adil değer aralığı (mavi bant) ve fiyat (dikey çizgi) aynı ölçekte; uçlar bandın altında yazar."""
    en_az, en_cok = min(alt, fiyat or alt), max(ust, fiyat or ust)
    pay = (en_cok - en_az or en_cok or 1) * 0.16
    yer = lambda v: (v - en_az + pay) / (en_cok - en_az + 2 * pay) * 100  # noqa: E731
    a, u = yer(alt), yer(ust)
    yakin = u - a < 34   # dar bantta iki yazı üst üste binmesin
    im = ""
    if fiyat:
        f = yer(fiyat)
        kay = "0" if f < 14 else "-100%" if f > 86 else "-50%"
        im = (f"<span class='im' style='left:{f:.1f}%'></span><span class='imyazi' style='left:{f:.1f}%;"
              f"transform:translateX({kay})'>fiyat {_tl_kisa(fiyat)}</span>")
    return (f"<div class='adil' role='img' aria-label='Adil değer {_tl_kisa(alt)} ile {_tl_kisa(ust)} TL, fiyat "
            f"{_tl_kisa(fiyat) if fiyat else 'bilinmiyor'}'><div class='serit'><span class='bant' style='left:{a:.1f}%;"
            f"width:{max(u - a, 1.5):.1f}%'></span>{im}</div><div class='uclar'>"
            f"<span style='left:{a:.1f}%;transform:translateX({'-85%' if yakin else '-30%'})'>{_tl_kisa(alt)}</span>"
            f"<span style='left:{u:.1f}%;transform:translateX({'-15%' if yakin else '-70%'})'>{_tl_kisa(ust)}</span>"
            "</div></div>")


def veri_uyarisi(kod: str) -> str | None:
    """Hissenin satış, kâr, borç ya da özkaynağı KAP raporuyla tutmuyor, boş gelmiş ya da okunamamışsa uyarı cümlesi."""
    from src import kap_denetimi

    ev = evren()
    if ev is None or "veri_durumu" not in ev or kod not in ev.index or kap_denetimi.kullanilir_mi(ev.at[kod, "veri_durumu"]):
        return None
    notu = ev.at[kod, "veri_notu"] if "veri_notu" in ev else None
    notu = re.sub(r"(-?[\d.]+|yok) / KAP (-?[\d.]+)", r"kaynakta \1, KAP'ta \2 mn TL", notu) if isinstance(notu, str) else ""
    return ("Bu hissenin rakamları doğrulanamadı; puanına ve adil değerine güvenme" + (f": {notu}" if notu else "") + ". Düzelene kadar takip listesine ve sepete girmez.")


def hisse_sonucu(kod: str, r, fiyat: float | None) -> dict | None:
    """Hisse sayfasının ilk ekranı: puan, tek cümle sonuç ve adil değer çubuğu. Puanın ve adil değerin tek yeri.
    Döner: adil aralık (fiyat bölümü kullanır)."""
    sinif = r.karar[0] if r.karar else "veri_yok"
    skor = r.skor.get("skor") if isinstance(r.skor, dict) else None
    puan = _sayi_tr(skor, 1) if (isinstance(skor, (int, float)) and skor == skor
                                 and sinif not in ("elendi", "veri_yok")) else "–"
    aralik = None
    try:
        aralik, _ = adil_aralik_hesabi(kod, r, _adil_evreni())
    except Exception as e:
        print(f"[uyari] adil aralık {kod}: {type(e).__name__}: {e}", file=sys.stderr)
    a, u = (aralik or {}).get("alt"), (aralik or {}).get("ust")
    notu = PUAN_NOTU.get(sinif, "")
    cumle = f"<b>{notu[:1].upper() + notu[1:]}.</b>"
    if a is not None and fiyat:
        cumle += " Fiyatı adil değer aralığının " + ("altında." if fiyat < a else "üstünde." if fiyat > u else "içinde.")
    else:
        cumle += (" Tek bir adil değer verilemiyor." if (aralik or {}).get("modeller")
                  else " Adil değeri hesaplanamadı.")
    st.markdown(f"<div class='sonuc'><div class='puan'>{puan}<small> / 5 puan</small></div>"
                f"<div class='cumle'>{cumle}</div></div>", unsafe_allow_html=True)
    if uyari := veri_uyarisi(kod):
        st.warning(uyari)
    if a is not None:
        bolum("Adil değer", f"TL, belirsizlik {aralik.get('belirsizlik') or '–'}")
        st.markdown(adil_cubugu(a, u, fiyat), unsafe_allow_html=True)
        if yazi := sayilmayan_metni(aralik):
            st.markdown(yazi, unsafe_allow_html=True)
    elif aralik and not uyari:   # rakamı doğrulanamayan hissede yöntem fiyatı da yazılmaz
        yontem_tablosu(aralik)
    return aralik


def sayilmayan_metni(s: dict) -> str:
    """Aralığın dışında bırakılan aşırı uçtaki sonuç, çubuğun hemen altında; yoksa ''."""
    from src import adil_aralik as aa

    x = aa.sayilmayanlar(s)
    if not x:
        return ""
    parca = [f"{y['ad'][:1].lower() + y['ad'][1:] if i else y['ad']} <b>{_tl_kisa(y['orta'])} TL</b> (fiyattan {fark_metni(y['fark'], 0)})" for i, y in enumerate(x)]
    kalan = sum(m["kullanildi"] for m in s["modeller"])
    return (f"<div style='margin-top:8px'><span class='uyarirenk'>Aralığa katılmayan sonuç:</span> {' ve '.join(parca)}. Fiyattan aşırı uzak olduğu için "
            f"sayılmadı; aralık {'yalnız bir yönteme' if kalan == 1 else f'kalan {kalan} yönteme'} dayanıyor.</div>")


def yontem_tablosu(s: dict) -> None:
    """Aralık verilemeyen hissede, çubuğun yerinde: her yöntemin fiyatı ve kısa neden. Aşırı uçtaki sonuç soluktur."""
    from src import adil_aralik as aa

    satirlar = aa.yontem_fiyatlari(s)
    if not satirlar:
        return
    ucta = s["durum"] == aa.UCTA
    genis = s["durum"] == aa.GENIS
    hucreler = []
    for x in satirlar:
        h = ((f"<span style='white-space:nowrap'>{_tl_kisa(x['alt'])}–{_tl_kisa(x['ust'])}</span>", _tl_kisa(x["orta"])) if genis
             else (_tl_kisa(x["orta"]), fark_metni(x["fark"], 0)))
        ad = f"{x['ad']} <span class='sonuk'>{x['oran']}</span>"
        if x["sayildi"]:
            hucreler.append([ad, f"<b>{h[0]}</b>", h[1]])
        else:
            notu = "" if ucta else "<br><span class='sonuk'>aşırı uçta, sayılmadı</span>"
            hucreler.append([ad + notu] + [f"<span class='sonuk'>{v}</span>" for v in h])
    bolum("Adil değer", "TL, güvenilir sonuç yok" if ucta else "TL, yöntemlere göre")
    tablo(hucreler, ["Yöntem", *(("Aralık", "Ortası") if genis else ("Sonuç" if ucta else "Adil fiyat", "Fiyata göre"))])
    st.markdown(f"<div style='margin-top:8px'>{aa.kisa_neden(s)}</div>", unsafe_allow_html=True)


def _kisa_tl(v) -> str:
    """40,1 mr / 512 mn (TL). Tabloda yer kaplamasın diye kısa."""
    if not isinstance(v, (int, float)) or pd.isna(v):
        return "–"
    for bolen, ek in ((1e12, " trl"), (1e9, " mr"), (1e6, " mn")):
        if abs(v) >= bolen:
            x = v / bolen
            return ("−" if x < 0 else "") + _sayi_tr(abs(x), 0 if abs(x) >= 100 else 1) + ek
    return ("−" if v < 0 else "") + _sayi_tr(abs(v), 0)


def _yillik_fark(once, simdi, ters: bool = False) -> str:
    """Yüzde fark; işaret değiştiyse yüzde anlamsız olduğundan sözle."""
    gecerli = [isinstance(x, (int, float)) and not pd.isna(x) for x in (once, simdi)]
    if not all(gecerli) or once == 0:
        return "–"
    if ters:   # net borç: eksi değer net nakittir
        if once > 0 and simdi > 0:
            return fark_html(simdi / once - 1, 0, ters=True)
        if once == simdi:
            return "–"
        return f"<span class='{'artis' if simdi < once else 'dusus'}'>{'azaldı' if simdi < once else 'arttı'}</span>"
    if once > 0 and simdi > 0:
        return fark_html(simdi / once - 1, 0)
    if once <= 0 < simdi:
        return "<span class='artis'>kâra geçti</span>"
    if simdi <= 0 < once:
        return "<span class='dusus'>zarara geçti</span>"
    return f"<span class='{'artis' if simdi > once else 'dusus'}'>zarar {'azaldı' if simdi > once else 'arttı'}</span>"


def bilanco_karsilastirma(v: dict, finans: bool) -> tuple[list, str]:
    """(satırlar [kalem, geçen yıl, bu yıl, fark], son dönem): akım kalemleri son 4 çeyrek toplamı, stok kalemleri dönem
    sonu; geçen yıl aynı dönemin değeri."""
    from src import temel_ozet as to

    gs = to.gelir_serileri(v.get("gelir"))
    satirlar, donem = [], ""
    if not gs.empty:
        donem = str(gs.index[-1])
        d = sr.donem_coz(donem)
        once = f"{d[0] - 1}Q{d[1]}" if d else None
        for ad, c in gelir_kalemleri(gs, finans).items():
            simdi = gs[f"{c}_yillik"].iloc[-1]
            eski = gs.at[once, f"{c}_yillik"] if once in gs.index else None
            if pd.notna(simdi):
                satirlar.append([ad, eski, simdi, False])
    b = v.get("bilanco")
    if b is not None and not b.empty:
        yeni = sr.bilanco_ozeti(b, banka=finans)
        eski = sr.bilanco_ozeti(b.iloc[:, 4:], banka=finans) if b.shape[1] > 4 else {}
        if not eski.get("ozkaynak"):     # geçen yılın bilançosu kaynakta yok (yeni halka açılan): 0 değil, boş
            eski = {}
        donem = donem or str(b.columns[0])
        for ad, c in (("Net borç", "net_borc"), ("Nakit", "nakit"), ("Özkaynak", "ozkaynak")):
            e, s = eski.get(c), yeni.get(c)
            if s is None:
                continue
            if c == "net_borc" and s < 0 and (e is None or e < 0):   # nakdi borcundan fazla: eksi borç yerine artı nakit
                satirlar.append(["Net nakit", None if e is None else -e, -s, False])
            else:
                satirlar.append([ad, e, s, c == "net_borc"])
    return [[ad, _kisa_tl(e), f"<b>{_kisa_tl(s)}</b>", _yillik_fark(e, s, t)] for ad, e, s, t in satirlar], donem


def bilanco_bolumu(kod: str, r, dosya: dict | None = None) -> None:
    """Hisse > Bilanço: son KAP bilançosunda ne değişti (bilanço analisti). KAP okunamadıysa ya da bilançonun süresi
    geçtiyse yorum yerine yalnız eldeki mali tablolardan geçen yıl / bu yıl tablosu."""
    from src import bilanco_analisti as ba, hisse_ekrani as he, temel_ozet as to

    analiz = (dosya or {}).get("analiz")
    if analiz and ((dosya or {}).get("borc") or {}).get("durum") == "tamam":
        analiz = he.borcsuz(analiz)
    if analiz and analiz["durum"] == "tamam":
        bolum("Bilanço", analiz["donem"])
        st.markdown(f"**{analiz['sonuc']}**")
        tablo(he.bilanco_satirlari(analiz), ["TL", "Geçen yıl", "Bu yıl", "Fark"])
        tablo(he.ozet_satirlari(analiz))
        st.caption(he.bilanco_notu(dosya))

    yer = st.container()
    try:
        with st.spinner("Mali tablolar alınıyor…"):
            v = temel_veri(kod, r.banka)
    except Exception as e:
        v = {}
        neden = str(e)
    else:
        neden = (v.get("hatalar") or {}).get("gelir") or "satış ve kâr kalemleri tanınmadı"
    finans = r.banka or v.get("finans_formati", False) or hisse_sektoru(kod) in sr.FINANS_SEKTORLERI
    analist = bool(analiz) and analiz["durum"] == "tamam"
    satirlar, donem = bilanco_karsilastirma(v, finans) if v and not analist else ([], "")
    if not analist:
        with yer:
            bolum("Bilanço", f"{donem[:4]}/{int(donem[-1]) * 3} dönemi" if sr.donem_coz(donem) else "")
            st.caption(analiz["sonuc"] if analiz and analiz["durum"] == "eski" else
                       "Son bilanço KAP'tan okunamadı; yorum yazılmadı.")
    if analist:
        pass
    elif satirlar:
        tablo(satirlar, ["TL", "Geçen yıl", "Bu yıl", "Fark"])
        st.caption("Satış ve kâr son 4 çeyreğin toplamı. Tutarlar kendi döneminin parasıyla, fark enflasyonu da içerir.")
    else:
        st.caption(f"Çeyreklik mali tablolar alınamadı ({neden}).")
    gs = to.gelir_serileri(v.get("gelir")) if v else pd.DataFrame()
    if not gs.empty:
        alt_baslik("Çeyrek çeyrek net kâr")
        gelir_grafigi(gs, finans)
        if ba.listede_mi(kod):   # kaynak, enflasyon muhasebesi uygulamayan şirketin yıl sonu sütununu da büyütüyor
            st.caption("Bu şirket enflasyon muhasebesi uygulamıyor, ama grafiğin kaynağı 2024 ve 2025 yıl sonu rakamlarını "
                       "yine de enflasyonla büyütüyor: o yılların 4. çeyreği olduğundan yüksek görünür.")
    with st.expander("Bütün çeyrekler ve kârın yolu"):
        if not gs.empty:
            kalemler = gelir_kalemleri(gs, finans)
            st.dataframe(pd.DataFrame({"Çeyrek": gs.index, **{a: [_kisa_tl(x) for x in gs[c]] for a, c in kalemler.items()}})
                         .iloc[::-1], hide_index=True, use_container_width=True)
            from src import sirket_kutusu as sk
            if not finans:
                for ad, metin in sk.satirlar(kod, None, gs, None)["satirlar"]:
                    if ad in ("Satışlar", "Brüt kâr"):
                        st.markdown(f"**{ad}:** {metin}")
        adimlar = [] if finans or not v else to.akis(v.get("gelir"))
        if adimlar:
            alt_baslik("Hasılattan net kâra (son 4 çeyrek)")
            akis_grafigi(adimlar)
        alt_baslik("Rapordaki bilanço kalemleri")
        bilanco_rakamlari(r.bilanco)


def borc_bolumu(dosya: dict | None) -> None:
    """Hisse > Borcun kaynağı ve Yatırımın durumu (src/borc_kaynagi.py). Borç rakamlarının tek yeri; puana girmez."""
    from src import borc_kaynagi as bk, hisse_ekrani as he

    b = (dosya or {}).get("borc")
    if not b or b["durum"] == "gizli" or dosya["analiz"]["durum"] != "tamam":   # okunamayan bilançoyu üstteki bölüm söyler
        return
    bolum("Borcun kaynağı")
    if b["durum"] != "tamam":
        st.caption(b["neden"])
        return
    st.markdown(he.durum_html(b["ozet"]), unsafe_allow_html=True)
    if kosul := he.kosul_satirlari(b["ozet"]):
        tablo(kosul)
    st.markdown(f"<div class='borckaynak'>{b['yon']} {b['sonuc']}</div>", unsafe_allow_html=True)
    if b["tablo"]:
        tablo(he.borc_tablosu(b["tablo"]), ["TL", *b["tablo"]["basliklar"]])
        st.caption(" ".join([bk.TABLO_NOTU, *b["notlar"]]))
    satirlar = he.borc_yuku(dosya["analiz"]) + b["borc"]
    if satirlar:
        tablo(he.metin_satirlari(satirlar))
    bolum("Yatırımın durumu")
    if b["yatirim_ozet"]:
        st.markdown(f"<div class='borcdurum'><b class='{b['yatirim_ozet']['renk']}'>{b['yatirim_ozet']['metin']}</b></div>", unsafe_allow_html=True)
    tablo(he.metin_satirlari(b["yatirim"]))
    if b["takvim"]:
        from src.kap_bilanco import URL
        alt_baslik("Ne zaman devreye girecek")
        st.markdown(he.takvim_html(b["takvim"], URL), unsafe_allow_html=True)
    _aciklama("Borç ve yatırım nasıl hesaplanıyor", *bk.ACIKLAMA)


@st.cache_data(ttl=1800, show_spinner=False)
def ortak_kaydi() -> dict:
    """Temettü, geri alım ve bedelli kaydı (data/ortak_para.json, gizli depodan; yoksa depodaki ilk kayıt)."""
    from src import ortak_para as op
    return op.oku()


@st.cache_data(ttl=1800, show_spinner=False)
def toparlanma_kaydi() -> dict:
    """Hisselerin geçmiş çeyrekleri (data/toparlanma.json, gizli depodan; yoksa depodaki ilk kayıt)."""
    from src import toparlanma
    return toparlanma.oku()


def ortak_bolumu(kod: str, dosya: dict | None) -> None:
    """Hisse > Ortağına ne verdi, ne istedi (src/ortak_para.py): 5 yıllık temettü ve geri alım, yanında bedelli; süren bedelli
    başa yazılır. Puana girmez."""
    from src import ortak_para as op

    s = (dosya or {}).get("ortak") or op.hesapla(kod, ortak_kaydi(), tufe=_tufe_endeksi())
    if s["durum"] != "tamam":
        return
    ev = evren()
    pd_mn = pd.to_numeric(ev.loc[kod].get("piyasa_degeri_mn_tl"), errors="coerce") if ev is not None and kod in ev.index and kod not in op.GRUPLU else None
    y = op.yazi(s, float(pd_mn) * 1e6 if pd_mn is not None and pd_mn > 0 else None)
    bolum("Ortağına ne verdi, ne istedi", "son 5 yıl")
    st.markdown(f"<div class='borcdurum'><b class='{y['renk']}'>{y['yargi']}</b> {y['ek']}</div>", unsafe_allow_html=True)
    tablo([[ad, f"<b class='{renk}'>{tutar.replace(' ', '&nbsp;')}</b>", pay] for ad, tutar, pay, renk in y["tablo"]],
          ["", "TL", "Piyasa değerinin"])
    if y["isaret"]:
        st.markdown(f"<div class='borckaynak'><b class='uyarirenk'>{y['isaret'][0]}</b> {y['isaret'][1]}</div>", unsafe_allow_html=True)
    st.caption(" ".join([*y["notlar"], "Yalnız bilgi, puana girmez."]))
    _aciklama("Verdiği ve istediği nasıl hesaplanıyor", *op.ACIKLAMA)


def _tufe_endeksi() -> dict[str, float]:
    from src import tms29
    tms29_hazirla()
    return dict(tms29._ENDEKS or {})


def buyume_bolumu(kod: str, fiyat: float | None, dosya: dict | None) -> None:
    """Hisse > Fiyatın beklediği büyüme (src/fiyat_buyume.py): bugünkü fiyatın istediği kâr büyümesi, 2022'den beri gerçekleşen
    ve tek cümle. Uygun olmayan hissede yalnız nedeni. Puana girmez."""
    from src import fiyat_buyume as fb

    ev = evren()
    s = fb.hesapla(ev.loc[kod] if ev is not None and kod in ev.index else None, fiyat, hisse_sektoru(kod), (dosya or {}).get("buyume"))
    bolum("Fiyatın beklediği büyüme", "" if s["neden"] else "yılda, enflasyonun üstünde")
    if s["neden"]:
        st.caption(f"Hesaplanmadı: {s['neden']}.")
        return
    y = fb.yazi(s)
    st.markdown(f"<div class='borcdurum'><b class='{y['renk']}'>{y['yargi']}</b> {y['ek']}</div>", unsafe_allow_html=True)
    tablo([[ad, f"<b>{v}</b>"] for ad, v in y["satirlar"]])
    st.caption(" ".join([*y["notlar"], fb.UYARI]))
    _aciklama("Beklenen büyüme nasıl hesaplanıyor", *fb.ACIKLAMA)


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def dolar_kuru() -> pd.Series:
    from src import dolar_fiyat
    return dolar_fiyat.kur()


@st.cache_data(ttl=3 * 3600, show_spinner=False)
def dolar_serisi(kod: str) -> pd.DataFrame:
    """Hissenin 2005'ten (ya da halka arzdan) beri haftalık dolar fiyatı."""
    from src import dolar_fiyat
    return dolar_fiyat.seri(dolar_fiyat.fiyat(kod), dolar_kuru())


def dolar_bolumu(kod: str) -> None:
    """Hisse > Dolar fiyatı: uzun geçmiş, kendi geçmişine göre yeri (src/dolar_fiyat.py). Puana girmez."""
    from src import dolar_fiyat as df_

    try:
        d = dolar_serisi(kod)
        o = df_.ozet(d)
    except Exception as e:
        print(f"[uyari] dolar fiyatı {kod}: {type(e).__name__}: {e}", file=sys.stderr)
        o = None
    bolum("Dolar fiyatı", f"{o['bas'].year} yılından beri" if o else "")
    if not o:
        st.caption("Uzun fiyat geçmişi ya da kur şu an alınamadı; grafik gösterilemiyor.")
        return
    import altair as alt

    st.markdown(f"<div class='borcdurum'><b class='{o['renk']}'>{df_.dolar_yaz(o['simdi'])}. {o['yargi']}</b> {o['ek']}</div>".replace("$", "&#36;"),
                unsafe_allow_html=True)
    d = d.assign(etiket=[f"{t:%d.%m.%Y} · {df_.dolar_yaz(v)} ({_fmt(f)} TL)" for t, v, f in zip(d["tarih"], d["dolar"], d["tl"])])
    ust = float(d["dolar"].max())
    x = alt.X("tarih:T", title=None, axis=alt.Axis(format="%Y", labelOverlap=True, tickCount=6))
    y = alt.Y("dolar:Q", title=None, scale=alt.Scale(domain=[0, ust * 1.08], nice=False))
    cizgi = alt.Chart(pd.DataFrame({"dolar": [o["simdi"]]})).mark_rule(strokeDash=[4, 4], color="#f59e0b").encode(y=y)
    grafik = alt.layer(alt.Chart(d).mark_line(strokeWidth=1.6, color="#3b82f6").encode(x=x, y=y), cizgi,
                       *dokun_katmanlari(d, x, "tarih", y))
    grafik_goster(grafik.properties(height=240))
    st.caption(df_.UYARI + (" Daha eski fiyatı doğrulanamadığı için çizilmedi." if df_.kesik(kod) else "")
               + (f" Son işlem {o['tarih']:%d.%m.%Y}." if (pd.Timestamp.now() - o["tarih"]).days > 10 else ""))
    _aciklama("Dolar fiyatı nasıl hesaplanıyor", *df_.ACIKLAMA)


def fiyat_bolumu(kod: str, r, aralik: dict | None = None) -> None:
    """Hisse > Fiyat ve seviyeler: son 1 yıl grafiği, seviye tablosu, hacim."""
    oyn = pd.to_numeric((r.metrik or {}).get("yillik_oynaklik"), errors="coerce")
    bolum("Fiyat ve seviyeler", "son 1 yıl" + (f", yıllık oynaklık %{oyn * 100:.0f}" if pd.notna(oyn) else ""))
    ham = fiyat_grafigi_bolumu(kod)
    seviye_bolumu(kod)
    hareket_yorumu_satiri(kod, (aralik or {}).get("alt"), (aralik or {}).get("ust"))
    hacim_grafigi(ham)
    with st.expander("Günlük teknik göstergeler (kısa vade)"):
        teknik_gorunum_bolumu(kod)


HABER_ILK = 5


def _haber_satirlari(kayitlar: list[str], bos: str, kalan_adi: str) -> None:
    """İlk birkaç satır açık, uzun listenin kalanı açıklamada."""
    if not kayitlar:
        st.caption(bos)
        return
    st.markdown("".join(kayitlar[:HABER_ILK]), unsafe_allow_html=True)
    if len(kayitlar) > HABER_ILK:
        with st.expander(f"{kalan_adi} ({len(kayitlar) - HABER_ILK} tane daha)"):
            st.markdown("".join(kayitlar[HABER_ILK:]), unsafe_allow_html=True)


def haber_bolumu(kod: str, r) -> None:
    """Hisse > Haberler ve KAP: bildirimler, tutarlı anlaşmalar ve son 14 günün haberleri."""
    bolum("Haberler ve KAP")
    try:
        kap = (sektor_ozeti(kod) or {}).get("kap") or []
    except Exception:
        kap = []
    _haber_satirlari([haber_html(h.get("baslik") or "KAP bildirimi", "KAP, " + str(h.get("tarih", ""))
                                 + (f", {h['etiket']}" if h.get("etiket") else ""), h.get("url")) for h in kap],
                     "Son günlerde KAP bildirimi yok ya da alınamadı.", "Önceki KAP bildirimleri")
    kap_anlasma_bolumu(kod)
    alt_baslik("Haber başlıkları (son 14 gün)")
    try:
        _haber_satirlari([_gelisme_satiri(k) for k in hisse_haberleri(kod, r.ad)],
                         "Bu hisseyle ilgili haber başlığı bulunamadı.", "Önceki haberler")
    except Exception as e:
        st.caption(f"Haberler alınamadı: {e}")


def sektor_bolumu(kod: str) -> None:
    """Hisse > Sektör: sektör uyarıları, bilgi satırları, sektör haberleri ve kullanıcının sektör notları."""
    try:
        o = sektor_ozeti(kod) or {}
    except Exception:
        o = {}
    bolum("Sektör", o.get("sektor") or "")
    satirlar = [f'<div class="madde">{_nokta(u.get("tur"))}{u.get("metin", "")}</div>' for u in o.get("uyarilar") or []]
    try:
        from src import adil_aralik, sektor_bilgi
        satirlar += [f'<div class="madde">{m}</div>' for m in
                     sektor_bilgi.bilgi_satirlari(kod, o.get("sektor"), adil_aralik.alt_sektor_haritasi().get(kod.upper()))]
    except Exception:
        pass
    if satirlar:
        st.markdown("".join(satirlar), unsafe_allow_html=True)
    else:
        st.caption("Sektör için özel bir uyarı yok.")
    sektor_basliklari_bolumu(kod)
    hisse_sektor_notlari(kod)


def sirket_bolumu(kod: str, r) -> None:
    try:   # yalnız bilgi (15.12.2026, Mustafa "kutuyu ekle"); hata sayfanın geri kalanını düşürmesin
        sirket_kutusu_bolumu(kod, r)
    except Exception as e:
        print(f"[uyari] sirket_kutusu {kod}: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        rozet = endeks_rozetleri(kod)
    except Exception:
        rozet = ""
    if rozet:
        st.markdown(f"**Endeksler:** {rozet}")


def oranlar_bolumu(kod: str, r) -> None:
    """Hisse > Diğer oranlar (sayfanın sonu): çarpanlar sektörle yan yana, şirket büyüklükleri, puanın parçaları,
    mali tablo karnesi ve benzer şirketler."""
    from src import temel_ozet as to

    bolum("Diğer oranlar")
    try:
        v = temel_veri(kod, r.banka)
        finans = r.banka or v.get("finans_formati", False) or hisse_sektoru(kod) in sr.FINANS_SEKTORLERI
        o = to.ozet(v["info"], v["bilanco"], v["gelir"])
    except Exception:
        v, finans, o = None, r.banka, {}
    try:   # F/K, PD/DD, defter değeri, HBK: kendi hesabımız; İş Yatırım ve Yahoo yalnız kontrol (14.12.2026)
        ev_df = evren()
        o = to.kendi_hesabimizla(o, ev_df.loc[kod] if ev_df is not None and kod in ev_df.index else None) if o else o
    except Exception:
        pass
    sektor = hisse_sektoru(kod)
    zararda = (o.get("fk") is not None and o["fk"] <= 0) or (not o.get("fk") and o.get("hbk") is not None and o["hbk"] < 0)
    satirlar = []
    for ad in ("fk", "pddd", "fd_favok", "roe", "temettu"):
        deger = o.get(ad) or r.oranlar.get(ad)
        if ad == "fk" and zararda:
            yazi = "zararda"
        elif ad == "fd_favok" and (finans or sektor in sr.FAVOKSUZ_SEKTORLER):
            yazi = "geçerli değil"
        elif ad in ("pddd", "roe") and (o.get("pddd") or r.oranlar.get("pddd") or 0) < 0:
            yazi = sr.EKSI_HUCRE
        else:
            yazi = _fmt(deger)
        satirlar.append([{"roe": "Özkaynak kârlılığı (%)", "temettu": "Temettü verimi (%)"}.get(ad, sr.ORAN_ADLARI[ad]),
                         f"<b>{yazi}</b>", _fmt(r.medyanlar.get(ad))])
    tablo(satirlar, ["Oran", kod, "Sektör ortancası"])
    if o:
        st.markdown("<div style='height:.5rem'></div>", unsafe_allow_html=True)
        tablo([["Piyasa değeri", f"<b>{_buyuk_tl(o['piyasa_degeri'])}</b>"],
               ["Defter değeri (pay başı, TL)", f"<b>{_fmt(o['defter_degeri_hisse'])}</b>"],
               ["Hisse başı kâr (son 4 çeyrek, TL)", f"<b>{_fmt(o['hbk'])}</b>"],
               ["Ödenmiş sermaye", f"<b>{_buyuk_tl(o['odenmis_sermaye'])}</b>"],
               ["Fiili dolaşım", f"<b>%{_sayi_tr(o['fiili_dolasim'] * 100, 1)}</b>" if o["fiili_dolasim"] is not None else "–"]])
        st.caption(to.kontrol_notu(o) + to.favok_notu(finans, sektor))
    puan_parcalari(kod, r)
    if v:
        karne_bolumu(kod, v, finans)
    with st.expander("Benzer şirketler tablosu"):
        if r.sektor_kaynak:
            st.caption(r.sektor_kaynak)
        yer = f"{sr.kisa_alt_sektor(r.alt_sektor)} grubundaki" if r.alt_sektor else "sektördeki"
        for ad, (s, n) in r.sektor_sira.items():
            st.caption(f"{sr.ORAN_ADLARI[ad]}: {yer} {n} şirket içinde {s}. sırada "
                       f"({'1 = en kârlı' if ad == 'roe' else '1 = en ucuz'})")
        sektor_tablosu_goster(r)


def puan_parcalari(kod: str, r) -> None:
    """Puanın hangi gruplardan geldiği; notlar ve bilgi etiketleri açıklamada."""
    if not r.skor:
        st.caption("Puan hesaplanamadı.")
        return
    alt_baslik("Puan nereden geliyor")
    tablo([[ad, f"<b>{_sayi_tr(r.skor[k], 1)}</b>" if isinstance(r.skor.get(k), (int, float)) and r.skor[k] == r.skor[k]
            else "<span class='sonuk'>veri yok</span>"] for k, ad in sr.GRUP_ACIKLAMA.items()], ["Grup", "1 ile 5 arası"])
    notlar = "".join(f"\n- Veri notu: {n}" for n in veri_notlari(r.skor))
    with st.expander("Puan ve etiketler ne demek"):
        st.markdown(f"{r.karar[1]} Veri kapsamı %{(r.skor.get('veri_kapsami') or 0) * 100:.0f}. Oranlar sektöründeki "
                    f"şirketlere göre puanlanır, 5 en iyi. {sr.ozet_cumle(r)}" + notlar)
        etiket_bolumu(kod, r)


def karne_bolumu(kod: str, v: dict, banka: bool) -> None:
    """Mali tablolardan basit eşiklerle altı başlık; uygulamanın puanından ayrı bir bilgidir."""
    from src import temel_ozet as to

    maddeler_ = to.karne(v["bilanco"], v["gelir"], v["nakit"], banka=banka)
    genel = to.genel_karne_puani(maddeler_)
    with st.expander("Mali tablo karnesi" + (f": {_sayi_tr(genel, 1)} / 5" if genel is not None else ": veri yetersiz")):
        if genel is None:
            st.caption(f"6 başlığın {to.hesaplanan_baslik(maddeler_)} tanesi hesaplanabildi, genel puan verilmedi."
                       + (" Banka, sigorta ve finans şirketlerinde başlıkların çoğu uygulanmaz." if banka else ""))
        karne_grafigi(maddeler_)
        try:
            sira = to.sektor_sirasi(kod, evren())
        except Exception:
            sira = {"olcular": []}
        if sira.get("olcular"):
            alt_baslik(f"{sira['sektor']} içinde sırası")
            tablo([[x["ad"], f"<b>{x['sira']}.</b> / {x['toplam']}"] for x in sira["olcular"]])
        st.caption("Şirketin son mali tablolarından basit eşiklerle hesaplanır. Üstteki puandan ayrıdır, onu değiştirmez.")


def hisse_dugmeleri(kod: str, hazir_zaman) -> None:
    try:
        favoriler = favorileri_yukle()
    except Exception:
        favoriler = []
    k1, k2 = st.container(key="hisse_dugmeler").columns(2)
    if kod in favoriler:
        k1.button("Favoriden çıkar", key=f"fav_rapor_{kod}", on_click=favori_cikar, args=(kod,),
                  use_container_width=True)
    else:
        k1.button("Favoriye ekle", key=f"fav_rapor_{kod}", on_click=favori_ekle, args=(kod,),
                  use_container_width=True)
    if hazir_zaman is not None:
        k2.button("Canlı güncelle", key=f"canli_btn_{kod}", on_click=_canli_guncelle, args=(kod,),
                  use_container_width=True)
    else:
        k2.button("Verileri yenile", key="yenile_hisse_ust", on_click=rapor.clear, use_container_width=True)
    bildirim_dugmesi(kod)
    if st.session_state.get("favori_hata"):
        st.error(st.session_state.pop("favori_hata"))


def _tl_kisa(v: float) -> str:
    return _sayi_tr(v, 0 if abs(v) >= 100 else 1 if abs(v) >= 10 else 2)


def hisse_raporu_goster(kod: str, r, hazir_zaman) -> None:
    """Hisse sayfası (22.12.2026 açık düzen; hazır ya da canlı veriyle aynı görünüm): fiyat, puan ve sonuç, adil değer,
    neden alınır / alınmaz, bilanço, fiyat ve seviyeler, haberler, diğer oranlar. Hepsi açık, kaydırarak okunur;
    yavaş ağ isteyen bölümler yerini ayırıp en son dolar, önemli kısım onları beklemez."""
    r = sr.rapor_guncelle(r)  # önbellekteki eski sürüm raporlarda yeni alanlar eksik olabilir
    dt = (r.skor or {}).get("deger_tuzagi") if isinstance(r.skor, dict) else None
    _hepsini_baslat((hisse_etiketleri, (kod, dt)), (kap_sinyali, (kod,)), (temel_veri, (kod, r.banka)),
                    (seviye_analizi, (kod,)), (sektor_ozeti, (kod,)), (hisse_haberleri, (kod, r.ad)),
                    (kap_bildirim_listesi, (kod,)), (fiyat_gecmisi_1y, (kod,)), (endeks_1y, ("XU100",)),
                    (dis_etken_serileri, ()), (kurum_raporlari, (kod,)), (bilanco_dosyasi, (kod, hisse_sektoru(kod))),
                    (dolar_serisi, (kod,)))
    fiyat = degisim = None
    try:
        fiyat, degisim = son_fiyat(kod)  # Bugün'deki favorilerle aynı kaynak (anlık); alınamazsa rapordaki kapanış
    except Exception:
        pass
    fiyat = fiyat or r.metrik.get("kapanis")
    hisse_basligi(kod, r.ad, fiyat, degisim, sr.kisa_alt_sektor(r.alt_sektor) or r.sektor)
    dogrulama_rozeti(kod)   # bozuk ya da eski veri ilk ekranda söylenir; tutarlıysa hiçbir şey yazmaz
    aralik = hisse_sonucu(kod, r, fiyat)
    neden_yeri = st.empty()
    hisse_dugmeleri(kod, hazir_zaman)

    yerler = {ad: st.container() for ad in ("bilanco", "borc", "ortak", "buyume", "fiyat", "dolar", "haber", "hareket", "kurum", "sektor", "sirket", "oran",
                                            "adil", "son")}
    isler = {"fiyat": lambda: fiyat_bolumu(kod, r, aralik),
             "oran": lambda: oranlar_bolumu(kod, r), "adil": lambda: _adil_aciklamasi(kod, r),
             "sirket": lambda: sirket_bolumu(kod, r), "son": lambda: hisse_sonu(kod, r, hazir_zaman),
             "haber": lambda: haber_bolumu(kod, r), "kurum": lambda: kurum_raporlari_bolumu(kod, r),
             "sektor": lambda: sektor_bolumu(kod), "hareket": lambda: hareket_bolumu(kod, r.ad),
             "dolar": lambda: dolar_bolumu(kod)}
    # Gerekçeler ve bilanço KAP'taki son raporu ister: hazırsa hemen, değilse sayfanın kalanı çizildikten sonra dolar
    yerler["neden"] = neden_yeri
    dosya = {"d": dosya_al(kod, hisse_sektoru(kod), DOSYA_ILK)}
    isler["neden"] = lambda: neden_bolumu(kod, r, aralik, fiyat, dosya["d"])
    isler["bilanco"] = lambda: bilanco_bolumu(kod, r, dosya["d"])
    isler["borc"] = lambda: borc_bolumu(dosya["d"])
    isler["ortak"] = lambda: ortak_bolumu(kod, dosya["d"])
    isler["buyume"] = lambda: buyume_bolumu(kod, fiyat, dosya["d"])
    once = ["neden", "bilanco", "borc", "ortak", "buyume"]
    sira = [*once, *(a for a in isler if a not in once)]
    if dosya["d"] is None:
        neden_yeri.caption("Son bilanço KAP'tan okunuyor…")
        sira = [*(a for a in isler if a not in once), "_bekle", *once]
    for ad in sira:
        if ad == "_bekle":
            dosya["d"] = dosya_al(kod, hisse_sektoru(kod))
            continue
        is_ = isler[ad]
        with yerler[ad].container():
            try:   # bir bölümdeki hata sayfanın geri kalanını düşürmesin
                is_()
            except Exception as e:
                print(f"[uyari] hisse {ad} {kod}: {type(e).__name__}: {e}", file=sys.stderr)
                st.caption("Bu bölüm şu an hesaplanamadı; sayfanın geri kalanı etkilenmez.")


def _adil_aciklamasi(kod: str, r) -> None:
    with st.expander("Adil değer nasıl hesaplanıyor"):
        adil_deger_bolumu(kod, r)


def hisse_sonu(kod: str, r, hazir_zaman) -> None:
    if r.uyarilar:
        with st.expander(f"Veri uyarıları ({len(r.uyarilar)})"):
            for u in r.uyarilar:
                st.warning(u)
    st.download_button("Raporu indir (.md)", sr.markdown(r), file_name=f"{kod}_rapor.md", use_container_width=True)
    st.caption((f"Hazır veri {hazir_zaman:%d.%m.%Y %H:%M}, hafta içi sabah ve akşam güncellenir; fiyat canlıdır. "
                if hazir_zaman is not None else "")
               + "Adil değer, beklenen büyüme, dolar fiyatı, toparlanma, teknik göstergeler, haberler, kurum tahminleri ve karne yalnız bilgidir; puanı ve listeleri "
                 "değiştirmez.")


def _gh_istek(token: str, yol: str, veri: dict | None = None) -> tuple[int, dict | None]:
    istek = urllib.request.Request(
        f"https://api.github.com/{yol}", data=json.dumps(veri).encode() if veri is not None else None,
        method="POST" if veri is not None else "GET",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(istek, timeout=20) as yanit:
        govde = yanit.read()
        return yanit.status, (json.loads(govde) if govde else None)


def github_tetikle(token: str, ayar: dict, is_akisi: str | None = None, girdi: dict | None = None) -> tuple[bool, str]:
    try:
        durum, _ = _gh_istek(token, f"repos/{ayar['repo']}/actions/workflows/{is_akisi or ayar['is_akisi']}/dispatches",
                             {"ref": ayar["dal"], **({"inputs": girdi} if girdi else {})})
        return durum == 204, f"HTTP {durum}"
    except Exception as e:
        return False, str(e)


@st.cache_data(ttl=30, show_spinner=False)
def son_calisma(token: str, repo: str, is_akisi: str) -> dict | None:
    """İş akışının son çalışması: durum (queued / in_progress / completed), sonuç, zaman."""
    try:
        _, veri = _gh_istek(token, f"repos/{repo}/actions/workflows/{is_akisi}/runs?per_page=1")
    except Exception:
        return None
    runs = (veri or {}).get("workflow_runs") or []
    if not runs:
        return None
    r = runs[0]
    return {"durum": r.get("status"), "sonuc": r.get("conclusion"), "zaman": r.get("created_at"), "url": r.get("html_url")}


RAPOR_IS_AKISLARI = [
    ("makro.yml", "Makro ve emtia raporları", "3–5 dakika"),
    ("haftalik.yml", "Tarama raporu", "yaklaşık 20 dakika"),
    ("geri_test.yml", "Geçmiş veri testi", "yaklaşık 10 dakika"),
]
CALISMA_DURUMU = {"queued": "⏳ sırada", "in_progress": "çalışıyor", "waiting": "⏳ bekliyor", "pending": "⏳ bekliyor"}


def _calisma_metni(c: dict | None) -> str:
    if not c:
        return "Son çalışma bilgisi yok."
    if c["durum"] != "completed":
        return f"Şu an {CALISMA_DURUMU.get(c['durum'], c['durum'])}."
    zaman = ""
    try:
        zaman = datetime.fromisoformat(str(c["zaman"]).replace("Z", "+00:00")).astimezone().strftime("%d.%m.%Y %H:%M")
    except ValueError:
        pass
    sonuc = "✅ başarılı" if c.get("sonuc") == "success" else f"⚠️ {c.get('sonuc') or 'bilinmiyor'}"
    return f"Son çalışma {zaman}: {sonuc}."


def rapor_yenile_bolumu() -> None:
    """Sahip için: raporları GitHub'da şimdi yeniden üret."""
    if not sahip_mi():
        return
    token, ayar = _sir("GITHUB_TOKEN"), sr.ayarlari_oku()["github"]
    with st.expander("Raporları şimdi yenile"):
        if not token:
            st.caption("Bu düğmeler için Streamlit ayarlarına GITHUB_TOKEN eklenmeli (README'de anlatılıyor).")
            return
        for dosya, ad, sure in RAPOR_IS_AKISLARI:
            c = son_calisma(token, ayar["repo"], dosya)
            calisiyor = bool(c and c["durum"] != "completed")
            k1, k2 = st.columns([3, 2])
            k1.markdown(f"**{ad}**  \n<span class='kucuk'>{_calisma_metni(c)} Süre: {sure}.</span>",
                        unsafe_allow_html=True)
            if k2.button("Şimdi yenile", key=f"yenile_{dosya}", disabled=calisiyor, use_container_width=True):
                ok, mesaj = github_tetikle(token, ayar, dosya)
                son_calisma.clear()
                if ok:
                    st.success(f"{ad} başlatıldı. Rapor {sure} içinde güncellenir; sonra bu sayfayı yenileyin.")
                elif "403" in mesaj:
                    st.error("İzin yok: GitHub token'ına 'Actions: Read and write' izni eklenmeli.")
                else:
                    st.error(f"Başlatılamadı: {mesaj}")
        st.caption("Raporlar bitince GitHub'a yazılır, uygulama birkaç dakika içinde yeni hâlini gösterir.")


def tarama_kartlari(df: pd.DataFrame) -> None:
    from src import tarama

    e = sr.ayarlari_oku()["kriter_karari"]
    if len(df) > 40:
        st.caption(f"{len(df)} hisseden ilk 40'ı gösteriliyor; tamamı aşağıdaki tabloda.")
    for _, s in df.head(40).iterrows():
        if not s["on_filtre"]:
            durum = "elendi"
        elif pd.isna(s["skor"]) or (s["veri_kapsami"] or 0) < e["min_veri_kapsami"]:
            durum = "veri_yok"
        elif s["skor"] >= e["uygun_skor"]:
            durum = "uygun"
        elif s["skor"] >= e["sinirda_skor"]:
            durum = "sinirda"
        else:
            durum = "uygun_degil"
        skor = "–" if pd.isna(s["skor"]) else f"{s['skor']:.2f}"
        yorum = tarama.hisse_yorumu(s).split(":** ", 1)[-1]
        uyarilar = sr.skor_uyarilari(s.to_dict())
        if s.get("tedbir") is True:
            uyarilar.append("Borsa tedbiri (VBTS) var")
        dk = dogrulama_kaydi(s["kod"])
        if dk and dk.get("durum") in ("şüpheli", "eski"):
            uyarilar.append("Veri şüpheli: kaynaklar farklı fiyat veriyor" if dk["durum"] == "şüpheli"
                            else "Fiyat eski olabilir")
        if isinstance(s.get("geri_alim"), str) and s["geri_alim"]:
            yorum += f"<br>{s['geri_alim']}"
        oyn = pd.to_numeric(s.get("oynaklik"), errors="coerce")
        if pd.notna(oyn):
            yorum += f"<br>Yıllık oynaklık %{oyn * 100:.0f} (bilgi)"
        for n in veri_notlari(s.to_dict()):
            yorum += f"<br>{n}"
        if uyarilar:
            yorum += "<br>⚠️ " + "<br>⚠️ ".join(uyarilar)
        if isinstance(s.get("etiket"), str) and s["etiket"]:
            adlar = [e.strip() for e in s["etiket"].split(",") if e.strip()]
            if "Düşen bıçak" in adlar:
                yorum += ("<br><span style='color:#c62828;font-weight:700'>Düşen bıçak: fiyat ve kâr birlikte "
                          "geriliyor, ucuz görünse de düşüş sürebilir. Takip listesine ve sepete girmez.</span>")
            yorum += "<br>" + " ".join(
                f"<span class='etiket'>{'<b>' if j == 0 else ''}{e}{'</b>' if j == 0 else ''}</span>"
                for j, e in enumerate(adlar))
        is_sektoru = sr.kisa_alt_sektor(tarama_alt_sektor().get(str(s["kod"]).upper())) or s.get("sektor")
        sektor = f" · {is_sektoru}" if isinstance(is_sektoru, str) else ""
        if isinstance(s.get("bolum"), str):
            sektor += f" · {s['bolum']}"
        kart(durum, f"{s['kod']} · skor {skor}{sektor}", yorum)
        rapor_dugmesi(s["kod"], f"tr_{s['kod']}")


def sekme_takip() -> None:
    """Listeler > Takip listesi: haftalık dondurulmuş liste (dokununca hisse açılır) ve isteğe bağlı canlı liste."""
    tarih, hepsi = kriter_listesi()
    uyanlar = sorted((u for u in hepsi if not u.get("cikarildi")), key=lambda u: -(u.get("skor") or 0))
    cikanlar = [u["kod"] for u in hepsi if u.get("cikarildi") == "düşen bıçak"]
    supheli = [u["kod"] for u in hepsi if u.get("cikarildi") == "rakamı doğrulanamadı"]
    bolum("Takip listesi", f"{len(uyanlar)} hisse, {tarih} taraması" if hepsi else "")
    if not hepsi:
        st.info("Henüz kayıtlı tüm BIST taraması yok. Haftalık tarama her pazartesi çalışır; sayfanın altındaki "
                "Tarama bölümünden tüm BIST'i kendin de tarayabilirsin.")
    else:
        esik = sr.ayarlari_oku()["kriter_karari"]["uygun_skor"]
        fiyat, deg, gun = _hisse_fiyatlari()
        satirlar = [{"kod": u["kod"], "puan": u["skor"], "fiyat": fiyat.get(u["kod"]), "degisim": deg.get(u["kod"])}
                    for u in uyanlar]
        hisse_satirlari("takip", satirlar[:TAKIP_ILK], gun)
        if len(satirlar) > TAKIP_ILK:
            with st.expander(f"Listenin kalanı ({len(satirlar) - TAKIP_ILK} hisse)"):
                hisse_satirlari("takip2", satirlar[TAKIP_ILK:], gun)
        st.caption(f"Puanı {_sayi_tr(esik, 1)} ve üstü olanlar; puanlar tarama gününün."
                   + (" Çıkarıldı (düşen bıçak): " + ", ".join(cikanlar) + "." if cikanlar else ""))
        if supheli:
            st.warning("Rakamı KAP raporuyla doğrulanamadığı için listede değil: " + ", ".join(supheli)
                       + ". Düzelince kendiliğinden geri gelir.")
    canli_liste_bolumu()


def hareket_satirlari(d: pd.DataFrame) -> list:
    return [[f"<b>{kod}</b>", _sayi_tr(x["fiyat"]), fark_html(x["degisim"]), _sayi_tr(x["islem_tl"] / 1e6, 0)]
            for kod, x in d.iterrows()]


def sekme_tarama() -> None:
    bolum("Tarama")
    st.caption("Takip listesindeki ya da senin yazdığın hisseleri bugünkü verilerle skor kartıyla puanlar.")
    liste = takip_listesi()
    if not liste:
        st.info("Henüz kayıtlı tüm BIST taraması yok. Aşağıdan tüm BIST'i tarayabilir ya da kendi kodlarınızı yazabilirsiniz.")
    ek = st.text_input("Kendi eklemek istediğiniz kodlar (isteğe bağlı)", placeholder="ör. ASELS, BIMAS",
                       key="tarama_ek_kodlar")
    kodlar = tuple(dict.fromkeys(liste + [k.strip().upper() for k in ek.replace(";", ",").split(",") if k.strip()]))

    calistir = None
    suruyor = bool((tarama_isi() or {}).get("durum") == "calisiyor")
    if st.button(f"Takip listesini tara ({len(kodlar)} hisse)", type="primary", use_container_width=True,
                 disabled=not kodlar or suruyor):
        calistir = kodlar
    if st.button("Tüm BIST'i tara (5–15 dakika sürer)", use_container_width=True, disabled=suruyor):
        calistir = TUM_BIST
    if calistir:
        tarama_baslat(calistir)
    is_ = tarama_isi()
    if is_ and is_["durum"] == "bitti" and st.session_state.get("tarama_gosterilen") != is_["bitis"]:
        st.session_state["tarama_sonucu"] = (is_["df"], datetime.fromtimestamp(is_["bitis"], TR_SAAT)
                                             .strftime("%d.%m.%Y %H:%M"))
        st.session_state["tarama_gosterilen"] = is_["bitis"]
    elif is_ and is_["durum"] == "hata" and st.session_state.get("tarama_gosterilen") != is_["bitis"]:
        st.session_state["tarama_gosterilen"] = is_["bitis"]
        st.error(f"Tarama yarıda kaldı: {is_['hata']}. Veri sitelerinden biri yanıt vermemiş olabilir; "
                 "birkaç dakika sonra tekrar deneyin.")
    if is_ and is_["durum"] == "calisiyor":
        tarama_ilerlemesi()
        if is_.get("onizleme") is not None:
            on_df, on_zaman = is_["onizleme"]
            st.info(f"Canlı tarama bitene kadar {pd.Timestamp(on_zaman).strftime('%d.%m %H:%M')} tarihli hazır puanlar "
                    f"gösteriliyor ({len(on_df)} hisse). Tarama bitince kendiliğinden güncellenir.")
            tarama_kartlari(on_df)
    sonuc = None if is_ and is_["durum"] == "calisiyor" and is_.get("onizleme") is not None \
        else st.session_state.get("tarama_sonucu")
    if sonuc is None and is_ and is_["durum"] == "bitti":  # yeni oturum (sayfa yenilendi): son sonucu göster
        sonuc = (is_["df"], datetime.fromtimestamp(is_["bitis"], TR_SAAT).strftime("%d.%m.%Y %H:%M"))
    if sonuc:
        df, zaman = sonuc
        st.success(f"Son tarama · {zaman} · {len(df)} hisse")
        atlanan = list(getattr(df, "attrs", {}).get("atlanan") or [])
        if atlanan:
            st.warning(f"Şu hisselerin verisi zamanında gelmedi, bu taramada yok: {', '.join(atlanan)}. "
                       "Bir sonraki taramada yeniden denenir.")
        uyeler = endeks_filtresi("tarama_endeks")
        if uyeler is not None:
            df = df[df["kod"].astype(str).str.upper().isin(uyeler)]
            st.caption(f"Süzülen: {len(df)} hisse")
        tarama_kartlari(df)
        from src import tarama

        with st.expander("Tablo görünümü"):
            st.dataframe(tarama.okunur_tablo(df), hide_index=True, use_container_width=True,
                         column_config={tarama.OYNAKLIK_BASLIK: st.column_config.TextColumn(
                             tarama.OYNAKLIK_BASLIK, help=tarama.OYNAKLIK_ACIKLAMA)})
            if "oynaklik" in df:
                st.caption(f"{tarama.OYNAKLIK_BASLIK}: {tarama.OYNAKLIK_ACIKLAMA}")

    if not sahip_mi():
        return
    token, ayar = _sir("GITHUB_TOKEN"), sr.ayarlari_oku()["github"]
    with st.expander("GitHub'da çalıştır ve rapor olarak kaydet"):
        if not token:
            st.caption("Bu düğme için Streamlit ayarlarına GITHUB_TOKEN eklenmeli (README'de anlatılıyor). "
                       "Yukarıdaki düğme token olmadan da çalışır.")
        elif st.button("GitHub taramasını başlat", use_container_width=True):
            ok, mesaj = github_tetikle(token, ayar)
            (st.success if ok else st.error)(
                "Başlatıldı. GitHub tüm BIST'i tarar ve sonucu Diğer › Raporlar'a kaydeder; son çalışmalar "
                "30 dakika ile 2 saat sürdü." if ok else f"Başlatılamadı: {mesaj}")


# ---------------------------------------------------------------- özet: piyasa, favoriler

def _yon(v) -> str:
    return "yukari" if isinstance(v, (int, float)) and v > 0 else ("asagi" if isinstance(v, (int, float)) and v < 0 else "")


def _sayi_tr(v, basamak: int = 2) -> str:
    if not isinstance(v, (int, float)) or pd.isna(v):
        return "–"
    return f"{v:,.{basamak}f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------- özet: canlı piyasa verisi (arka planda tazelenir)

PIYASA_TAZE_SN = 5 * 60      # kutular ve kapı bu kadar eskiyince arka planda yeniden alınır
PIYASA_EKRAN_SN = 60         # sayfa açıkken kutular bu aralıkla kendiliğinden yeniden çizilir (sayfa yenilenmeden)


@st.cache_resource(show_spinner=False)
def _piyasa_durum() -> dict:
    """Tüm oturumların paylaştığı son piyasa verisi (kutular, BIST 30/Yıldız, kapı).

    11.12.2026: kutular her biri ayrı önbellekte (15 dk, kapı 30-90 dk, borsapy 1 saat) tutuluyordu; süre dolunca
    sayfayı açan kişi 10 isteğin sırayla bitmesini bekliyor, kapıdaki BIST 100 ile kutudaki BIST 100 farklı
    anlarda alındığı için farklı çıkıyordu. Artık hepsi aynı anda, arka planda, birlikte tazelenir."""
    return {"veri": None, "zaman": 0.0, "is": None, "kilit": threading.Lock()}


def _piyasa_topla() -> dict:
    from src import piyasa, teknik, veri

    def endeks_cek():
        try:
            df = veri.endeks_gecmisi("XU100", "1y")
            return df if isinstance(df, pd.DataFrame) and not df.empty else None
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="piyasa_ozet") as havuz:
        f_endeks, f_ek = havuz.submit(endeks_cek), havuz.submit(ek_endeks_kutulari)
        endeks = f_endeks.result()
        try:
            kutular = piyasa.ozet(endeks=endeks["Close"]) if endeks is not None else piyasa.ozet()
        except TypeError:  # endeks almayan eski/sahte sürüm
            kutular = piyasa.ozet()
        try:
            ek = f_ek.result()
        except Exception:
            ek = []
    return {"kutular": kutular, "ek": ek, "kapi": teknik.piyasa_durumu(endeks), "endeks": endeks}


def _piyasa_cek(durum: dict) -> None:
    try:
        veri = _piyasa_topla()
        if veri.get("kutular") or veri.get("endeks") is not None:
            durum["veri"], durum["zaman"] = veri, time.time()
    except Exception as e:
        print(f"[uyari] piyasa özeti: {type(e).__name__}: {e}", file=sys.stderr)


def piyasa_verisi(bekle: float = 10.0, zorla: bool = False) -> dict:
    """{kutular, ek, kapi, endeks, zaman}. Eskiyse arka planda yeniler ve beklemeden eldekini verir;
    hiç veri yoksa (uygulama yeni başladı) en fazla `bekle` sn bekler. zorla: tazelemeyi şimdi başlat ve bekle."""
    durum = _piyasa_durum()
    if "pytest" in sys.modules:  # testlerde iş parçacığı yok: sahte veri her seferinde aynı akışta okunur
        _piyasa_cek(durum)
        return {**(durum["veri"] or {}), "zaman": durum["zaman"]}
    with durum["kilit"]:
        eski = zorla or time.time() - durum["zaman"] > PIYASA_TAZE_SN
        is_ = durum["is"]
        if eski and (is_ is None or not is_.is_alive()):
            is_ = durum["is"] = threading.Thread(target=_piyasa_cek, args=(durum,), name="piyasa", daemon=True)
            is_.start()
    if (durum["veri"] is None or zorla) and is_ is not None and bekle > 0:
        is_.join(bekle)
    return {**(durum["veri"] or {}), "zaman": durum["zaman"]}


def piyasa_ozeti() -> list[dict] | None:
    return piyasa_verisi().get("kutular")


# ---------------------------------------------------------------- özet: küresel piyasa kartı (yalnız bilgi)

KURESEL_TAZE_SN = 15 * 60


@st.cache_resource(show_spinner=False)
def _kuresel_durum() -> dict:
    """Tüm oturumların paylaştığı son küresel veri; arka planda tazelenir, sayfa beklemez."""
    return {"veri": None, "zaman": 0.0, "is": None, "kilit": threading.Lock()}


def _kuresel_cek(durum: dict) -> None:
    try:
        from src import kuresel

        veri = kuresel.topla()
        if veri:
            durum["veri"], durum["zaman"] = veri, time.time()
            yerel_kaydet("ortak_kuresel", veri)
    except Exception as e:
        print(f"[uyari] küresel kart: {type(e).__name__}: {e}", file=sys.stderr)


def kuresel_veri(bekle: float = 8.0) -> tuple[list[dict] | None, bool]:
    """(satırlar, canlı mı). Tazelik geçtiyse arka planda yeniler; hiç veri yoksa en fazla `bekle` sn bekler,
    olmazsa hazır paketteki (Actions) son kaydı verir."""
    durum = _kuresel_durum()
    if "pytest" in sys.modules:  # testlerde iş parçacığı yok: sahte veri test bitmeden, aynı akışta okunur
        _kuresel_cek(durum)
        return durum["veri"], bool(durum["veri"])
    with durum["kilit"]:
        eski = time.time() - durum["zaman"] > KURESEL_TAZE_SN
        is_ = durum["is"]
        if eski and (is_ is None or not is_.is_alive()):
            is_ = durum["is"] = threading.Thread(target=_kuresel_cek, args=(durum,), name="kuresel", daemon=True)
            is_.start()
    if durum["veri"] is None and is_ is not None and bekle > 0:
        is_.join(bekle)
    if durum["veri"]:
        return durum["veri"], True
    hazir = hazir_kayit("ortak_kuresel")
    return (hazir[0], False) if hazir is not None and hazir[0] else (None, False)


def _kuresel_deger(k: dict) -> str:
    ad, v = str(k.get("ad", "")), k.get("deger")
    if k.get("tur") == "faiz":
        return "%" + _sayi_tr(v, 2)
    basamak = 4 if ad == "EUR/USD" or "/TL" in ad else (0 if ad.startswith(("Bitcoin", "Nikkei")) else 2)
    return _sayi_tr(v, basamak)


def _kuresel_degisim(k: dict) -> tuple[str, str]:
    if k.get("tur") == "faiz":
        bp = k.get("degisim_bp")
        if not isinstance(bp, (int, float)) or pd.isna(bp):
            return "–", ""
        yon = _yon(round(bp, 1))
        return ("−" if yon == "asagi" else "+" if yon else "") + f"{abs(bp):.0f} bp", yon
    return fark_metni(k.get("degisim")), _yon(k.get("degisim"))


def kuresel_karti(gosterilen: set[str] = frozenset(), yalniz: list[str] | None = None,
                  baslik: str = "Dünya piyasaları") -> None:
    """Piyasa > Dünya piyasaları (borsalar, dolar endeksi, faizler) ve `yalniz` verilirse Emtia'nın metal ve parite
    tablosu. `gosterilen` başka yerde duran kalemlerdir, burada yinelenmez. Skora girmez."""
    bolum(baslik)
    try:
        from src.kuresel import GRUPLAR
        veri, canli = kuresel_veri()
    except Exception as e:
        print(f"[uyari] küresel kart: {type(e).__name__}: {e}", file=sys.stderr)
        veri = None
    if not veri:
        st.caption("Küresel piyasa verisi şu an alınamadı; birkaç dakika sonra sayfayı yenileyin.")
        return
    try:
        from src.kuresel import risk_havasi
        if yalniz is None and (hava := risk_havasi(veri)):
            st.markdown(hava.replace("Genel hava", "**Genel hava**", 1))
    except Exception as e:
        print(f"[uyari] risk havası: {type(e).__name__}: {e}", file=sys.stderr)
    satirlar = []
    for grup in GRUPLAR:
        for k in veri:
            ad = str(k.get("ad", ""))
            if k.get("grup") != grup or ad in gosterilen or (yalniz is not None and ad not in yalniz):
                continue
            deg, yon = _kuresel_degisim(k)
            satirlar.append([k.get("ad", ""), f"<b>{_kuresel_deger(k)}</b>",
                             deg if k.get("tur") == "faiz" else
                             f"<span class='{ {'yukari': 'artis', 'asagi': 'dusus'}.get(yon, 'sonuk') }'>{deg}</span>"])
    if not satirlar:
        st.caption("Bu kalemler şu an alınamadı; birkaç dakika sonra sayfayı yenileyin.")
        return
    tablo(satirlar, ["", "Değer", "Bugün"])
    zamanlar = [k["zaman"] for k in veri if isinstance(k.get("zaman"), datetime)]
    son = f" Son veri: {max(zamanlar):%d.%m.%Y}." if zamanlar else ""
    st.caption("Günlük değişim önceki kapanışa göre" + ("; faizlerde baz puan (bp)." if yalniz is None else ".") + son
               + ("" if canli else " Canlı veri alınamadı; sabah ve akşam hazırlanan kayıt."))


ENDEKS_FILTRELERI = {"BIST 30": "XU030", "BIST 100": "XU100", "Yıldız Pazar": "XYLDZ"}


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def endeks_uyeleri(endeks: str) -> list[str]:
    from src import evren

    hazir = hazir_kayit(f"ortak_endeks_{endeks}")
    if hazir is not None and hazir[0]:
        return list(hazir[0])
    return sorted(evren.endeks_uyeleri(endeks))


def endeks_filtresi(anahtar: str) -> set[str] | None:
    """Tümü / BIST 30 / BIST 100 / Yıldız Pazar seçimi. Tümü ya da liste alınamazsa None (süzme yok)."""
    secim = st.segmented_control("Endeks", ["Tümü", *ENDEKS_FILTRELERI], default="Tümü", key=anahtar,
                                 label_visibility="collapsed") or "Tümü"
    if secim == "Tümü":
        return None
    try:
        uyeler = set(endeks_uyeleri(ENDEKS_FILTRELERI[secim]))
    except Exception:
        uyeler = set()
    if not uyeler:
        st.caption(f"{secim} listesi şu an alınamadı; süzme uygulanmadı.")
        return None
    return uyeler


def endeks_rozetleri(kod: str) -> str:
    """Hissenin üyesi olduğu endeks/pazar: 'BIST 30 · BIST 100 · Yıldız Pazar'."""
    adlar = []
    for ad, endeks in ENDEKS_FILTRELERI.items():
        try:
            if kod.upper() in endeks_uyeleri(endeks):
                adlar.append(ad)
        except Exception:
            continue
    return " · ".join(adlar)


def ek_endeks_kutulari() -> list[dict]:
    """BIST 30 ve BIST Yıldız kutuları (piyasa özetinde yoksa)."""
    from src import veri
    sonuc = []
    for ad, kod in (("BIST 30", "XU030"), ("BIST Yıldız", "XYLDZ")):
        try:
            k = veri.endeks_gecmisi(kod, "5d")["Close"].dropna()
        except Exception:
            continue
        if len(k):
            sonuc.append({"ad": ad, "deger": float(k.iloc[-1]),
                          "degisim_gun": float(k.iloc[-1] / k.iloc[-2] - 1) if len(k) >= 2 else None})
    return sonuc


def _eski_etiketi(k: dict) -> str:
    """Kaynak bugünün verisini vermediyse kutuda verinin gününü yazar (eski rakam canlı sanılmasın)."""
    if not k.get("eski") or not k.get("zaman"):
        return ""
    try:
        return f'{pd.Timestamp(k["zaman"]).strftime("%d.%m")} verisi'
    except Exception:
        return "eski veri"


BUGUN_FIYATLAR = ["BIST 100", "Dolar/TL", "Gram altın"]   # Bugün > Piyasa özeti: üç satır
# Emtia sayfasının kalemleri, bu sırayla; Piyasa'da yalnız endeksler kalır (22.12.2026)
EMTIA_DOVIZ = ["Gram altın", "Ons altın ($)", "Gram gümüş", "Ons gümüş ($)", "Brent petrol ($)", "Dolar/TL", "Euro/TL"]
EMTIA_EK = ["Platin ($)", "Paladyum ($)", "Altın/gümüş oranı", "EUR/USD"]   # küresel kayıttan, Emtia'nın ikinci tablosu


def fiyat_tablosu(d: dict | None, yalniz: list[str] | None = None, haric: list[str] = ()) -> list[str]:
    """Endeks, döviz, altın ve petrol fiyatları tek tabloda; döner: gösterilen adlar. Kaynak bugünün verisini
    vermediyse değişim yerine verinin günü yazar (eski rakam canlı sanılmasın, 11.12.2026)."""
    veri = list((d or {}).get("kutular") or [])
    if not veri:
        st.caption("Piyasa fiyatları (BIST 100, dolar, euro, altın, gümüş, Brent) şu an alınamadı; birkaç dakika içinde "
                   "kendiliğinden gelir.")
        return []
    mevcut = {str(k.get("ad", "")).lower() for k in veri}
    yer = next((i for i, k in enumerate(veri) if "100" in str(k.get("ad", ""))), -1) + 1
    veri[yer:yer] = [k for k in ((d or {}).get("ek") or []) if str(k.get("ad", "")).lower() not in mevcut]
    if yalniz is not None:
        veri = sorted((k for k in veri if str(k.get("ad", "")) in yalniz), key=lambda k: yalniz.index(str(k["ad"])))
    veri = [k for k in veri if str(k.get("ad", "")) not in haric]
    satirlar = []
    for k in veri:
        ad, eski = str(k.get("ad", "")), _eski_etiketi(k)
        satirlar.append([ad, f"<b>{_sayi_tr(k.get('deger'), 4 if '/' in ad else 2)}</b>",
                         f"<span class='sonuk'>{eski}</span>" if eski else fark_html(k.get("degisim_gun"))])
    tablo(satirlar, ["", "Fiyat", "Bugün"])
    return [s[0] for s in satirlar]


# Kutu adı -> (kaynak, kod). "turet": gram altın ve dolardan türetilen ons ($)
PIYASA_KAYNAK = {
    "BIST 100": ("endeks", "XU100"), "BIST 30": ("endeks", "XU030"), "BIST Yıldız": ("endeks", "XYLDZ"),
    "Dolar/TL": ("fx", "USD"), "Euro/TL": ("fx", "EUR"), "Gram altın": ("fx", "gram-altin"),
    "Ons altın ($)": ("turet", "ons"), "Gram gümüş": ("fx", "gram-gumus"), "Ons gümüş ($)": ("turet", "ons-gumus"),
    "Brent petrol ($)": ("fx", "BRENT"),
}
TURET_GRAM = {"ons": "Gram altın", "ons-gumus": "Gram gümüş"}  # türetilen ons ($) -> kutudaki gram (TL) kalemi
GRAFIK_DONEMLERI = {"1 hafta": 7, "1 ay": 31, "3 ay": 92, "6 ay": 183, "1 yıl": 366}


def _piyasa_serisi_al(kaynak: str, kod: str) -> pd.Series:
    import borsapy as bp

    if kaynak == "turet":
        from src.piyasa import ons_turet

        g, u = piyasa_gecmisi(TURET_GRAM[kod]), piyasa_gecmisi("Dolar/TL")
        if g is None or u is None:
            return pd.Series(dtype=float)
        return ons_turet(g, u)
    if kaynak == "fx":  # kutuyla aynı kaynak (TradingView, yedek canlidoviz): grafiğin son noktası kutuyu tutsun
        from src.piyasa import _seri

        return _seri("fx", kod, "1y")
    nesne = bp.Index(kod)
    df = nesne.history(period="1y")
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df["Close"].dropna()


@st.cache_data(ttl=900, show_spinner=False)
def piyasa_gecmisi(ad: str) -> pd.Series | None:
    """Kutudaki kalemin son 1 yıllık kapanışları (alınamazsa None)."""
    if ad not in PIYASA_KAYNAK:
        return None
    try:
        s = _piyasa_serisi_al(*PIYASA_KAYNAK[ad])
    except Exception:
        return None
    return s if isinstance(s, pd.Series) and not s.empty else None


def piyasa_grafigi(seri: pd.Series, basamak: int) -> None:
    import altair as alt

    df = pd.DataFrame({"tarih": seri.index, "deger": seri.values})
    alt_s, ust_s = float(df["deger"].min()), float(df["deger"].max())
    pay = (ust_s - alt_s) * 0.08 or abs(ust_s) * 0.01 or 1
    renk = "#1f9d55" if seri.iloc[-1] >= seri.iloc[0] else "#d64545"
    bicim = "%d.%m" if (seri.index[-1] - seri.index[0]).days <= 92 else "%m.%Y"
    x = alt.X("tarih:T", title=None, axis=alt.Axis(format=bicim, labelOverlap=True, tickCount=5))
    y = alt.Y("deger:Q", title=None, scale=alt.Scale(domain=[alt_s - pay, ust_s + pay], nice=False),
              axis=alt.Axis(labelExpr="replace(replace(replace(format(datum.value, '"
                                      + (",.0f" if ust_s - alt_s >= 20 else f",.{basamak}f")
                                      + "'), /,/g, '_'), '.', ','), /_/g, '.')"))   # 6,120.5 değil 6.120,5
    df["etiket"] = [f"{t:%d.%m.%Y} · {_sayi_tr(float(v), basamak)}" for t, v in zip(pd.to_datetime(df["tarih"]), df["deger"])]
    cizgi = alt.Chart(df).mark_line(color=renk, strokeWidth=2).encode(x=x, y=y)
    grafik = alt.layer(cizgi, *dokun_katmanlari(df, x, "tarih", y, nokta_rengi=renk)).properties(height=240)
    grafik_goster(grafik)


def piyasa_grafik_bolumu(adlar: list[str], anahtar: str = "piyasa_grafik") -> None:
    """Seçilen kalemin 1 hafta - 1 yıl grafiği; ilk kalem açık gelir."""
    adlar = [a for a in adlar if a in PIYASA_KAYNAK]
    if not adlar:
        return
    bolum("Grafik")
    secim = st.selectbox("Kalem", adlar, key=f"{anahtar}_secim", label_visibility="collapsed") or adlar[0]
    donem = st.segmented_control("Dönem", list(GRAFIK_DONEMLERI), default="1 ay", key=f"{anahtar}_donem",
                                 label_visibility="collapsed") or "1 ay"
    with st.spinner(f"{secim} geçmişi alınıyor…"):
        seri = piyasa_gecmisi(secim)
    if seri is None:
        st.caption(f"{secim} için geçmiş veri şu an alınamadı.")
        return
    seri = seri[seri.index >= seri.index[-1] - pd.Timedelta(days=GRAFIK_DONEMLERI[donem])]
    if len(seri) < 2:
        st.caption("Bu dönem için yeterli veri yok.")
        return
    basamak = 4 if "/" in secim else 2
    st.markdown(f"**{secim}**, {donem}: {fark_html(float(seri.iloc[-1] / seri.iloc[0] - 1))}. "
                f"En düşük {_sayi_tr(float(seri.min()), basamak)}, en yüksek {_sayi_tr(float(seri.max()), basamak)}.",
                unsafe_allow_html=True)
    piyasa_grafigi(seri, basamak)
    st.caption(f"Son veri: {seri.index[-1]:%d.%m.%Y}. Günlük kapanışlar.")


def favori_depo():
    from src import portfoy_kayit as pk

    token, yollar = _sir("GITHUB_TOKEN"), kullanici_yollari()
    if not token or not yollar:
        return None
    repo, dal = pk.kisisel_repo(sr.ayarlari_oku()["github"])
    return pk.GitHubDeposu(token, repo, dal, yol=yollar[1])


def favorileri_yukle() -> list[str]:
    from src import portfoy_kayit as pk

    if "favoriler" not in st.session_state:
        depo = favori_depo()
        try:
            if depo:
                metin, sha = depo.ham_oku()
                st.session_state["favori_sha"] = sha
                st.session_state["favoriler"] = pk.favori_ayristir(metin)
            else:
                st.session_state["favoriler"] = pk.favori_yerel_oku() if sahip_mi() else []
        except Exception as e:
            st.warning(f"Favoriler okunamadı: {e}")
            st.session_state["favoriler"] = []
    return st.session_state["favoriler"]


def favorileri_kaydet(kodlar: list[str], mesaj: str) -> None:
    from src import portfoy_kayit as pk

    depo = favori_depo()
    if depo:
        try:
            st.session_state["favori_sha"] = depo.ham_yaz(pk.favori_metni(kodlar), st.session_state.get("favori_sha"), mesaj)
        except RuntimeError:  # başka yerden değişmişse tazele ve tekrar dene
            _, sha = depo.ham_oku()
            st.session_state["favori_sha"] = depo.ham_yaz(pk.favori_metni(kodlar), sha, mesaj)
    st.session_state["favoriler"] = kodlar


# ---------------------------------------------------------------- telefon bildirimleri (src/bildirim.py)

def bildirim_depo():
    """Yalnız uygulama sahibi: liste gizli repoda, bildirimi GitHub'daki iş gönderir. Token yoksa None."""
    from src import portfoy_kayit as pk

    ayar = sr.ayarlari_oku()["github"]
    if not sahip_mi() or not _sir("GITHUB_TOKEN") or not ayar.get("kisisel_repo"):
        return None
    return pk.GitHubDeposu(_sir("GITHUB_TOKEN"), *pk.kisisel_repo(ayar), yol=pk.BILDIRIM_YOL)


def bildirim_yukle() -> dict | None:
    """Ayar {acik, esik, hisseler, kod}; okunamazsa None (o zaman kayıt da yapılmaz, liste silinmesin)."""
    from src import portfoy_kayit as pk

    if "bildirim" not in st.session_state:
        depo = bildirim_depo()
        if depo is None:
            return None
        try:
            metin, sha = depo.ham_oku()
            st.session_state["bildirim"], st.session_state["bildirim_sha"] = pk.bildirim_ayristir(metin), sha
        except Exception as e:
            print(f"[uyari] bildirim ayarı: {type(e).__name__}", file=sys.stderr)
            return None
    return st.session_state["bildirim"]


def bildirim_degistir(degisim) -> None:
    """degisim(ayar) -> yeni ayar. Önce güncel dosya okunur: başka cihazdan eklenen hisse silinmez."""
    from src import portfoy_kayit as pk

    depo = bildirim_depo()
    if depo is None:
        return
    try:
        metin, sha = depo.ham_oku()
        yeni = pk.bildirim_dogrula(degisim(pk.bildirim_ayristir(metin)))
        st.session_state["bildirim_sha"] = depo.ham_yaz(pk.bildirim_metni(yeni), sha, "Bildirim ayarı")
        st.session_state["bildirim"] = yeni
    except Exception as e:
        st.session_state["bildirim_hata"] = f"Kaydedilemedi: {e}"


def bildirim_ekle(kodlar: list[str]) -> None:
    bildirim_degistir(lambda a: {**a, "hisseler": [*a["hisseler"], *kodlar]})


def bildirim_cikar(kod: str) -> None:
    bildirim_degistir(lambda a: {**a, "hisseler": [k for k in a["hisseler"] if k != kod]})


def _bildirim_secimden_ekle() -> None:
    secim = st.session_state.get("bildirim_ara")
    st.session_state["bildirim_ara"] = None
    if secim:
        bildirim_ekle([_secimden_kod(secim)])


def _bildirim_esik_kaydet() -> None:
    esik = float(st.session_state["bildirim_esik"])
    bildirim_degistir(lambda a: {**a, "esik": esik})


def _bildirim_ac_kapa() -> None:
    acik = bool(st.session_state["bildirim_acik"])
    bildirim_degistir(lambda a: {**a, "acik": acik})


def bildirim_dugmesi(kod: str) -> None:
    """Hisse sayfası: telefona bildirim ekle / çıkar (yalnız sahip)."""
    if not sahip_mi():
        return
    a = bildirim_yukle()
    if a is None:
        return
    if st.session_state.get("bildirim_hata"):
        st.error(st.session_state.pop("bildirim_hata"))
    if kod in a["hisseler"]:
        st.button("Bildirimi kapat", key=f"bil_rapor_{kod}", on_click=bildirim_cikar, args=(kod,), use_container_width=True)
    else:
        st.button("Bildirim gelsin", key=f"bil_rapor_{kod}", on_click=bildirim_ekle, args=([kod],), use_container_width=True,
                  help="Sert fiyat hareketinde ve yeni KAP bildiriminde telefonuna Telegram mesajı gelir")


@st.cache_data(ttl=60, show_spinner=False)
def telegram_bagli_mi() -> bool | None:
    from src import bildirim, portfoy_kayit as pk

    try:
        depo = bildirim_depo()
        metin, _ = pk.GitHubDeposu(depo.token, depo.repo, depo.dal, yol=bildirim.SOHBET_YOL).ham_oku()
        return bool(metin and json.loads(metin).get("sohbet"))
    except Exception:
        return None


def telegram_kurulumu(a: dict) -> None:
    """Üç adım: bot aç, anahtarı GitHub'a koy, kodu bota yaz ve bağla. Anahtar uygulamaya ya da sohbete yazılmaz."""
    from src import portfoy_kayit as pk

    ayar = sr.ayarlari_oku()["github"]
    if not a.get("kod"):
        kod = pk.bildirim_kodu()
        bildirim_degistir(lambda x: {**x, "kod": x.get("kod") or kod})
        a = st.session_state.get("bildirim") or a
    st.markdown(
        "1. Telegram'da **@BotFather**'ı aç, **/newbot** yaz, bota bir ad ver. Sana uzun bir anahtar verecek.\n"
        f"2. GitHub'da [{ayar['repo']} gizli ayarları](https://github.com/{ayar['repo']}/settings/secrets/actions/new) "
        "sayfasını aç. Name kutusuna `TELEGRAM_BOT_TOKEN`, Secret kutusuna anahtarı yapıştır, **Add secret**'a bas. "
        "Anahtarı başka hiçbir yere yazma.\n"
        "3. Telegram'da kendi botunu aç, **Start**'a bas ve şu kodu gönder:")
    st.code(a.get("kod") or "kod oluşturulamadı", language=None)
    if st.button("Bağla ve deneme mesajı gönder", key="bildirim_bagla", use_container_width=True):
        ok, mesaj = github_tetikle(_sir("GITHUB_TOKEN"), ayar, "bildirim.yml", {"mod": "bagla"})
        telegram_bagli_mi.clear()
        if ok:
            st.success("Başlatıldı. 1-2 dakika içinde Telegram'a deneme mesajı gelir; gelmezse kodu bota yeniden yazıp tekrar bas.")
        elif "403" in mesaj:
            st.error("İzin yok: GitHub token'ına 'Actions: Read and write' izni eklenmeli.")
        else:
            st.error(f"Başlatılamadı: {mesaj}")


def sekme_bildirimler() -> None:
    """Telefona gelecek bildirimler: hisse listesi, eşik ve Telegram kurulumu."""
    from src import portfoy_kayit as pk

    bolum("Bildirimler")
    if not sahip_mi():
        st.info("Bildirimler yalnız uygulama sahibi için çalışır.")
        return
    a = bildirim_yukle()
    if a is None:
        st.warning("Bildirim ayarları okunamadı. Streamlit ayarlarında GITHUB_TOKEN tanımlı olmalı; tanımlıysa birkaç dakika sonra yeniden dene.")
        return
    if st.session_state.get("bildirim_hata"):
        st.error(st.session_state.pop("bildirim_hata"))
        a = st.session_state["bildirim"]
    bagli = telegram_bagli_mi()
    if bagli:
        c = son_calisma(_sir("GITHUB_TOKEN"), sr.ayarlari_oku()["github"]["repo"], "bildirim.yml")
        st.success(f"Telegram bağlı. {_calisma_metni(c)}")
    elif bagli is None:
        st.caption("Telegram bağlantısı şu an kontrol edilemedi.")
    else:
        st.info("Telegram henüz bağlı değil. Hisselerini şimdi seçebilirsin, mesajlar bağladıktan sonra gelir.")
    with st.expander("Telegram'ı yeniden bağla" if bagli else "Telegram'ı bağla (3 adım)", expanded=bagli is False):
        telegram_kurulumu(a)
    bolum(f"Seçtiğin hisseler ({len(a['hisseler'])})")
    st.selectbox("Hisse ekle", hisse_listesi(), index=None, key="bildirim_ara", on_change=_bildirim_secimden_ekle,
                 placeholder="Bildirim gelsin istediğin hisse…", label_visibility="collapsed")
    favoriler = [k for k in favorileri_yukle() if k not in a["hisseler"]]
    if favoriler:
        st.button(f"Favorilerimi ekle ({len(favoriler)})", key="bildirim_favori", on_click=bildirim_ekle, args=(favoriler,),
                  use_container_width=True)
    if not a["hisseler"]:
        st.caption("Henüz hisse seçmedin. Hisse sayfasındaki düğmesiyle de ekleyebilirsin.")
    for kod in a["hisseler"]:
        k1, k2 = st.columns([5, 1])
        k1.button(f"{kod}", key=f"bil_ac_{kod}", on_click=hisseye_git, args=(kod,), use_container_width=True)
        k2.button("✕", key=f"bil_sil_{kod}", on_click=bildirim_cikar, args=(kod,), help=f"{kod} bildirimini kapat")
    alt, ust = pk.BILDIRIM_ESIK_ARALIK
    st.slider("Sert hareket sınırı (gün içi değişim, %)", alt, ust, float(a["esik"]), 0.5, key="bildirim_esik",
              on_change=_bildirim_esik_kaydet)
    st.toggle("Bildirimler açık", value=a["acik"], key="bildirim_acik", on_change=_bildirim_ac_kapa)
    st.caption("Seçtiğin hisselerde sert hareket ve yeni KAP bildirimi ayrı mesaj olarak gelir; aynı hisse aynı yönde günde "
               "bir kez yazılır. Takip listesi, sepet, Düşüşte dayananlar ve izlemedeki kurallar akşam 18:30'dan sonra tek "
               "mesajda toplanır. Anlık değildir: seansta yaklaşık 15 dakikada bir bakılır, GitHub'ın yoğunluğuna göre daha "
               "geç gelebilir. 23:00-08:00 arasında mesaj gelmez. Mesajlar al ya da sat sinyali değildir.")


@st.cache_data(ttl=600, show_spinner=False)
def son_fiyat(kod: str) -> tuple[float | None, float | None]:
    """(son kapanış, günlük değişim oranı)."""
    from src import veri

    df = veri.fiyat_gecmisi(kod, "5d", onbellek=False)
    kapanis = df["Close"].dropna()
    if kapanis.empty:
        return None, None
    son = float(kapanis.iloc[-1])
    onceki = float(kapanis.iloc[-2]) if len(kapanis) > 1 else None
    return son, (son / onceki - 1) if onceki else None


def favori_ekle(kod: str) -> None:
    favoriler = list(st.session_state.get("favoriler") or [])
    if kod in favoriler:
        return
    try:
        favorileri_kaydet(favoriler + [kod], f"Favori: {kod} eklendi")
    except Exception as e:
        st.session_state["favori_hata"] = f"Kaydedilemedi: {e}"


def favori_cikar(kod: str) -> None:
    favoriler = list(st.session_state.get("favoriler") or [])
    if kod not in favoriler:
        return
    try:
        favorileri_kaydet([k for k in favoriler if k != kod], f"Favori: {kod} çıkarıldı")
    except Exception as e:
        st.session_state["favori_hata"] = f"Kaydedilemedi: {e}"


def piyasa_kapisi() -> dict:
    """Kurallardan: BIST 100'ün 40 haftalık ortalamaya göre konumu (kurallar.yaml → piyasa_rejimi).
    Piyasa kutularıyla aynı anda, aynı BIST 100 serisinden hesaplanır."""
    kapi = piyasa_verisi().get("kapi")
    if kapi:
        return kapi
    from src import teknik

    return teknik.piyasa_durumu(endeks_1y("XU100"))


AYLAR_TR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
            "Aralık"]
VARLIK_RENK = {"hisse": "#4F8FE8", "altin": "#E0B23A", "fon": "#8FA3B8"}


def _oran_tr(v: float, basamak: int = 0) -> str:
    return f"%{v * 100:.{basamak}f}".replace(".", ",")


def _tarih_tr_kisa(iso: str | None) -> str:
    try:
        return datetime.fromisoformat(str(iso)).strftime("%d.%m.%Y")
    except Exception:
        return str(iso or "")


def _sonraki_dengeleme(bugun) -> str:
    """Birleşik strateji yılda iki kez, Ocak ve Temmuz'un ilk haftalık çalışmasında dengelenir."""
    return f"Temmuz {bugun.year}, ilk hafta" if bugun.month <= 6 else f"Ocak {bugun.year + 1}, ilk hafta"


def _tufe_ayi_adi(ay: str) -> str:
    from src import dengeleme_kosulu as dk

    return dk.ay_yaz(ay)


def _reel_faiz_nedeni(h: dict) -> str:
    from src.birlesik_test import rejim

    rf = h.get("reel_faiz")
    hisse = _oran_tr((h.get("dagilim") or {}).get("hisse", 0))
    if rf is None:
        return f"Reel faiz bu dengelemede alınamadı; hisseye {hisse} payı kuralın hesabı değildir, doğrulanmadı."
    aralik = {"eksi": "eksideyse", "normal": "%0 ile %5 arasındaysa", "yuksek": "%5 ve üstündeyse"}[rejim(rf)]
    ay = f" ({_tufe_ayi_adi(h['tufe_ay'])} enflasyonuyla)" if h.get("tufe_ay") else ""
    return (f"Neden bu dağılım: reel faiz {_oran_tr(rf, 1)}{ay}. Kural, reel faiz {aralik} hisseye {hisse} veriyor.")


ALARM_EN_FAZLA_GUN = 4  # makro_son.md okunamazsa bundan eski alarm gösterilmez (hafta sonu + tatil payı)


def _makro_tarihi(dosya: Path):
    """Makro rapor başlığındaki tarih ('# Günlük makro kontrol – 2026-12-11'); yoksa None."""
    try:
        bas = dosya.read_text(encoding="utf-8").lstrip().splitlines()[0]
        m = re.search(r"(\d{4}-\d{2}-\d{2})", bas)
        return datetime.strptime(m.group(1), "%Y-%m-%d").date() if m else None
    except Exception:
        return None


def alarm_guncel_mi(alarm: Path | None = None, makro_son: Path | None = None, bugun=None) -> bool:
    """ALARM.md son makro kontrolden mi? Sonraki kontrolde alarm yoksa dosya eskidir.

    17.12.2026: gizli repoya kayıt silinen dosyayı silmiyordu; 11.12'deki Brent %-5,6 alarmı
    16.12'deki alarmsız kontrolden sonra da Özet'te kaldı. Kayıt artık siliyor (kisisel-kaydet
    'sil'); bu da ikinci güvence."""
    alarm = alarm or RAPORLAR / "ALARM.md"
    makro_son = makro_son or RAPORLAR / "makro_son.md"
    if not alarm.exists():
        return False
    a = _makro_tarihi(alarm)
    if a is None:
        return True
    m = _makro_tarihi(makro_son) if makro_son.exists() else None
    if m is not None:
        return m <= a
    bugun = bugun or datetime.now(ZoneInfo("Europe/Istanbul")).date()
    return (bugun - a).days <= ALARM_EN_FAZLA_GUN


def risk_alarmi_satiri() -> str | None:
    """raporlar/ALARM.md güncelse içindeki tek alarm satırı ('RİSK ALARMI: ...') ve kontrol günü, yoksa None."""
    dosya = RAPORLAR / "ALARM.md"
    if not alarm_guncel_mi(dosya):
        return None
    a = _makro_tarihi(dosya)
    gun = f" ({a:%d.%m.%Y} kontrolü)" if a else ""
    try:
        for satir in dosya.read_text(encoding="utf-8").splitlines():
            if "RİSK ALARMI" in satir:
                metin = satir.replace("**", "").replace("RİSK ALARMI:", "").strip()
                return (metin + gun) if metin else None
    except Exception:
        return None
    return "Günlük makro kontrolde alarm var" + gun


@st.cache_data(ttl=600, show_spinner=False)
def _guncel_reel_faiz() -> float | None:
    from src import birlesik_strateji as bs

    return bs._reel_faiz()


@st.cache_data(ttl=600, show_spinner=False)
def _resmi_veri_notu() -> tuple[str, bool]:
    """Faiz ve enflasyonun altına: (not, uyarı mı); sayılar canlı ve güncelse boş (src/resmi_veri)."""
    try:
        from src import resmi_veri
        return resmi_veri.ekran_notu()
    except Exception as e:
        print(f"[uyari] resmi veri notu: {type(e).__name__}: {e}", file=sys.stderr)
        return "", False


def resmi_veri_notu_yaz() -> None:
    n, uyari = _resmi_veri_notu()
    if n:
        if uyari:   # tek satırlık "a if x else b" yazılmaz: Streamlit sonucunu ekrana basar
            st.markdown(f"<span class='uyarirenk'>{n}</span>", unsafe_allow_html=True)
        else:
            st.caption(n)


def _puan_tr(v: float) -> str:
    return f"{abs(v) * 100:.1f}".replace(".", ",")


def ne_olursa_paneli(h: dict | None, bugun) -> None:
    """Piyasa > Faiz ve dağılım: reel faiz bugün nerede, hangi eşiğe ne kadar uzak ve bantlara göre paylar. Oranlar
    birlesik_strateji.ne_olursa'dan (kural tablosu), elle yazılmaz."""
    from src import birlesik_strateji as bs

    reel, kaynak = _guncel_reel_faiz(), "bugün"
    if reel is None and h:
        reel, kaynak = h.get("reel_faiz"), f"{_tarih_tr_kisa(h.get('tarih'))} dengelemesinde"
    n = bs.ne_olursa(reel)
    if reel is None:
        st.markdown("Reel faiz şu an alınamadı; tablo kuralın kendisi.")
    else:
        ad = {"yuksek": "%5 ve üstü", "normal": "%0 ile %5 arası", "eksi": "eksi"}
        esik = "; ".join(f"{_puan_tr(f)} puan {'yükselirse' if f > 0 else 'düşerse'} {ad[r]} bandına geçer"
                         for r, f in n["esikler"])
        st.markdown(f"Reel faiz {kaynak} **{_oran_tr(reel, 1)}**: {esik}.")
        resmi_veri_notu_yaz()
    pay = lambda d, k: _oran_tr(d.get(k) or 0, 1 if round((d.get(k) or 0) * 100, 1) % 1 else 0)  # noqa: E731
    satirlar = []
    for s in n["satirlar"]:
        simdi = s["rejim"] == n["simdi"]
        b = (lambda x: f"<b>{x}</b>") if simdi else (lambda x: x)
        satirlar.append([b(s["kosul"]) + (" <span class='uyarirenk'>şimdi</span>" if simdi else "")]
                        + [b(pay(s["dagilim"], k)) for k in ("hisse", "altin", "fon")])
    tablo(satirlar, ["Reel faiz", "Hisse", "Altın", "Fon"])
    st.caption(f"Kâğıt üzerindeki stratejinin payları. Bant değişse de paylar yalnız dengeleme günü değişir: "
               f"{_sonraki_dengeleme(bugun)}. Bugünkü öneri Bugün sayfasında.")


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def _beklenti_anketi() -> dict | None:
    """PKA beklentileri: önce cumartesi EVDS dosyası (data/evds_beklenti.csv), yoksa TCMB'nin aylık PKA raporu."""
    from src import beklenti_takvimi as bt, evds, sektor_bilgi

    a = bt.anket_evds(sektor_bilgi._oku(evds.BEKLENTI_DOSYA))
    if a is not None:
        return a
    try:
        from src import beklentiler
        p = beklentiler.pka()
        return p if p and p.get("anket") else None
    except Exception as e:
        print(f"[uyari] PKA: {type(e).__name__}: {e}", file=sys.stderr)
        return None


@st.cache_data(ttl=600, show_spinner=False)
def _faiz_ve_tufe():
    from src import birlesik_strateji as bs

    return bs.faiz_ve_tufe()


def beklenti_takvimi_paneli(bugun) -> None:
    """Piyasa > Reel faiz nereye gidiyor (16.12.2026, Mustafa): anket beklentileriyle dengeleme günlerindeki reel faiz.
    Yalnız bilgi; dağılım kuralı değişmez."""
    from src import beklenti_takvimi as bt
    from src.birlesik_test import DAGILIM, rejim

    bolum("Reel faiz nereye gidiyor", "anket beklentisi")
    anket, ft, ppk = _beklenti_anketi(), _faiz_ve_tufe(), bt.ppk_takvimi()
    yol = []
    if anket and ft:
        yol = bt.beklenen_yol(anket, ft[0], ft[1], ppk.get("kararlar") or [], bugun)
    if yol:
        tablo([[f"{bt.AY_AD[n['tarih'].month - 1]} {n['tarih'].year}", _oran_tr(n["faiz"], 1), _oran_tr(n["tufe"], 1),
                f"<b>{_oran_tr(n['reel'], 1)}</b>", _oran_tr(DAGILIM[rejim(n['reel'])]['hisse'])] for n in yol],
              ["Dengeleme", "Faiz", "Enflasyon", "Reel faiz", "Hisse payı"])
        resmi_veri_notu_yaz()
    with st.expander("PPK tarihleri, anket ve hesap" if yol else "PPK tarihleri ve anket"):
        for satir in bt.metin(anket, ft, ppk, bugun):
            st.markdown(satir)
        st.caption("Ara aylar anket noktaları arasında düz çizgiyle hesaplanır (varsayım). Kaynak: TCMB PPK takvimi, "
                   "Piyasa Katılımcıları Anketi (EVDS, cumartesi güncellenir). Dağılımı değiştirmez.")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def elektrik_nabzi_satiri() -> str | None:
    """Tek satır: son 4 hafta elektrik tüketimi, geçen yılın aynı dönemine göre (EVDS günlük, haftalık güncellenir)."""
    from src import evds, sektor_bilgi

    n = evds.elektrik_nabzi(sektor_bilgi._oku(evds.ELEKTRIK_DOSYA))
    if n is None:
        return None
    yuzde = f"%{abs(n['degisim']) * 100:.1f}".replace(".", ",")
    yon = "fazla" if n["degisim"] >= 0 else "az"
    return (f"Ekonomi nabzı: son 4 hafta elektrik tüketimi geçen yılın aynı dönemine göre {yuzde} {yon} "
            f"({n['bas'].day} {AYLAR_TR[n['bas'].month - 1]} - {n['son'].day} {AYLAR_TR[n['son'].month - 1]}, "
            "TEİAŞ/TCMB). Yalnız bilgi; dağılımı değiştirmez.")


def piyasa_sinyalleri_bolumu() -> None:
    """Piyasa sinyalleri ve (varsa) ekonomi nabzı satırı."""
    from src import piyasa_sinyalleri as ps
    try:   # ekonomi nabzı (14.12.2026, Mustafa): yalnız bilgi
        nabiz = elektrik_nabzi_satiri()
    except Exception as e:
        print(f"[uyari] elektrik nabzı: {type(e).__name__}: {e}", file=sys.stderr)
        nabiz = None
    try:
        satirlar = ps.sinyaller(endeks_1y("XU100"))
    except Exception as e:
        print(f"[uyari] piyasa sinyalleri: {type(e).__name__}: {e}", file=sys.stderr)
        satirlar = []
    if not satirlar and not nabiz:
        return
    bolum("Piyasa sinyalleri", "BIST 100, günlük")
    tablo([[x["ad"], f"<b>{x['deger']}</b>"] for x in satirlar])
    if nabiz:
        st.caption(nabiz)
    if satirlar:
        _aciklama("Sinyaller ne demek", *[f"**{x['ad']}:** {x['aciklama']} _{x['test']}_" for x in satirlar],
                  ps.ALT_SATIR)


@st.cache_data(ttl=600, show_spinner=False)   # canlı sayılar src/resmi_veri'de saklanır; tazelik 10 dakikada bir yeniden bakılır
def giris_durumu(bugun) -> dict | None:
    """Üç giriş işareti ve reel faiz (src/giris_isaretleri); kaynak susarsa son resmi sayılarla."""
    from src import giris_isaretleri as gi

    try:
        v = gi.veri_al()
    except Exception as e:
        print(f"[uyari] giriş işaretleri: {type(e).__name__}: {e}", file=sys.stderr)
        return None
    return gi.hesapla(v["politika"], v["fonlama"], v["tufe"], bugun, durum=v["durum"])


def _puan_metni(v: float) -> str:
    return _sayi_tr(v * 100, 1)


def oneri_karti(d: dict | None) -> None:
    """Bugün sayfasının tek kartı (23.12.2026): denetimin önerisi, reel faiz ve eşik. Payların kendisi aşağıda, kâğıt
    stratejide: kart alım talimatı gibi okunmasın."""
    from src import giris_isaretleri as gi

    bugun = datetime.now(TR_SAAT).date()
    baslik, alt = gi.oneri(d)
    parca = [f"<div class='ust'><span>Bugün yapılacak</span><span>{bugun.day} {AYLAR_TR[bugun.month - 1]}</span></div>",
             f"<div class='karar-baslik'>{baslik}</div><div class='aciklama'>{alt}</div>"]
    if d and d.get("reel") is not None:
        fark = d["reel"] - d["esik"]
        yer = (f"eşiğin {_puan_metni(abs(fark))} puan üstünde: bekleyen para iyi kazanıyor" if fark >= 0 else
               f"eşiğin {_puan_metni(abs(fark))} puan altında: beklemenin getirisi azaldı")
        parca.append(
            "<div class='reel'><div class='reel-ust'><span>Reel faiz</span><b>" + _puan_metni(d["reel"]) + " puan</b></div>"
            + f"<div class='reel-hesap'>Politika faizi {_oran_tr(d['politika'], 1)}"
            + (f" ({d['politika_tarihi'].day} {AYLAR_TR[d['politika_tarihi'].month - 1]})" if d.get("politika_tarihi") else "")
            + f" − yıllık enflasyon {_oran_tr(d['tufe'], 1)}"
            + (f" ({_tufe_ayi_adi(d['tufe_ay'])})" if d.get("tufe_ay") else "") + "</div>"
            + f"<div class='reel-hesap'>{_puan_metni(d['esik']).replace(',0', '')} puanlık {yer}.</div></div>")
    veri_notu, veri_uyari = _resmi_veri_notu()
    if veri_notu:
        parca.append(f"<div class='{'uyari' if veri_uyari else 'aciklama'}'>{veri_notu}</div>")
    elif not d or d.get("reel") is None:
        parca.append("<div class='uyari'>Faiz ve enflasyon şu an okunamadı; reel faiz gösterilemiyor.</div>")
    k3, k5 = gi.KIYAS[3], gi.KIYAS[5]
    parca.append(f"<div class='aciklama'><b>KTV her zaman önde değil.</b> Yıllık kazanç son 3 yılda KTV {_oran_tr(k3['KTV'])}, BIST 30 "
                 f"fonu {_oran_tr(k3['BIST 30'])}; son 5 yılda KTV {_oran_tr(k5['KTV'])}, BIST 30 fonu {_oran_tr(k5['BIST 30'])}.</div>")
    alarm = risk_alarmi_satiri()
    if alarm:
        parca.append(f"<div class='uyari'><b>Sert hareket:</b> {alarm}. Bu uyarı öneriyi değiştirmez; ayrıntı Diğer › Raporlar'da.</div>")
    st.markdown("<div class='kart karar'>" + "".join(parca) + "</div>", unsafe_allow_html=True)


def giris_isaretleri_bolumu(d: dict | None) -> None:
    """Bugün > Hisseye giriş işaretleri: üç işaret, bugünkü değeri ve geldi / gelmedi."""
    from src import beklenti_takvimi as bt, giris_isaretleri as gi

    bugun = datetime.now(TR_SAAT).date()
    bolum("Hisseye giriş işaretleri", "denenmemiş görüş")
    if not d:
        st.caption("Faiz ve enflasyon verisi şu an alınamadı.")
        return
    y = lambda v: "veri yok" if v is None else _oran_tr(v, 1)  # noqa: E731
    deger = [f"Faiz {y(d['politika'])}, fonlama {y(d['fonlama'])}" + (f" ({d['fonlama_tarihi']:%d.%m})" if d.get("fonlama_tarihi") else ""),
             f"{gi.indirim_yazisi(d['indirim'])}; enflasyon {y(d['tufe'])}, "
             f"önceki ay {y(d['tufe_onceki'])}",
             f"Bugün {'veri yok' if d['reel'] is None else _puan_metni(d['reel']) + ' puan'}"]
    satirlar = []
    for i, (x, v) in enumerate(zip(d["isaretler"], deger), 1):
        if x["geldi"] is None:
            durum = "<span class='sonuk'>" + ("yeni veri bekleniyor" if x.get("eski") else "veri yok") + "</span>"
        elif x["geldi"]:
            durum = f"<b class='artis'>geldi</b><br><small>{x['tarih']:%d.%m.%Y}</small>"
            if not x["simdi"]:
                v += ". Şu an koşul bozuldu"
        else:
            durum = "<b class='uyarirenk'>gelmedi</b>"
        satirlar.append([f"<b>{i}. {x['ad']}</b><br><small>{v}</small>", gi.KESIR[i - 1], durum])
    tablo(satirlar, ["İşaret ve bugünkü değer", "Parça", "Durum"], "isaret")
    ppk = next((t for t in bt.ppk_takvimi().get("kararlar") or [] if t > bugun), None)
    st.caption("Parça, hisseye ayırmak istediğin artışın ne kadarının BIST 30 fonuna geçeceği; işaret gelmezse para KTV'de "
               "kalır. İlk indirim tek başına zayıf bir işaret: son dört dönemin ikisinde, sonraki 12 ayda mevduat hisseyi geçti."
               + (f" Sıradaki faiz kararı {ppk.day} {AYLAR_TR[ppk.month - 1]}." if ppk else ""))


def strateji_dagilimi(pv: dict | None = None) -> None:
    """Bugün > Kâğıt üzerindeki strateji: kuralın payları ve sonraki dengeleme. Alım talimatı değildir (23.12.2026)."""
    from src import birlesik_strateji as bs

    bugun = datetime.now(TR_SAAT).date()
    bolum("Kâğıt üzerindeki strateji", "alım önerisi değil")
    try:
        kapi = (pv or {}).get("kapi") or (piyasa_kapisi() if bs.kapi_dagilima_bagli() else {})
    except Exception:
        kapi = {}
    try:
        h = bs.hedef()
    except Exception:
        h = None
    if not h or not h.get("dagilim"):
        st.caption("Dağılım kaydı henüz yok; strateji ilk dengelemesini yapınca paylar burada görünür.")
        return
    kapi_notu = ""
    try:
        g, kapi_notu = bs.kapiya_gore_dagilim(h["dagilim"], (kapi or {}).get("rejim"))
    except Exception as e:  # bu bölümün bir parçasındaki hata Bugün sayfasını düşürmesin
        print(f"[uyari] kapı-dağılım: {type(e).__name__}: {e}", file=sys.stderr)
        g = h["dagilim"]
    varliklar = [("hisse", "Hisse"), ("altin", "Altın"), ("fon", "Fon")]
    cubuk = "".join(f"<span style='flex:{g.get(k, 0):.4f};background:{VARLIK_RENK[k]}'></span>"
                    for k, _ in varliklar if g.get(k, 0) > 0)
    etiket = ", ".join(f"{_oran_tr(g.get(k, 0))} {ad}" for k, ad in varliklar)
    st.markdown(f"<div class='dagilim'><div class='cubuk' role='img' aria-label='Kâğıttaki dağılım: {etiket}'>{cubuk}</div>"
                "<div class='paylar'>" + "".join(
                    f"<span><i style='background:{VARLIK_RENK[k]}'></i>{ad} <b>{_oran_tr(g.get(k, 0))}</b></span>"
                    for k, ad in varliklar) + "</div></div>", unsafe_allow_html=True)
    try:
        dengeleme_ayi = bs.dengeleme_gerekli(bugun, h)
    except Exception:
        dengeleme_ayi = False
    if dengeleme_ayi:
        ds = bs.dengeleme_durumu() or {}
        bekler = ds.get("durum") == "bekliyor" and str(ds.get("tarih"))[:7] == bugun.isoformat()[:7]
        alt = "Bu ay dengeleme ayı. " + (f"Yeni paylar henüz yazılmadı: {ds.get('neden')}. " if bekler else
                                         "Yeni paylar, önceki ayın enflasyonu açıklanınca hesaplanır. ")
        alt += f"Bu paylar {_tarih_tr_kisa(h.get('tarih'))} dengelemesinden."
    else:
        alt = f"Kural bu payları kâğıt üzerinde izler. Sonraki dengeleme: {_sonraki_dengeleme(bugun)}."
    st.caption(alt + (f" {kapi_notu}" if kapi_notu and bs.kapi_dagilima_bagli() else ""))
    if h.get("reel_faiz") is None:   # eksik veriyle kurulan hedef ilk ekranda söylenir
        st.markdown(f"<span class='uyarirenk'>{_reel_faiz_nedeni(h)}</span>", unsafe_allow_html=True)


@st.cache_data(ttl=3600, show_spinner=False)
def _bist30_kodlari() -> frozenset:
    try:
        from src import evren as ev
        return frozenset(ev.endeks_uyeleri("XU030") or ())
    except Exception:
        return frozenset()


def sepet_verisi() -> dict | None:
    """Kayıtlı sepet: {sabit, hisseler, faktor, pay, tarih, degisim}; dağılım kaydı yoksa None. Bugün sayfasındaki
    kısa liste ile Listeler > Sepet aynı kaynaktan okur."""
    from src import birlesik_strateji as bs

    try:
        h = bs.hedef()
    except Exception:
        h = None
    if not h or not h.get("dagilim"):
        return None
    try:
        son = f"{datetime.fromisoformat(str(h.get('tarih'))):%d.%m.%Y}"
    except Exception:
        son = None
    v = {"sabit": h.get("mod") == "sabit", "hisseler": [], "faktor": [], "tarih": son, "degisim": "",
         "hisse_payi": h["dagilim"].get("hisse", 0) or 0, "ust": bs.HISSE_USTU}
    if v["sabit"]:
        return v
    if h.get("kaynak") == "takip":
        v["hisseler"], v["faktor"] = h.get("hisseler") or [], h.get("faktor_adaylari") or []
        v["degisim"] = "Sonraki dengelemeye kadar değişmez."
    else:   # kural değişmeden önceki kayıt: sepet bugünkü takip listesinden, kayıttaki hisseler faktör bölümüne
        tarih, uyanlar = kriter_listesi()
        takip = pd.DataFrame([u for u in uyanlar if not u.get("cikarildi")], columns=["kod", "skor"])
        b30 = set(_bist30_kodlari())
        secim, skor = bs.sepet_sec(takip, b30, sektor_haritasi(), bs.sektor_siniri())
        v["hisseler"] = [{"kod": k, "puan": float(skor[k]), "bist30": k in b30} for k in secim]
        v["faktor"] = h.get("hisseler") or []
        v["degisim"] = (f"Takip listesinden ({tarih or 'liste yok'} taraması). Getiri kaydı bir sonraki dengelemede "
                        "bu hisselere geçer.")
    sepettekiler = {x.get("kod") for x in v["hisseler"]}
    v["faktor"] = [x for x in v["faktor"] if x.get("kod") not in sepettekiler]
    return v


def sepet_bolumu(v: dict | None) -> None:
    """Bugün > Kâğıt sepet: sepetin tek yeri. Hisseler takip listesinden, canlı skorla (12.12.2026, "Sepeti listeye
    bağla"); nasıl seçildiği ve sepete girmeyen faktör hisseleri açıklamada."""
    from src import birlesik_strateji as bs

    if v is None:
        return
    alt_baslik("Kâğıt sepet")
    if v["sabit"]:
        st.caption("Hisse payı BIST 100 endeksinde (endeks fonu ile) tutuluyor; tek tek hisse seçilmiyor.")
        return
    hisseler, faktor = v["hisseler"], v["faktor"]
    if hisseler:
        fiyat, deg, gun = _hisse_fiyatlari()
        hisse_satirlari("sepet", [{"kod": x.get("kod", ""), "puan": x.get("puan"), "fiyat": fiyat.get(x.get("kod")),
                                   "degisim": deg.get(x.get("kod"))}
                                  for x in sorted(hisseler, key=lambda x: -(x.get("puan") or 0))], gun)
        her, bos = bs.hisse_orani(len(hisseler), v["ust"])
        st.markdown(f"Her hisseye hisse payının <b>{_oran_tr(her)}</b> kadarı" + (f"; boş kalan <b>{_oran_tr(bos)}</b> fonda. "
                    if bos > 0 else ". ") + f"<span class='sonuk'>{v['degisim']}</span>", unsafe_allow_html=True)
    else:
        st.caption("Takip listesinde şu an hisse yok, bu yüzden sepet boş.")
    with st.expander("Sepet nasıl seçiliyor"):
        st.markdown("Hisseler takip listesinden gelir: son haftalık taramada canlı skoru (1-5) eşiği geçen, düşen "
                    "bıçak olmayan hisseler. Canlı skora göre en iyi 6 BIST 30 ve 4 diğer hisse alınır; listede daha "
                    "az hisse varsa sepet o kadar hisse tutar. Bir hisseye hisse payının en çok %10'u gider, boş yer fonda "
                    "durur; testte de böyleydi."
                    + (f" Sepet {v['tarih']} dengelemesinde donduruldu, getiri bununla ölçülür." if v["tarih"] else ""))
        if faktor:
            alt_baslik("Faktör puanı yüksek, sepette olmayanlar")
            tablo([[f"<b>{x.get('kod', '')}</b>", "BIST 30" if x.get("bist30") else "BIST 100", _sayi_tr(x.get("puan"))]
                   for x in sorted(faktor, key=lambda x: -(x.get("puan") or 0))], ["Hisse", "Endeks", "Eski puan"])
            st.caption("Sepete dahil değil, bilgi için. Eski puan 0 ile 1 arası: son 6 ayda endeksten iyi gitmesi, "
                       "temettü verimi ve kârının esas faaliyetten gelen payı sıralarının ortalaması. Testte canlı skor "
                       "bu puandan iyi çıktı.")


YARIS_AD = {"ktv": "KTV", "bist30": "BIST 30 fonu", "sepet": "Kâğıt sepet"}


def yaris_bolumu() -> None:
    """Bugün > Kâğıt yarışı: KTV, BIST 30 fonu ve sepet aynı günden aynı parayla (src/kagit_yarisi, akşam işi yazar)."""
    from src import kagit_yarisi as ky

    alt_baslik("KTV, BIST 30 fonu ve sepet yarışı")
    t = ky.tanim()
    try:
        v = json.loads((RAPORLAR / "kagit_yarisi.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        v = None
    if not v:
        st.caption(f"{_tarih_tr_kisa(t['baslangic'])} kapanışında üçü de {_sayi_tr(t['para_tl'], 0)} TL ile başlar; getiri ve en büyük "
                   "düşüş burada görünür.")
        return
    sira = sorted(v["satirlar"], key=lambda x: -x["getiri"])
    tablo([[f"<b>{YARIS_AD[x['ad']]}</b>", fark_html(x["getiri"]), fark_html(x["dusus"]) if x["dusus"] else "%0,0",
            f"{_sayi_tr(v['para'] * (1 + x['getiri']), 0)} TL"] for x in sira], ["", "Getiri", "En büyük düşüş", "Bugünkü para"])
    st.caption(f"{_tarih_tr_kisa(v['baslangic'])} ile {_tarih_tr_kisa(v['son'])} arası, kâğıt üzerinde. Vergi, alım satım masrafı ve "
               f"temettü üçünde de aynı kuralla hesapta. Sepette hisse başına en çok %10; boş kalan {_oran_tr(v['bos'])} KTV'de.")


def haber_html(baslik: str, alt: str, url: str | None = None, on: str = "") -> str:
    """Haber, KAP ya da rapor satırı: başlık (varsa bağlantılı), altında gri kaynak ve tarih. Metinler kaçırılır."""
    import html as _h
    b = _h.escape(str(baslik))
    if isinstance(url, str) and url.startswith("http"):
        b = f"<a href='{_h.escape(url, quote=True)}' target='_blank'>{b}</a>"
    return f"<div class='haber'>{on}{b}<small>{_h.escape(alt)}</small></div>"


def _veri_saati_metni(pv: dict | None) -> str:
    z = (pv or {}).get("zaman") or 0
    return f", {datetime.fromtimestamp(z, TR_SAAT):%H:%M} itibarıyla" if z else ""


def _kapi_verisi() -> dict:
    """Bugün kartı için piyasa verisi: kapı payları değiştirmiyorsa beklenmez, sayfa hemen açılır."""
    from src import birlesik_strateji as bs

    try:
        return piyasa_verisi(bekle=10.0 if bs.kapi_dagilima_bagli() else 0)
    except Exception as e:
        print(f"[uyari] piyasa verisi: {type(e).__name__}: {e}", file=sys.stderr)
        return {}


@st.fragment(run_every=PIYASA_EKRAN_SN)
def canli_kutular(yer: str) -> None:
    """Piyasa fiyatları: sayfa açıkken dakikada bir kendiliğinden yeniden çizilir; veri arka planda 5 dakikada bir
    tazelenir. yer: 'bugun' (üç satırlık özet), 'piyasa' (endeksler) ya da 'emtia' (altın, gümüş, petrol, döviz)."""
    pv = piyasa_verisi()
    z = pv.get("zaman") or 0
    saat = f"{datetime.fromtimestamp(z, TR_SAAT):%H:%M} itibarıyla" if z else ""
    bolum({"bugun": "Piyasa özeti", "piyasa": "Endeksler"}.get(yer, "Fiyatlar"), saat)
    fiyat_tablosu(pv, {"bugun": BUGUN_FIYATLAR, "emtia": EMTIA_DOVIZ}.get(yer), EMTIA_DOVIZ if yer == "piyasa" else ())
    if yer != "bugun":
        st.caption("Kendiliğinden tazelenir, borsa verisi yaklaşık 15 dk gecikmeli olabilir.")
        if st.button("Fiyatları şimdi tazele", key=f"{yer}_tazele", use_container_width=True):
            with st.spinner("Fiyatlar tazeleniyor…"):
                piyasa_verisi(bekle=20, zorla=True)
            st.rerun(scope="fragment")


EMTIA_NEDEN = ["Ons altın", "Ons gümüş", "Dolar/TL"]   # config/faktorler.yaml 'emtia'; BIST 100'ünki Piyasa'da


def _kalem_adlari(pv: dict) -> list[str]:
    return list(dict.fromkeys(str(k.get("ad", "")) for k in [*(pv.get("kutular") or []), *(pv.get("ek") or [])]))


def _bolumleri_ciz(sayfa: str, *bolumler) -> None:
    """Bilgi bölümlerini sırayla çizer; birindeki hata sayfayı düşürmez."""
    for ad, is_ in bolumler:
        try:
            is_()
        except Exception as e:
            print(f"[uyari] {sayfa} {ad}: {type(e).__name__}: {e}", file=sys.stderr)


def sekme_piyasa() -> None:
    """Piyasa: endeksler, grafik, faiz ve dağılım, değerleme, hareketin nedeni, sinyaller, dünya. Hepsi açık.
    Altın, gümüş, petrol ve döviz Emtia sayfasında."""
    canli_kutular("piyasa")
    pv = piyasa_verisi(bekle=0)
    adlar = _kalem_adlari(pv)
    piyasa_grafik_bolumu([a for a in PIYASA_KAYNAK if a in adlar and a not in EMTIA_DOVIZ])
    _bolumleri_ciz("piyasa", ("faiz", lambda: faiz_ve_dagilim_bolumu(pv)),
                   ("beklenti", lambda: beklenti_takvimi_paneli(datetime.now(TR_SAAT).date())),
                   ("değerleme", piyasa_degerleme_bolumu), ("neden", lambda: emtia_neden_bolumu(["BIST 100"], "bist")),
                   ("sinyaller", piyasa_sinyalleri_bolumu), ("bağlam", bist_baglam_bolumu),
                   ("dünya", lambda: kuresel_karti({*adlar, *EMTIA_DOVIZ, *EMTIA_EK})))


def sekme_emtia() -> None:
    """Emtia: altın, gümüş, petrol ve döviz tek ekranda (Mustafa 22.12.2026 "Emtialarda gene bir ekranda olsa iyiydi"):
    fiyatlar, grafik, hareketin nedeni, diğer metaller. Hepsi açık; dağılımdaki altın payının yeri Bugün ve Piyasa."""
    canli_kutular("emtia")
    adlar = _kalem_adlari(piyasa_verisi(bekle=0))
    piyasa_grafik_bolumu([a for a in EMTIA_DOVIZ if a in adlar], "emtia_grafik")
    _bolumleri_ciz("emtia", ("neden", lambda: emtia_neden_bolumu(EMTIA_NEDEN, "emtia")),
                   ("metaller", lambda: kuresel_karti(set(adlar), [*EMTIA_DOVIZ, *EMTIA_EK], "Diğer metaller ve parite")))
    _aciklama("Petrol düşerse ya da yükselirse kim etkilenir", PETROL_NOTU)


HAREKET_TAZE_SN = 5 * 60


@st.cache_data(ttl=HAREKET_TAZE_SN, show_spinner=False)
def gun_hareketleri_verisi() -> tuple[pd.DataFrame | None, datetime | None]:
    """(tablo, alınma zamanı): TradingView BIST taraması; alınamazsa hazır paketteki ya da diskteki son kayıt."""
    from src import gun_hareketleri as gh

    try:
        df = gh.cek()
        yerel_kaydet("ortak_hareketler", df)
        return df, datetime.now(TR_SAAT)
    except Exception as e:
        print(f"[uyari] günün hareketleri: {type(e).__name__}: {e}", file=sys.stderr)
    hazir = hazir_kayit("ortak_hareketler")
    return hazir if hazir is not None else (None, None)


def gun_hareketleri_bolumu() -> None:
    """Listeler: günün en çok yükselen ve düşen 10'ar hissesi (22.12.2026, Mustafa). Yalnız bilgi."""
    from src import gun_hareketleri as gh

    df, zaman = gun_hareketleri_verisi()
    u = None
    if df is not None:
        tum = hazir_kayit("ortak_endeks_XUTUM")   # BIST Tüm üyeleri; paket yoksa süzmeden (sayfa beklemesin)
        u = gh.uclar(df, uyeler=set(tum[0]) if tum is not None and tum[0] else None)
    if u is None or u["gun"] is None or u["hisse"] == 0:
        bolum("Yükselen ve düşenler")
        st.caption("Hisse fiyatları şu an alınamadı, birkaç dakika sonra yeniden denenir." if u is None
                   else "Son işlem gününe ait fiyat bulunamadı.")
        return
    bolum("Yükselen ve düşenler", f"{u['gun']:%d.%m.%Y}")
    for baslik, t in (("En çok yükselen 10", u["yukselen"]), ("En çok düşen 10", u["dusen"])):
        alt_baslik(baslik)
        if t.empty:
            st.caption("Bu yönde hareket eden hisse yok.")
        else:
            tablo(hareket_satirlari(t), ["Hisse", "Fiyat", "Değişim", "İşlem (mn TL)"])
    st.caption(f"{u['hisse']} hisse içinden, veri {zaman:%d.%m %H:%M}. Alım sinyali değildir: testlerimizde günlük sert "
               "hareketin peşinden gitmek rastgele seçimden iyi çıkmadı.")


@st.cache_data(ttl=120, show_spinner=False)
def veri_sagligi_durumu(gun: str) -> list[dict]:
    from src import veri_sagligi as vs

    paket = [k[1] for ad, k in hazir_paket().items() if ad.startswith("ortak_")]
    ek = [("Hazır hisse raporları ve oranlar", max(paket) if paket else None, vs.GUNLUK, "hafta içi günde 2 kez")]
    return vs.durum(datetime.fromisoformat(gun).date(), ek=ek)


def veri_sagligi_oku() -> list[dict]:
    try:
        return veri_sagligi_durumu(datetime.now(TR_SAAT).date().isoformat())
    except Exception as e:
        print(f"[uyari] veri sağlığı: {type(e).__name__}: {e}", file=sys.stderr)
        return []


def veri_sagligi_uyarisi(d: list[dict]) -> None:
    """Bugün sayfası: eski ya da okunamayan kaynak varsa tek satır; hepsi güncelse hiç yer kaplamaz."""
    kotu = [x for x in d if x["durum"] != "güncel"]
    if not kotu:
        return
    baslik = f"{kotu[0]['ad']} güncel değil" if len(kotu) == 1 else f"{len(kotu)} veri kaynağı güncel değil"
    satir_dugmesi(baslik, "ayrıntı", "uyari_veri", on_click=alta_git, args=("veri",))


def sekme_veri_sagligi() -> None:
    """Diğer > Veri sağlığı: her kaynağın son güncellenme tarihi (22.12.2026), eski veriyle karar verilmesin."""
    from src import veri_sagligi as vs

    bolum("Veri sağlığı")
    d = veri_sagligi_oku()
    if not d:
        st.caption("Kaynakların tarihi şu an okunamadı.")
        return
    st.markdown(vs.satir(d))
    tablo([[x["ad"] + ("" if x["durum"] == "güncel" else f" <span class='uyarirenk'>{x['durum']}</span>"),
            f"<b>{x['tarih']:%d.%m.%Y}</b>" if x["tarih"] else "okunamadı", f"<span class='sonuk'>{x['siklik'].replace(' her gün', '')}</span>"]
           for x in d], ["Kaynak", "Son güncelleme", "Ne sıklıkla"])
    st.caption("Tarih, kaynağın kendi içindeki son gündür. Fiyatların saati kendi başlığında yazar. "
               "Geciken bir kaynak varsa ona dayanan bölümü yenilenene kadar esas alma.")


YENI_KAP_GUN = 3


def bugun_takip(favoriler: list[str], sepettekiler: set[str]) -> None:
    """Bugün > Takip ettiklerimde yeni: favorilerin son 3 gündeki KAP bildirimleri, sonra sepette olmayan favoriler."""
    bolum("Takip ettiklerimde yeni", f"son {YENI_KAP_GUN} gün")
    if st.session_state.get("favori_hata"):
        st.error(st.session_state.pop("favori_hata"))
    if not favoriler:
        st.caption("Henüz favori yok. Hisse sayfasındaki Favoriye ekle düğmesiyle ekleyebilirsin.")
        if not kullanici_yollari():
            giris_bolumu("takip")
        return
    for kod in favoriler:   # aynı anda istenir, sırayla beklenmez (önbellekteyse anında döner)
        arka_plan(kap_bildirim_listesi, kod)
    sinir = pd.Timestamp.now() - pd.Timedelta(days=YENI_KAP_GUN)
    satirlar = []
    for kod in favoriler:
        try:
            yeni = [b for b in kap_bildirim_listesi(kod)
                    if b.get("tarih") is not None and pd.Timestamp(b["tarih"]).tz_localize(None) >= sinir]
        except Exception:
            yeni = []
        satirlar += [(pd.Timestamp(b["tarih"]).tz_localize(None), kod, b) for b in yeni[:3]]
    if satirlar:
        _haber_satirlari([haber_html(b.get("baslik") or "KAP bildirimi", f"KAP, {t:%d.%m}", b.get("url"), f"<b>{kod}</b> ")
                          for t, kod, b in sorted(satirlar, key=lambda x: x[0], reverse=True)], "", "Diğer bildirimler")
    else:
        st.caption("Bu günlerde yeni KAP bildirimi yok.")
    kalan = [k for k in favoriler if k not in sepettekiler]   # sepettekinin fiyatı yukarıda, ikinci kez yazılmaz
    if kalan:
        fiyat, deg, gun = _hisse_fiyatlari()
        puan = {u["kod"]: u["skor"] for u in kriter_listesi()[1]}
        alt_baslik("Sepette olmayanların fiyatı")
        hisse_satirlari("fav", [{"kod": k, "fiyat": fiyat.get(k), "degisim": deg.get(k), "puan": puan.get(k)}
                                for k in kalan], gun)
    if len(kalan) < len(favoriler):
        st.caption(f"{', '.join(k for k in favoriler if k in sepettekiler)} kâğıt sepette, fiyatı yukarıda.")


def sekme_bugun() -> None:
    """Bugün (22.12.2026 açık düzen; 23.12.2026 denetimiyle): öneri ve reel faiz, giriş işaretleri, kâğıt üzerindeki
    strateji ve sepet, takip ettiklerimde yeni, piyasa özeti. Hepsi açık, kaydırarak okunur."""
    ust = st.container()
    veri_sagligi_uyarisi(veri_sagligi_oku())
    v, favoriler = sepet_verisi(), favorileri_yukle()
    strateji_dagilimi(_kapi_verisi())
    sepet_bolumu(v)
    yaris_bolumu()
    takip = st.container()
    canli_kutular("bugun")
    with ust:     # faiz ve enflasyon ağdan gelir (6 saatte bir): sayfanın kalanı beklemesin
        d = giris_durumu(datetime.now(TR_SAAT).date())
        oneri_karti(d)
        giris_isaretleri_bolumu(d)
    with takip:   # KAP yanıtını beklerken piyasa özeti görünsün
        bugun_takip(favoriler, {str(x.get("kod")) for x in (v or {}).get("hisseler", [])})


TAKIP_ILK = 15


GERI_ALIM_ILK = 15


def _geri_alim_satiri(p: dict) -> list[str]:
    import html as _h

    eksik = p.get("eksik") or {}
    kucuk = lambda m: f"<br><small>{_h.escape(m)}</small>"  # noqa: E731
    bas = p.get("bas") or p.get("karar")
    if p.get("alim_nominal") == 0:
        alim = "henüz yok"
    elif p.get("alim_tl") is None:
        alim = "–" + kucuk(eksik.get("alim_tl", "okunamadı"))
    else:
        alim = f"<b>{_kisa_tl(p['alim_tl'])}</b> TL"
    if p.get("alim_oran"):
        alim += kucuk(f"sermayenin %{_sayi_tr(p['alim_oran'], 2)}")
    sinir = f"{_kisa_tl(p['limit_tl'])} TL" if p.get("limit_tl") else (
        f"{_sayi_tr(p['limit_nominal'] / 1e6, 1)} mn adet" if p.get("limit_nominal") else "yazmıyor")
    if p.get("sinir_asildi"):
        sinir += kucuk("alımlar bu sınırı aşmış")
    gun = lambda t: f"{t[8:10]}.{t[5:7]}.{t[2:4]}"  # noqa: E731  # kısa yıl: telefonda satır kaymasın
    bitis = gun(p["bitis"]) if p.get("bitis") else (
        f"süre {p['sure_ay'] // 12} yıl" if p.get("sure_ay") and p["sure_ay"] % 12 == 0 else f"süre {p['sure_ay']} ay") if p.get("sure_ay") else (
        "yazmıyor")
    return [f"<b>{_h.escape(p['kod'])}</b>" + kucuk(gun(bas) if bas else "yazmıyor"), alim,
            sinir + kucuk(bitis), gun(p["son_alim"]) if p.get("son_alim") else "–"]


def geri_alim_bolumu() -> None:
    """Listeler > Şirketlerin geri alımları (src/geri_alim, KAP; Mustafa 23.12.2026 "Listeye ekle"). Yalnız bilgi."""
    from src import geri_alim as ga

    d = ga.oku()
    liste = d.get("tablo") or []
    bolum("Kendi hissesini geri alan şirketler", f"KAP, {_tarih_tr_kisa(d['tarih'])}" if d.get("tarih") else "")
    if not liste:
        st.caption("Henüz hesaplanmadı (hafta içi her sabah KAP'tan okunur).")
        return
    bas = ["Hisse<br>başlangıç", "Alınan<br>sermaye payı", "Sınır<br>bitiş", "Son alım"]
    bankalar, diger = [p for p in liste if p.get("banka")], [p for p in liste if not p.get("banka")]
    alt_baslik("Bankalar")
    if bankalar:
        tablo([_geri_alim_satiri(p) for p in bankalar], bas, "isaret")
    else:
        st.caption("Süren bir banka programı bulunmadı.")
    if diger:
        alt_baslik(f"Diğer şirketler ({len(diger)})")
        tablo([_geri_alim_satiri(p) for p in diger[:GERI_ALIM_ILK]], bas, "isaret")
        if len(diger) > GERI_ALIM_ILK:
            with st.expander(f"Kalan {len(diger) - GERI_ALIM_ILK} şirket"):
                tablo([_geri_alim_satiri(p) for p in diger[GERI_ALIM_ILK:]], bas, "isaret")
    st.caption("Yalnız bilgi, puanı değiştirmez: testte geri alım açıklayan hisseler rastgele seçilenlerden iyi çıkmadı. Alınan tutar "
               "programın KAP'ta yazan bütün alımlarının toplamı; geri satılan paylar düşülmedi."
               + (f" {d['okunmayan']} şirketin son bildirimi okunamadı." if d.get("okunmayan") else ""))


ANLASMA_ILK = 10


@st.cache_data(ttl=1800, show_spinner=False)
def anlasma_kar_oranlari(kodlar: tuple[str, ...]) -> dict[str, dict]:
    """Şirketlerin KAP bilançosundan brüt kâr oranı aralığı ve esas faaliyet zararı (src/anlasma_kari.py)."""
    from src import anlasma_kari as ak

    tms29_hazirla()
    try:
        return ak.oranlar(list(kodlar))
    except Exception as e:
        print(f"[uyari] anlaşma kâr oranları: {type(e).__name__}: {e}", file=sys.stderr)
        return {}


def _anlasma_kari_hucresi(tutar_tl: float, o: dict | None) -> str:
    """'53–146 mn TL / kâr oranı %6–16 / 9 ayda 133 mn zarar'; tahmin yoksa nedeni."""
    from src import anlasma_kari as ak

    o = o or {"neden": ak.RAPOR_YOK}
    yuzde = lambda v: _sayi_tr(v * 100, 0).replace("-", "−")

    def para(v: float, birim: float | None = None) -> str:      # tahmin olduğu için küsuratsız: 53 mn (10'un altında 5,3 mn)
        bolen, ek = next((b, e) for b, e in ((1e12, "trl"), (1e9, "mr"), (1e6, "mn")) if (birim or abs(v)) >= b or b == 1e6)
        x = abs(v) / bolen
        return f"{'−' if v < 0 else ''}{_sayi_tr(x, 0 if x >= 10 else 1)} {ek}"

    t = ak.tahmin(tutar_tl, o)
    if t is None:
        h = f"–<br><small>{o['neden']}</small>"
    else:
        a, u = para(t[0], t[1] if abs(t[0]) >= t[1] / 20 else None), para(t[1])     # iki uç aynı birimle: "1,0–1,4 mr"
        if a == u:
            deger = f"{a} TL"
        elif t[0] < 0:
            deger = f"{a} ile {u} TL arası"
        else:      # aynı birimse bir kez yazılır: "53–146 mn TL"
            deger = f"{a.split()[0] if a.split()[1:] == u.split()[1:] else a}–{u} TL"
        oran = f"%{yuzde(o['alt'])}" + ("" if o["alt"] == o["ust"] else f" ile {yuzde(o['ust'])}" if o["alt"] < 0 else f"–{yuzde(o['ust'])}")
        h = f"<b>{deger}</b><br><small>oran {oran}" + (f" ({o['kisa_ay']} ay)" if o.get("kisa_ay") else "") + "</small>"
    if o.get("zarar"):
        h += f"<br><small class='uyarirenk'>{'1 yılda' if o['zarar_ay'] == 12 else str(o['zarar_ay']) + ' ayda'} {para(-o['zarar'])} zarar</small>"
    return h


def _anlasma_satiri(r: dict) -> list[str]:
    import html as _h

    from src import kap_anlasma as ka

    t = str(r["tarih"])
    bag = (f"<br><small><a href='{ka.KAP_URL.format(no=_h.escape(str(r['no'])))}' target='_blank' rel='noopener'>"
           f"{t[8:10]}.{t[5:7]}.{t[2:4]}</a></small>")
    not_ = ka.ASAMA.get(r.get("asama"))
    return [f"<b>{_h.escape(str(r['kod']))}</b>{bag}", f"{_kisa_tl(float(r['tutar_tl']))} TL" + (f"<br><small>{not_}</small>" if not_ else ""),
            f"<b>%{_sayi_tr(r['oran'] * 100, 0 if r['oran'] >= 0.1 else 1)}</b>"]


def buyuk_anlasma_bolumu() -> None:
    """Listeler > son 30 günde piyasa değerinin %5'ini geçen yeni KAP anlaşmaları (24.12.2026, "Şimdi yap"). Yalnız bilgi."""
    import html as _h

    from src import kap_anlasma as ka

    gun = ka.son_tarama()
    bolum("Şirketine göre büyük yeni anlaşmalar", f"KAP, {_tarih_tr_kisa(gun)}" if gun else "")
    if not gun:
        st.caption("Henüz hesaplanmadı (hafta içi her akşam KAP'tan okunur).")
        return
    temiz, kuskulu, okunamayan = ka.buyukler(kap_anlasma_kaydi())
    st.caption("Son 30 günde, tutarı şirketin piyasa değerinin %5'ini geçenler. Tarihe dokununca KAP bildirimi açılır.")
    if temiz.empty:
        st.caption("Bu dönemde böyle bir anlaşma yok.")
    kar = anlasma_kar_oranlari(tuple(sorted(set(temiz["kod"].astype(str))))) if len(temiz) else {}
    satirlar = [_anlasma_satiri(r) + [_anlasma_kari_hucresi(float(r["tutar_tl"]), kar.get(str(r["kod"])))] for r in temiz.to_dict("records")]
    bas = ["Hisse<br>tarih", "Anlaşma<br>tutarı", "Piyasa<br>değerinin", "Tahmini<br>brüt kâr"]
    tablo(satirlar[:ANLASMA_ILK], bas, "isaret")
    if len(satirlar) > ANLASMA_ILK:
        with st.expander(f"Kalan {len(satirlar) - ANLASMA_ILK} anlaşma"):
            tablo(satirlar[ANLASMA_ILK:], bas, "isaret")
    if satirlar:
        st.caption("Tahmini brüt kâr = tutar × şirketin son 1 yıldaki brüt kâr oranı (KAP bilançosu). Oran bu yıl ile geçen yıl arasında "
                   "çok değiştiyse en düşük ve en yüksek yazar. Şirketler işin kârını açıklamaz, gerçek kâr farklı çıkabilir; genel "
                   "gider, faiz ve vergi düşülmedi. Zarar: şirketin esas faaliyet zararı."
                   + (" Parantezde ay yazıyorsa şirket yeni halka açılmıştır, 1 yıllık oranı yoktur." if any(o.get("kisa_ay") for o in kar.values()) else ""))
    st.caption("Tutar cirodur, kâr değildir; birkaç yıla yayılabilir. Puanı değiştirmez.")
    st.caption(ANLASMA_OLCUMU)
    if len(kuskulu):
        with st.expander(f"Tutarı doğrulanamadığı için tabloya alınmayan {len(kuskulu)} bildirim"):
            tablo([[_anlasma_satiri(r)[0], _h.escape(ka.KONTROL.get(r["kontrol"], "doğrulanamadı"))]
                   for r in kuskulu.to_dict("records")], ["Hisse<br>tarih", "Neden"], "yazi")
    if okunamayan:
        st.caption(f"{okunamayan} bildirimde tutar yazmıyor ya da okunamadı.")


def sekme_listeler() -> None:
    """Listeler: altı liste alt alta, açık."""
    sekme_takip()
    gun_hareketleri_bolumu()
    buyuk_anlasma_bolumu()
    geri_alim_bolumu()
    sekme_dayananlar()
    sekme_tarama()


# ---------------------------------------------------------------- kör bilanço alıştırması (src/kor_bilanco.py)

def kor_depo():
    """Cevapların gizli depodaki dosyası (favorilerle aynı klasör). Token ya da giriş yoksa None: yalnız oturumda durur."""
    from src import kor_bilanco as kb, portfoy_kayit as pk

    token, yollar = _sir("GITHUB_TOKEN"), kullanici_yollari()
    ayar = sr.ayarlari_oku()["github"]
    if not token or not yollar or not ayar.get("kisisel_repo"):     # gizli depo yoksa açık depoya yazılmaz
        return None
    return pk.GitHubDeposu(token, *pk.kisisel_repo(ayar), yol=yollar[1].rsplit("/", 1)[0] + "/" + kb.KAYIT_YOL.rsplit("/", 1)[1])


def kor_yukle() -> list[dict]:
    from src import kor_bilanco as kb

    if "kor_cevaplar" not in st.session_state:
        st.session_state["kor_cevaplar"] = []
        try:
            depo = kor_depo()
            if depo:
                st.session_state["kor_cevaplar"] = kb.ayristir(depo.ham_oku()[0])
        except Exception as e:
            print(f"[uyari] kör bilanço kaydı: {type(e).__name__}: {e}", file=sys.stderr)
            st.session_state["kor_hata"] = "Önceki cevapların şu an okunamadı; sayfayı yenileyince yeniden denenir."
    return st.session_state["kor_cevaplar"]


def kor_cevapla(soru: str) -> None:
    """Cevabı yazar. Önce güncel dosya okunur: başka cihazda verilen cevaplar silinmez, bir sorunun ilk cevabı geçerlidir."""
    from src import kor_bilanco as kb

    karar, neden = st.session_state.get(f"kor_karar_{soru}"), st.session_state.get(f"kor_neden_{soru}")
    if karar not in (kb.AL, kb.ALMA) or neden not in kb.NEDENLER:
        return
    yeni = [*st.session_state.get("kor_cevaplar", []), {"soru": soru, "karar": karar, "neden": neden, "tarih": datetime.now(TR_SAAT).date().isoformat()}]
    st.session_state["kor_acik"] = soru
    st.session_state.pop("kor_hata", None)
    try:
        depo = kor_depo()
        if depo:
            eski, sha = depo.ham_oku()
            yeni = [*kb.ayristir(eski), *yeni]
            depo.ham_yaz(kb.metin(kb.ayristir(kb.metin(yeni))), sha, "Kör bilanço cevabı")
    except Exception as e:
        print(f"[uyari] kör bilanço kaydı: {type(e).__name__}: {e}", file=sys.stderr)
        st.session_state["kor_hata"] = "Cevabın kaydedilemedi, yalnız bu oturumda duruyor. Sonraki cevabında yeniden denenir."
    st.session_state["kor_cevaplar"] = kb.ayristir(kb.metin(yeni))


def _kor_sirada() -> None:
    st.session_state["kor_acik"] = None


def kor_soru(s: dict, sira: str) -> None:
    import html as _h

    from src import kor_bilanco as kb

    t = kb.tablo(s)
    bolum("Kör bilanço", sira)
    st.markdown(f"<div class='borcdurum'><b>{_h.escape(kb.sektor_adi(s))}</b> şirketi, yıl sonu bilançosu. "
                "Sence sonraki 12 ayda BIST 100'ü geçer mi?</div>", unsafe_allow_html=True)
    tablo([[ad, f"<b>{a}</b>", b] for ad, a, b in t["is"]], ["Satışın her 100 TL'si için", "Bu yıl", "Geçen yıl"])
    tablo([[f"{ad}<br><small class='sonuk'>{ek}</small>", f"<b>{v}</b>"] for ad, v, ek in t["bilanco"]])
    st.caption("Tutarlar bu yılın satışı 100 sayılarak yazıldı; geçen yıl aynı satın alma gücüne çevrildi. Adı ve yılı cevaptan sonra açılır.")
    karar = st.pills("Kararın", [kb.AL, kb.ALMA], key=f"kor_karar_{s['id']}", format_func={kb.AL: "Alırım", kb.ALMA: "Almam"}.get)
    if not karar:
        return
    neden = st.pills("En çok neye bakarak?", list(kb.NEDENLER), key=f"kor_neden_{s['id']}", format_func=lambda n: kb.neden_adi(n, karar))
    st.button("Cevabı aç", type="primary", use_container_width=True, disabled=not neden, on_click=kor_cevapla, args=(s["id"],))


def kor_grafigi(s: dict) -> None:
    """Karardan sonraki 12 ay: hisse ve BIST 100, ikisi de 100'den başlar."""
    import altair as alt

    c = s["cevap"]
    df = pd.DataFrame(c["seri"], columns=["tarih", c["kod"], "BIST 100"]).assign(tarih=lambda d: pd.to_datetime(d["tarih"]))
    df["etiket"] = [f"{g:%d.%m.%Y}: {c['kod']} {a:.0f}, BIST 100 {b:.0f}" for g, a, b in zip(df["tarih"], df[c["kod"]], df["BIST 100"])]
    uzun = df.melt(id_vars=["tarih", "etiket"], value_vars=[c["kod"], "BIST 100"], var_name="seri", value_name="deger")
    x = alt.X("tarih:T", title=None, axis=alt.Axis(format="%m.%Y", labelOverlap=True, tickCount=5))
    y = alt.Y("deger:Q", title=None, scale=alt.Scale(zero=False))
    renk = alt.Color("seri:N", title=None, legend=alt.Legend(orient="bottom"), scale=alt.Scale(domain=[c["kod"], "BIST 100"], range=["#3b82f6", "#f59e0b"]))
    grafik_goster(alt.layer(alt.Chart(uzun).mark_line().encode(x=x, y=y, color=renk),
                            *dokun_katmanlari(df, x, "tarih", alt.Y(f"{c['kod']}:Q"))).properties(height=230))


def kor_sonuc(veri: dict, s: dict, cevap: dict, sira: str, son: bool) -> None:
    import html as _h

    from src import kor_bilanco as kb

    c, y = s["cevap"], kb.yargi(veri, s, cevap["karar"], cevap["neden"])
    bolum("Kör bilanço", sira)
    st.markdown(f"<div class='borcdurum'><b class='{y['renk']}'>{y['baslik']}</b></div>", unsafe_allow_html=True)
    tablo([[f"<b>{c['kod']}</b> {_h.escape(c['ad'])}<br><small class='sonuk'>{c['yil']} yıl sonu bilançosu</small>", f"<b>{fark_html(c['getiri'], 0)}</b>"],
           ["BIST 100", fark_html(c["bist"], 0)]], ["", "Sonraki 12 ay"])
    if c.get("cikis"):
        st.markdown(f"<span class='uyarirenk'>Borsadan çıktı:</span> {_h.escape(c['cikis'])}", unsafe_allow_html=True)
    if c.get("ders"):
        st.markdown(f"<span class='uyarirenk'>Bu şirkette:</span> {_h.escape(c['ders'])}", unsafe_allow_html=True)
    kor_grafigi(s)
    st.markdown(_h.escape(y["gerekce"]))
    st.markdown(_h.escape(y["gecmis"]))
    alt_baslik("Tablo ne diyordu")
    yon = {1: "<span class='artis'>iyi</span>", -1: "<span class='dusus'>kötü</span>", 0: "<span class='sonuk'>belirsiz</span>"}
    tablo([[(f"<b>{ad}</b>" if k == cevap["neden"] else ad) + f"<br><small class='sonuk'>{metin}</small>", yon[i]] for k, ad, metin, i in kb.okuma(s)])
    st.caption(" ".join(x for x in (c.get("not"), f"Alım {c['giris']}, açıklamadan sonraki ilk kapanış; temettü dahil. "
                                    f"[KAP raporu](https://www.kap.org.tr/tr/Bildirim/{c['no']})") if x))
    if not son:
        st.button("Sıradaki soru", type="primary", use_container_width=True, on_click=_kor_sirada)


def kor_karne(veri: dict, cevaplar: list[dict]) -> None:
    from src import kor_bilanco as kb

    k = kb.karne(veri, cevaplar)
    if not k["n"]:
        return
    bolum("Neye güveniyorsun", f"{k['n']} karar")
    st.markdown(f"<div class='borcdurum'><b>{k['hukum']}</b></div>", unsafe_allow_html=True)
    tablo([[kb.GENEL_AD[n], kez, sag, tut] for n, kez, sag, tut in k["satirlar"]] + [["<b>Toplam</b>", f"<b>{k['n']}</b>", f"<b>{k['saglam']}</b>", f"<b>{k['tuttu']}</b>"]],
          ["Gerekçen", "Seçtin", "Tablo destekledi", "Karar tuttu"])
    st.caption("Tek yılın sonucunda şansın payı büyüktür; önce \"Tablo destekledi\" sütununa bak.")


def sekme_kor_bilanco() -> None:
    """Diğer > Kör bilanço: adı ve tarihi gizli gerçek bilançoya karar, sonra sonraki 12 ay. Yalnız alıştırma; puana girmez."""
    from src import kor_bilanco as kb

    veri, cevaplar = kb.oku(), kor_yukle()
    if st.session_state.get("kor_hata"):
        st.caption(st.session_state["kor_hata"])
    verilen = {c["soru"]: c for c in cevaplar}
    sorular = veri["sorular"]
    kalan = [s for s in sorular if s["id"] not in verilen]
    acik = kb.soru_bul(veri, st.session_state.get("kor_acik") or "")
    if acik and acik["id"] in verilen:
        kor_sonuc(veri, acik, verilen[acik["id"]], f"{len(sorular) - len(kalan)} / {len(sorular)}", son=not kalan)
    elif kalan:
        kor_soru(kalan[0], f"{len(sorular) - len(kalan) + 1} / {len(sorular)}")
    kor_karne(veri, cevaplar)
    if not kalan:
        bolum("Bütün sorular", "bitti")
        tablo([[f"<b>{s['cevap']['kod']}</b> {s['cevap']['yil']}", {kb.AL: "Alırım", kb.ALMA: "Almam"}[verilen[s["id"]]["karar"]],
                fark_html(s["cevap"]["getiri"], 0), fark_html(s["cevap"]["bist"], 0)] for s in sorular], ["Şirket", "Kararın", "Hisse", "BIST 100"])
    _aciklama("Sorular nasıl seçildi, işaretler ne demek", *kb.aciklama(veri))


def _diger_secildi() -> None:
    st.session_state["alt_sayfa"] = st.session_state.get("diger_secim") or st.session_state.get("alt_sayfa")


def sekme_diger() -> None:
    """Diğer: seyrek bakılan sayfalar. Üstte tek seçim; ilk açılışta Raporlar."""
    alt = st.session_state.get("alt_sayfa")
    if alt not in DIGER:
        alt = st.session_state["alt_sayfa"] = next(iter(DIGER))
    st.session_state["diger_secim"] = alt
    st.pills("Bölüm", list(DIGER), key="diger_secim", format_func=DIGER.get, on_change=_diger_secildi,
             label_visibility="collapsed")
    {"raporlar": sekme_raporlar, "haberler": sekme_haberler, "sektor": sekme_sektorler, "bildirimler": sekme_bildirimler,
     "kor": sekme_kor_bilanco, "veri": sekme_veri_sagligi, "yardim": sekme_yardim}[alt]()
    giris_bolumu("diger")


# ---------------------------------------------------------------- neden düştü / yükseldi

HAREKET_PENCERE = {1: 3, 5: 8, 21: 32, 63: 92, 126: 183, 250: 366}  # işlem günü -> olaylar için takvim günü
EMSAL_MAX = 6
EMSAL_MIN_BOYUT = 0.10  # emsalin piyasa değeri en az hissenin bu oranı kadar olmalı


@st.cache_data(ttl=900, show_spinner=False)
def endeks_1y(kod: str = "XU100") -> pd.DataFrame | None:
    from src import veri
    df = veri.endeks_gecmisi(kod, "1y")
    return df if isinstance(df, pd.DataFrame) and not df.empty else None


class _EksikFaktor(Exception):
    def __init__(self, kismi: dict):
        super().__init__("eksik faktör")
        self.kismi = kismi


@st.cache_data(ttl=3600, show_spinner=False)
def _faktor_serileri_tam(anahtarlar: tuple[str, ...]) -> dict[str, dict]:
    from src import faktor_ayristirma as fa
    s = fa.seriler_getir(list(anahtarlar))
    if set(anahtarlar) - set(s):
        raise _EksikFaktor(s)   # eksik sonuç 1 saat önbellekte kalmasın; sonraki açılışta yeniden denenir
    return s


def faktor_serileri(anahtarlar: tuple[str, ...]) -> dict[str, dict]:
    """Emtia/makro faktör serileri (Yahoo Finance, FRED); tam sonuç 1 saat önbellekte. Kaynak en çok ~25 sn
    beklenir (14.12.2026: canlıda bölüm "Etkenler hesaplanıyor…" yazısında takılı kalıyordu)."""
    try:
        return _faktor_serileri_tam(anahtarlar)
    except _EksikFaktor as e:
        return e.kismi


def hisse_faktor_anahtarlari(kod: str, sektor: str | None) -> list[str]:
    from src import adil_aralik as aa
    from src import faktor_ayristirma as fa
    try:
        alt = aa.alt_sektor_haritasi().get(kod.upper())
    except Exception:
        alt = None
    return fa.hisse_faktorleri(kod, alt, sektor)


@st.cache_data(ttl=3600, show_spinner=False)
def dis_etken_serileri() -> dict[str, pd.Series]:
    from src.piyasa import fx_gecmis  # TradingView, eski günler ve yedek canlidoviz
    sonuc = {}
    for ad, kod in (("Brent petrol", "BRENT"), ("Dolar/TL", "USD"), ("Gram altın", "gram-altin")):
        try:
            sonuc[ad] = fx_gecmis(kod, "1y").dropna()
        except Exception:
            continue
    return sonuc


def _olay_tarihi(t) -> pd.Timestamp | None:
    from src.kurum_tahmin import _tarih_coz
    if t is None:
        return None
    if hasattr(t, "tzinfo") and getattr(t, "tzinfo", None) is not None:
        return pd.Timestamp(t.astimezone(TR_SAAT).replace(tzinfo=None))
    d = t if hasattr(t, "year") else _tarih_coz(t)
    return pd.Timestamp(d) if d else None


@st.cache_data(ttl=1800, show_spinner=False)
def kap_bildirim_listesi(kod: str, limit: int = 100) -> list[dict]:
    from src import kap_sinyalleri

    return kap_sinyalleri.bildirimler(kod, limit=limit)


@st.cache_data(ttl=1800, show_spinner=False)
def kap_anlasma_kaydi() -> pd.DataFrame:
    """Günlük KAP anlaşma kaydı (data/kap_anlasma.csv, gizli repodan). Yoksa boş."""
    from src import kap_anlasma as ka
    try:
        return ka.oku()
    except Exception:
        return pd.DataFrame(columns=ka.SUTUNLAR)


@st.cache_data(ttl=86400, show_spinner=False)
def kap_anlasma_canli(no: str, kod: str, baslik: str, zaman_iso: str) -> dict | None:
    """Kayda henüz girmemiş yeni bildirim (akşam kaydından önce): sayfadan canlı hesap, günde bir."""
    from src import kap_anlasma as ka
    try:
        ev = evren()
        pd_mn = None
        if ev is not None and "piyasa_degeri_mn_tl" in ev.columns and kod in ev.index:
            v = ev.loc[kod, "piyasa_degeri_mn_tl"]
            pd_mn = float(v) if pd.notna(v) else None
        fiyat = gercek_fiyat_gecmisi(kod)
        return ka.canli(no, kod, baslik, datetime.fromisoformat(zaman_iso), pd_mn,
                        None if fiyat is None else fiyat["Close"])
    except Exception:
        return None


KAP_CANLI_GUN, KAP_CANLI_EN_COK = 10, 5


def kap_anlasmalari(kod: str, takvim_gun: int) -> dict[str, dict]:
    """Bildirim no -> anlaşma kaydı (tutar, piyasa değerine oran). Önce günlük kayıt; kayıtta olmayan son 10 günün
    anlaşma bildirimleri canlı okunur (en çok 5). Yalnız bilgi; puana girmez."""
    from src import kap_anlasma as ka
    try:
        df = ka.hisse_kayitlari(kap_anlasma_kaydi(), kod.upper(), takvim_gun)
        sonuc = {str(r["no"]): r for r in df.to_dict("records")}
    except Exception:
        sonuc = {}
    simdi = datetime.now()
    sayi = 0
    try:
        liste = kap_bildirim_listesi(kod, 100)
    except Exception:
        liste = []
    for b in liste:
        no, t = ka.no_bul(b.get("url")), b.get("tarih")
        if not no or no in sonuc or not ka.tur(b.get("baslik")) or not hasattr(t, "year"):
            continue
        if t < simdi - pd.Timedelta(days=min(takvim_gun, KAP_CANLI_GUN)) or sayi >= KAP_CANLI_EN_COK:
            continue
        sayi += 1
        k = kap_anlasma_canli(no, kod.upper(), b.get("baslik") or "", t.isoformat())
        if k and k.get("durum") != "ihale_olumsuz":
            sonuc[no] = k
    return sonuc


def hareket_olaylari(kod: str, ad: str | None, takvim_gun: int) -> list[dict]:
    """Dönemdeki KAP bildirimleri, haber başlıkları ve kurum hedef güncellemeleri."""
    from src.kurum_tahmin import oneri_grubu
    sinir = pd.Timestamp(datetime.now()) - pd.Timedelta(days=takvim_gun)
    olaylar = []
    try:
        from src import kap_anlasma as ka
        anlasmalar = kap_anlasmalari(kod, takvim_gun)
    except Exception:
        anlasmalar = {}
    try:  # 3 aya kadar son 100, 6 ay–1 yıl için son 300 KAP bildirimi
        for b in kap_bildirim_listesi(kod, 100 if takvim_gun <= 92 else 300):
            olay = {"tur": "kap", "tarih": _olay_tarihi(b.get("tarih")), "kaynak": "KAP",
                    "baslik": f"KAP: {b.get('baslik', '')}", "link": b.get("url")}
            a = anlasmalar.get(ka.no_bul(b.get("url")) or "")
            if a:
                olay["ek_bilgi"] = ka.satir_metni(a)
            olaylar.append(olay)
    except Exception:
        pass
    try:  # dönemin tamamı (1 yıllık açıklamada yalnızca son 14 günün haberleri değil)
        for h in hisse_haberleri(kod, ad, max(14, takvim_gun)):
            olaylar.append({**h, "tarih": _olay_tarihi(h.get("tarih"))})
    except Exception:
        pass
    try:
        k = kurum_raporlari(kod) or {}
        for r in k.get("raporlar") or []:
            if isinstance(r.get("hedef"), (int, float)):
                olaylar.append({"tur": "kurum", "tarih": _olay_tarihi(r.get("tarih")), "kaynak": r.get("kurum") or "Kurum",
                                "baslik": f"{r.get('kurum') or 'Kurum'}: hedef {_fmt(r['hedef'])} TL"
                                          + (f", {r['oneri']}" if r.get("oneri") else "")
                                          + (" (SAT)" if oneri_grubu(r.get("oneri")) == "SAT" else ""),
                                "link": r.get("link") or k.get("sayfa")})
    except Exception:
        pass
    return [o for o in olaylar if o["tarih"] is not None and o["tarih"] >= sinir]


def hareket_emsalleri(kod: str, sektor: str | None, n: int = EMSAL_MAX) -> list[str]:
    """"Neden düştü" sektör payı için benzerler: önce iş modeline göre alt sektör, sonra BIST sektörü;
    her grupta piyasa değeri büyükten küçüğe (alfabetik ilk 6 değil)."""
    from src import adil_aralik as aa
    from src import faktor_ayristirma as fa

    kod = kod.upper()
    if fa.emsal_yok_notu(kod):  # borsada gerçek emsali yok (ör. TUPRS): BIST sektörüne düşmek yanıltır
        return []
    try:
        ev = evren()
        pd_deger = pd.to_numeric(ev["piyasa_degeri_mn_tl"], errors="coerce") if ev is not None else None
    except Exception:
        pd_deger = None

    def sirala(liste):
        if pd_deger is None:
            return sorted(liste)
        return sorted(liste, key=lambda k: -(pd_deger.get(k) if pd.notna(pd_deger.get(k)) else -1))

    secilen: list[str] = []
    try:
        alt = aa.alt_sektor_haritasi()
        if kod in alt:
            secilen = sirala([k for k, g in alt.items() if g == alt[kod] and k != kod])
    except Exception:
        pass
    if sektor and len(secilen) < n:
        secilen += [k for k in sirala(sektor_uyeleri_listesi(sektor)) if k != kod and k not in secilen]
    # Çok küçük emsaller sektör payını çarpıtır (ör. MPARK 81 milyar TL, sağlık emsalleri 2-8 milyar TL):
    # piyasa değeri hissenin %10'undan küçük olanlar alınmaz. Değer bilinmiyorsa süzülmez.
    kendi = pd_deger.get(kod) if pd_deger is not None else None
    if kendi is not None and pd.notna(kendi) and kendi > 0:
        secilen = [k for k in secilen if pd.isna(pd_deger.get(k)) or pd_deger.get(k) >= kendi * EMSAL_MIN_BOYUT]
    return secilen[:n]


def hareket_analizi_guvenli(*args, **kwargs) -> dict | None:
    """ha.analiz'i çökmeden çalıştırır. Uygulama güncellendiğinde Streamlit src/ modüllerinin eski sürümünü bellekte
    tutabiliyor (yeni parametre 'unexpected keyword' TypeError verir, 10.12.2026): önce modüller yeniden yüklenir,
    olmazsa emtia/makro adımı olmadan denenir, o da olmazsa None döner ve ekranda 'açıklanamadı' yazar."""
    import importlib
    import sys

    from src import hareket_analizi as ha
    try:
        return ha.analiz(*args, **kwargs)
    except Exception as e:
        print(f"[uyari] hareket analizi: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        from src import faktor_ayristirma as fa
        importlib.reload(fa)
        ha = importlib.reload(ha)
        return ha.analiz(*args, **kwargs)
    except Exception as e:
        print(f"[uyari] hareket analizi (yeniden yükleme sonrası): {type(e).__name__}: {e}", file=sys.stderr)
    try:
        sade = {k: v for k, v in kwargs.items() if k not in ("faktorler", "emsal_notu")}
        return ha.analiz(*args, **sade)
    except Exception as e:
        print(f"[uyari] hareket analizi (emtiasız): {type(e).__name__}: {e}", file=sys.stderr)
        return None


def hareket_bolumu(kod: str, ad: str | None) -> None:
    """'Neden düştü / yükseldi?' kutusu. Bilgi amaçlı; kararı etkilemez."""
    from src import hareket_analizi as ha

    bolum("Neden düştü / yükseldi")
    donem = st.segmented_control("Dönem", list(ha.DONEMLER), default="Günlük", key="hareket_donem",
                                 label_visibility="collapsed") or "Günlük"
    gun = ha.DONEMLER[donem]
    try:
        hisse = fiyat_gecmisi_1y(kod)
    except Exception as e:
        st.caption(f"Fiyat verisi alınamadı: {e}")
        return
    if hisse is None:
        st.caption("Fiyat verisi alınamadı.")
        return
    try:
        endeks = endeks_1y("XU100")
    except Exception:
        endeks = None
    sektor = hisse_sektoru(kod)
    emsaller = {}
    if sektor:
        try:
            secilen = hareket_emsalleri(kod, sektor)
            isler = {e: arka_plan(fiyat_gecmisi_1y, e) for e in secilen}
            for e, is_ in isler.items():
                try:
                    df = is_.result(timeout=60)
                except Exception:
                    df = None
                if df is not None:
                    emsaller[e] = df["Close"]
        except Exception:
            pass
    try:
        dis = dis_etken_serileri()
    except Exception:
        dis = {}
    from src import faktor_ayristirma as fa
    anahtarlar = hisse_faktor_anahtarlari(kod, sektor)
    faktorler = None
    if anahtarlar:
        try:
            faktorler = faktor_serileri(tuple(anahtarlar)) or None
        except Exception:
            faktorler = None
    enflasyon = None
    if gun >= 126:
        try:
            from src import getiri
            enflasyon = getiri.son_yillik_tufe()
        except Exception:
            enflasyon = None
    s = hareket_analizi_guvenli(hisse, endeks, emsaller, dis, hareket_olaylari(kod, ad, HAREKET_PENCERE[gun]), gun=gun,
                                sektor=sektor, enflasyon=enflasyon, faktorler=faktorler,
                                emsal_notu=fa.emsal_yok_notu(kod))
    if s is None:
        st.caption("Bu dönem için hareket açıklanamadı (veri hatası). Diğer dönemleri deneyebilirsiniz.")
        return
    toplam = s["toplam"]
    st.markdown(f"**{donem}:** {fark_html(toplam)}. {eksi(s['ozet'])}", unsafe_allow_html=True)
    try:
        son_gun = hisse.index[-1]
        st.caption(f"Son fiyat günü: {son_gun:%d.%m.%Y}, kapanış {_sayi_tr(float(hisse['Close'].iloc[-1]), 2)} TL"
                   + (f" · BIST 100 verisi {endeks.index[-1]:%d.%m.%Y} (gün farkı var)"
                      if endeks is not None and len(endeks) and endeks.index[-1] != son_gun else ""))
    except Exception:
        pass
    if toplam is None:
        return
    satirlar = []
    for p in s["parcalar"]:
        satirlar.append(f"<div class='madde' style='display:flex;justify-content:space-between;gap:12px'>"
                        f"<span><b>{p['ad']}</b><br><span class='kucuk'>{p['aciklama']}</span></span>"
                        f"{fark_html(p['deger'])}</div>")
    if s["dis"]:
        dis_metin = " · ".join(ha.dis_etken_metni(d)
                               for d in s["dis"])
        satirlar.append(f"<div class='madde'><b>Piyasa göstergeleri (hisseye katkı değil)</b><br><span class='kucuk'>{dis_metin}</span></div>")
    if s["hacim"] is not None:
        satirlar.append(f"<div class='madde'><b>Hacim</b><br><span class='kucuk'>Dönem ortalaması önceki 50 günün "
                        f"{_sayi_tr(s['hacim'], 1)} katı</span></div>")
    anlasma = [o for o in (s.get("olaylar") or []) if o.get("ek_bilgi")][:3]
    if anlasma:
        metin = "<br>".join(f"{o['tarih']:%d.%m} · {o['ek_bilgi']}" if hasattr(o.get("tarih"), "strftime")
                            else o["ek_bilgi"] for o in anlasma)
        satirlar.append(f"<div class='madde'><b>KAP anlaşmaları (bilgi; büyükleri de tek başına alım nedeni değil)</b><br>"
                        f"<span class='kucuk'>{metin}</span></div>")
    st.markdown("".join(satirlar), unsafe_allow_html=True)
    baglam = emtia_haber_basliklari(tuple(anahtarlar), HAREKET_PENCERE[gun]) if anahtarlar else []
    if baglam:
        with st.expander(f"Emtia ve sektör başlıkları ({len(baglam)}; bağlam, neden sayılmaz)"):
            haber_listesi(baglam[:15])
    def _etiketli(o: dict) -> dict:
        ek = "Aracı kurum alımı: kısa vadeli işlem olabilir" if o.get("kisa_vade") else o.get("etiket")
        ek = " · ".join(x for x in (ek, o.get("ek_bilgi")) if x)
        return {**o, "kaynak": f"{o.get('kaynak') or ''} · {ek}"} if ek else o

    if s["olaylar"]:
        with st.expander(f"Dönemin olayları ({len(s['olaylar'])}, önem sırasıyla)"):
            haber_listesi([_etiketli(o) for o in s["olaylar"][:20]])
    _aciklama("Payları nasıl hesaplıyoruz", "Kurallarla hesaplanır: piyasa payı = beta × BIST 100; sektör payı = benzer hisselerin ortancası − "
               "BIST 100 (en az 3 emsal; piyasa değeri hissenin %10'undan küçük olanlar alınmaz; borsada gerçek emsali "
               "olmayan şirkette hesaplanmaz); emtia/makro payı = son 1 yılın haftalık verisiyle ölçülen duyarlılık × "
               "emtianın dönemdeki değişimi (ilişki istatistiksel olarak zayıfsa 'açıklanamadı' denir, katkı sayılmaz); "
               "kalan şirkete özeldir. "
               "Kurum hedef güncellemeleri neden sayılmaz, çünkü hedefler çoğu zaman fiyatı izler.")


# ---------------------------------------------------------------- teknik ve temel bilgi ekranları

AKSIYON_RENK = {"AL": "#1f9d55", "NÖTR": "#8a8f98", "SAT": "#d64545"}
GENEL_ETIKETLER = ["Güçlü sat", "Sat", "Nötr", "Al", "Güçlü al"]


@st.cache_data(ttl=3600, show_spinner=False)
def teknik_gorunum(kod: str) -> dict | None:
    from src import teknik_gorunum as tg
    df = fiyat_gecmisi_1y(kod)
    return tg.hesapla(df) if df is not None and len(df) >= 30 else None


def _gosterge_tablosu(baslik: str, satirlar: list[dict]) -> None:
    import html as _h
    st.markdown(f"**{baslik}**")
    govde = "".join(
        f"<div class='madde' style='display:flex;justify-content:space-between'>"
        f"<span>{_h.escape(x['ad'])}</span><span><span class='kucuk'>{_sayi_tr(x['deger'], 2) if x['deger'] is not None else '–'}</span>"
        f" &nbsp;<b style='color:{AKSIYON_RENK.get(x['aksiyon'], '#8a8f98')}'>{x['aksiyon'] or '–'}</b></span></div>"
        for x in satirlar)
    st.markdown(govde, unsafe_allow_html=True)


def teknik_gorunum_bolumu(kod: str) -> None:
    """Bilgi ekranı: osilatörler ve ortalamalar için AL/NÖTR/SAT sayımı. Kararı etkilemez."""
    try:
        t = teknik_gorunum(kod)
    except Exception as e:
        st.caption(f"Teknik görünüm hesaplanamadı: {e}")
        return
    if not t:
        st.caption("Teknik görünüm için yeterli fiyat geçmişi yok.")
        return
    st.caption("Günlük göstergeler kısa vade içindir. 6-12 aylık alım kuralı haftalık göstergelere bakar; buradaki sayım karara "
               "girmez.")
    say = t["sayim"]
    konum = (t["puan"] + 1) / 2 * 100  # -1..1 -> 0..100
    dilimler = "".join(
        f"<div style='flex:1;text-align:center;font-size:.75em;padding-top:4px;"
        f"color:{'inherit' if e == t['genel'] else '#8a8f98'};font-weight:{700 if e == t['genel'] else 400}'>{e}</div>"
        for e in GENEL_ETIKETLER)
    st.markdown(
        f"<div style='margin:6px 0 2px'><b>Genel: {t['genel']}</b></div>"
        "<div style='position:relative;height:10px;border-radius:6px;"
        "background:linear-gradient(90deg,#d64545,#f0a35e,#c9c9c9,#8bc34a,#1f9d55)'>"
        f"<div style='position:absolute;left:calc({konum:.0f}% - 7px);top:-4px;width:14px;height:18px;"
        "border-radius:4px;background:#222;border:2px solid #fff'></div></div>"
        f"<div style='display:flex'>{dilimler}</div>"
        f"<div style='display:flex;gap:18px;margin-top:6px'>"
        f"<span style='color:{AKSIYON_RENK['AL']}'><b>{say['AL']}</b> al</span>"
        f"<span style='color:{AKSIYON_RENK['NÖTR']}'><b>{say['NÖTR']}</b> nötr</span>"
        f"<span style='color:{AKSIYON_RENK['SAT']}'><b>{say['SAT']}</b> sat</span></div>",
        unsafe_allow_html=True)
    _gosterge_tablosu("Osilatörler", t["osilatorler"])
    _gosterge_tablosu("Hareketli ortalamalar (fiyat üstündeyse AL)", t["ortalamalar"])
    st.caption("Günlük kapanışlarla, yaygın kurallarla hesaplanır (RSI 30/70, CCI ±100, MACD sinyal kesişimi, "
               "ADX 25 üstünde yön). Yalnızca bilgi amaçlıdır; taramadaki puanı ve kararı etkilemez.")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def temel_veri(kod: str, banka: bool) -> dict:
    """Özet bilgiler ve çeyreklik tablolar: depodaki hazır veri tazeyse o, değilse canlı."""
    hazir = hazir_kayit(f"temel_{kod}")
    if hazir is not None:
        return hazir[0]
    sonuc = sr.temel_tablolar(kod, banka)
    yerel_kaydet(f"temel_{kod}", sonuc)
    return sonuc


def _buyuk_tl(v: float | None) -> str:
    if v is None:
        return "–"
    a = abs(v)
    for bolen, ek in ((1e12, " trilyon"), (1e9, " milyar"), (1e6, " milyon")):
        if a >= bolen:
            return f"{_sayi_tr(v / bolen, 1)}{ek} TL"
    return f"{_sayi_tr(v, 0)} TL"


GELIR_KALEMLERI = {"Satışlar": "satis", "Brüt kâr": "brut_kar", "Esas faaliyet kârı": "esas_faaliyet",
                   "FAVÖK": "favok", "Net kâr": "net_kar"}


def gelir_kalemleri(gs: pd.DataFrame, finans: bool = False) -> dict[str, str]:
    """Grafikte yalnızca verisi olan kalemler. Finans şirketinde satış yerine faaliyet gelirleri/primler,
    brüt kâr ve FAVÖK yok."""
    kalemler = dict(GELIR_KALEMLERI)
    if finans:
        kalemler = {("Faaliyet gelirleri" if a == "Satışlar" else a): c for a, c in kalemler.items()
                    if c not in ("brut_kar", "favok")}
    return {a: c for a, c in kalemler.items() if c in gs and gs[c].notna().any()}


def gelir_grafigi(gs: pd.DataFrame, finans: bool = False) -> None:
    import altair as alt

    kalemler = gelir_kalemleri(gs, finans)
    if not kalemler:
        st.caption("Gelir tablosunda grafiğe dökülecek kalem bulunamadı.")
        return
    secim = "Net kâr" if "Net kâr" in kalemler else next(iter(kalemler))
    c = kalemler[secim]
    veri = pd.DataFrame({"donem": gs.index, "ceyrek": gs[c] / 1e9, "yillik": gs[f"{c}_yillik"] / 1e9}).dropna(subset=["ceyrek"])
    if veri.empty:
        st.caption(f"{secim} için veri yok.")
        return
    x = alt.X("donem:N", title=None, sort=None)
    cubuk = alt.Chart(veri).mark_bar(color="#94a3b8").encode(x=x, y=alt.Y("ceyrek:Q", title="milyar TL"))
    cizgi = alt.Chart(veri.dropna(subset=["yillik"])).mark_line(color="#f59e0b", point=True).encode(x=x, y="yillik:Q")
    veri["etiket"] = [f"{d} · çeyrek {_sayi_tr(c, 2)}" + (f" · yıllık {_sayi_tr(y_, 2)}" if pd.notna(y_) else "")
                      + " milyar TL" for d, c, y_ in zip(veri["donem"], veri["ceyrek"], veri["yillik"])]
    grafik = alt.layer(cubuk, cizgi, *dokun_katmanlari(veri, x, "donem"))
    grafik_goster(grafik.properties(height=220))
    st.caption("Gri çubuk çeyrek, turuncu çizgi son 4 çeyreğin toplamı.")


def akis_grafigi(adimlar: list[dict]) -> None:
    """Hasılattan net kâra şelale grafiği (son 4 çeyrek)."""
    import altair as alt

    satirlar, seviye = [], 0.0
    for i, a in enumerate(adimlar):
        if a["tur"] == "toplam":
            bas, son, renk = 0.0, a["deger"], "#64748b"
            seviye = a["deger"]
        else:
            bas, son = seviye, seviye + a["deger"]
            renk = "#d64545" if a["deger"] < 0 else "#1f9d55"
            seviye = son
        satirlar.append({"sira": i, "ad": a["ad"], "bas": bas / 1e9, "son": son / 1e9, "ucu": max(bas, son) / 1e9,
                         "renk": renk,
                         "etiket": _buyuk_tl(a["deger"])})
    df = pd.DataFrame(satirlar)
    y = alt.Y("ad:N", sort=alt.SortField("sira"), title=None)
    cubuk = alt.Chart(df).mark_bar().encode(y=y, x=alt.X("bas:Q", title="milyar TL"), x2="son:Q",
                                            color=alt.Color("renk:N", scale=None))
    yazi = alt.Chart(df).mark_text(align="left", dx=4, fontSize=11).encode(
        y=y, x="ucu:Q", text="etiket:N")
    grafik_goster((cubuk + yazi).properties(height=34 * len(df)))


def karne_grafigi(maddeler: list[dict]) -> None:
    import html as _h
    satirlar = []
    for m in maddeler:
        p = m["puan"]
        renk = "#8a8f98" if p is None else ("#1f9d55" if p >= 4 else "#f59e0b" if p >= 3 else "#d64545")
        genislik = 0 if p is None else p / 5 * 100
        satirlar.append(
            f"<div class='madde'><div style='display:flex;justify-content:space-between'><b>{_h.escape(m['ad'])}</b>"
            f"<b style='color:{renk}'>{'puan yok' if p is None else _sayi_tr(p, 1) + ' / 5'}</b></div>"
            f"<div style='height:6px;border-radius:4px;background:rgba(138,143,152,.2);margin:4px 0'>"
            f"<div style='height:6px;border-radius:4px;width:{genislik:.0f}%;background:{renk}'></div></div>"
            f"<span class='kucuk'>{_h.escape(m['aciklama'])}</span></div>")
    st.markdown("".join(satirlar), unsafe_allow_html=True)


# ---------------------------------------------------------------- bilanço analisti ve hisse dosyası (22.12.2026)
# Kurallar src/bilanco_analisti.py ve src/hisse_dosyasi.py'de, satırlar src/hisse_ekrani.py'de; yapay zeka yok, puana ve
# listelere girmez. Sayfadaki yeri: `neden_bolumu` ve `bilanco_bolumu`.

@st.cache_data(ttl=7 * 86400, max_entries=300, show_spinner=False)
def kap_bilanco_oku(no: str) -> dict | None:
    """KAP'taki tek finansal raporun özeti. Yayımlanmış bildirim değişmez, bu yüzden uzun saklanır.
    Özete alan eklenince bu metni değiştirin (önbellek anahtarıdır): nakit akış satırları 28.12.2026."""
    from src import kap_bilanco as kb
    return kb.indir(no)


@st.cache_data(ttl=1800, show_spinner=False)
def bilanco_dosyasi(kod: str, sektor: str | None) -> dict:
    """{analiz, zaman}: KAP listesi yarım saatte bir okunur, yeni bilanço böyle kendiliğinden girer.
    Bilanço hazır veri paketinde varsa ve yenisi çıkmadıysa yeniden indirilmez; KAP kapalıysa son okunan gösterilir."""
    from src import bilanco_analisti as ba, borc_kaynagi as bk, doviz_borcu, fiyat_buyume, hisse_dosyasi as hd, kap_yatirim, ortak_para, tms29, toparlanma as tp

    ad = f"dosya_{kod}"
    kayit = hazir_kayit(ad)
    d = hd.kap_oku(kod, kayit[0] if kayit else None, kap_bilanco_oku)
    if not kayit or d is not kayit[0]:
        yerel_kaydet(ad, d)
    tms29_hazirla()
    analiz = ba.analiz(kod, d["k"], sektor, tms29.carpan)
    try:
        buyume = fiyat_buyume.gerceklesen(kod, d["k"], tms29.carpan)
    except Exception as e:      # bu bölümdeki hata bilançoyu ve borcu düşürmesin
        print(f"[uyari] büyüme {kod}: {type(e).__name__}: {e}", file=sys.stderr)
        buyume = None
    try:
        ortak = ortak_para.hesapla(kod, ortak_kaydi(), d["k"], ba.endeksleme(d["k"], kod)[1] if (d["k"] or {}).get("son") else None, _tufe_endeksi(),
                                   datetime.now(TR_SAAT).date())
    except Exception as e:
        print(f"[uyari] ortak {kod}: {type(e).__name__}: {e}", file=sys.stderr)
        ortak = None
    try:
        toparlanma = tp.hesapla(kod, d["k"], sektor, tms29.carpan, toparlanma_kaydi(), datetime.now(TR_SAAT).date())
    except Exception as e:
        print(f"[uyari] toparlanma {kod}: {type(e).__name__}: {e}", file=sys.stderr)
        toparlanma = None
    return {"analiz": analiz, "zaman": d["zaman"], "buyume": buyume, "ortak": ortak, "toparlanma": toparlanma,
            "borc": bk.hesapla(kod, d["k"], sektor, tms29.carpan, doviz=doviz_borcu.hisse(doviz_borcu.kayit_oku(), kod, (d["k"] or {}).get("no")),
                               takvim=kap_yatirim.hisse(y, kod, datetime.now(TR_SAAT).date()) if (y := kap_yatirim.oku()) else None, analiz=analiz)}


DOSYA_ILK, DOSYA_BEKLE = 3, 20   # sn; ikinci bekleme sırasında sayfanın geri kalanı görünür


def dosya_al(kod: str, sektor: str | None, bekle: float = DOSYA_BEKLE) -> dict | None:
    """Hazırsa hemen, değilse en çok `bekle` saniyede; alınamazsa None (sayfa rapordaki hazır maddelerle açılır)."""
    try:
        return arka_plan(bilanco_dosyasi, kod, sektor).result(timeout=bekle)
    except Exception as e:
        print(f"[uyari] bilanço dosyası {kod}: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def dosya_gerekceleri(kod: str, r, analiz: dict | None = None, borc_ozet: dict | None = None, bedelli: str | None = None) -> tuple[list[dict], list[dict]]:
    """(alma, almama) gerekçeleri, önem sırasıyla. borc_ozet: borç bölümünün durumu; "Neden alınır" onunla çelişmez. Fiyatın adil değere göre yeri burada yazmaz: üstteki çubukta."""
    from src import bilanco_analisti as ba, borc_ozeti, hisse_dosyasi as hd

    k, bicak = {}, False
    try:
        k = kap_sinyali(kod) or {}
    except Exception:
        pass
    try:
        dt = (r.skor or {}).get("deger_tuzagi") if isinstance(r.skor, dict) else None
        bicak = any(e["etiket"] == "Düşen bıçak" for e in hisse_etiketleri(kod, dt))
    except Exception:
        pass
    n = k.get("geri_alim_90g") or 0
    geri_alim = (f"son 90 günde {n} bildirim" if n else "program sürüyor" if k.get("geri_alim_program") else None)
    elendi = (r.karar[1].removeprefix("Ön filtreden geçemedi: ").rstrip(".")
              if r.karar and r.karar[0] == "elendi" else None)
    eski = (analiz or {}).get("durum") == "eski"   # süresi geçmiş bilançodan gerekçe yazılmaz
    oranlar = [] if eski else r.oran_maddeleri
    if ba.listede_mi(kod):   # kaynağın yıl sonu kârı bu şirketlerde şişkin: son 12 aya dayanan ucuzluk gerekçe yazılmaz
        oranlar = [m for m in oranlar if m.baslik not in ("F/K", "FD/FAVÖK")]
    alma, almama = hd.adaylar([] if eski else r.bilanco_maddeleri, oranlar, analiz, elendi,
                              sr.skor_uyarilari(r.skor) if r.skor else [],
                              (k.get("tedbir_baslik") or "") if k.get("tedbir") else None, bicak, geri_alim, bedelli)
    return [g for g in alma if not borc_ozeti.celisir(g, borc_ozet)], almama


# ---------------------------------------------------------------- sektörler

def sektor_gruplari() -> list[str]:
    from src.evren import SEKTOR_ENDEKSLERI
    return list(dict.fromkeys(SEKTOR_ENDEKSLERI.values()))


def sektor_endeksi(sektor: str) -> str | None:
    from src.evren import SEKTOR_ENDEKSLERI
    return next((e for e, a in SEKTOR_ENDEKSLERI.items() if a == sektor), None)


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def sirket_adlari() -> dict[str, str]:
    try:
        return dict(sirket_ciftleri())
    except Exception:
        return {}


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def sektor_haritasi() -> dict[str, str]:
    """Sektör endeksleri + endekste olmayanlar için elle/ad eşlemesi (yalnızca bilgi ekranları)."""
    from src import evren, sektor_eslesme

    hazir = hazir_kayit("ortak_sektor_haritasi")
    taban = dict(hazir[0]) if hazir is not None and hazir[0] else evren.sektor_haritasi()
    return sektor_eslesme.tamamla(taban, sirket_adlari())


def sektor_uyeleri_listesi(sektor: str) -> list[str]:
    return sorted(k for k, a in sektor_haritasi().items() if a == sektor)


@st.cache_data(ttl=3600, show_spinner=False)
def tarama_alt_sektor() -> dict[str, str]:
    """Asıl işe göre alt sektör haritası (config/alt_sektor.yaml); ekranda sektör adı için."""
    from src import adil_aralik as aa
    try:
        return aa.alt_sektor_haritasi()
    except Exception:
        return {}


def hisse_sektoru(kod: str) -> str | None:
    try:
        return sektor_haritasi().get(kod.upper())
    except Exception:
        return None


@st.cache_data(ttl=3600, show_spinner=False)
def sektor_gidisati(sektor: str) -> list[dict]:
    """Sektör endeksinin BIST 100'e göre gidişatı ve makro duyarlılıkları."""
    from src import sektor_durumu as sd

    uyarilar: list[dict] = []
    endeks = sektor_endeksi(sektor)
    if endeks:
        try:
            uyarilar += sd.endeks_uyarilari(sd._haftalik_endeks(endeks), sd._haftalik_endeks("XU100"), sektor)
        except Exception as e:
            uyarilar.append({"tur": "bilgi", "metin": f"Endeks verisi alınamadı: {e}"})
    uyarilar += [{"tur": "bilgi", "metin": d} for d in sd.duyarliliklar(sektor)]
    return uyarilar


def sektor_kap(uyeler: tuple[str, ...], gun: int = 7) -> list[dict]:
    """Sektör üyelerinin KAP bildirimleri, bütün BIST listesinden (devre kesiciler hariç: onlar KAP sayfasında ayrı tür)."""
    from src import kap_akisi
    kume = set(uyeler)
    return [b for b in kap_listesi(gun) or []
            if kume & set(b.get("kodlar") or [b.get("kod")]) and b.get("kategori") != kap_akisi.DEVRE]


def not_depo():
    from src import portfoy_kayit as pk

    token, yollar = _sir("GITHUB_TOKEN"), kullanici_yollari()
    if not token or not yollar:
        return None
    repo, dal = pk.kisisel_repo(sr.ayarlari_oku()["github"])
    return pk.GitHubDeposu(token, repo, dal, yol=yollar[2])


def sektor_notlari_yukle() -> list[dict]:
    from src import portfoy_kayit as pk

    if "sektor_notlari" not in st.session_state:
        depo = not_depo()
        try:
            if depo:
                metin, sha = depo.ham_oku()
                st.session_state["sektor_not_sha"] = sha
                st.session_state["sektor_notlari"] = pk.sektor_notlari_ayristir(metin)
            else:
                st.session_state["sektor_notlari"] = pk.sektor_notlari_yerel_oku() if sahip_mi() else []
        except Exception as e:
            st.warning(f"Sektör notları okunamadı: {e}")
            st.session_state["sektor_notlari"] = []
    return st.session_state["sektor_notlari"]


def sektor_notlari_kaydet(notlar: list[dict], mesaj: str) -> None:
    from src import portfoy_kayit as pk

    depo = not_depo()
    if depo:
        metin = pk.sektor_notlari_metni(notlar)
        try:
            st.session_state["sektor_not_sha"] = depo.ham_yaz(metin, st.session_state.get("sektor_not_sha"), mesaj)
        except RuntimeError:
            _, sha = depo.ham_oku()
            st.session_state["sektor_not_sha"] = depo.ham_yaz(metin, sha, mesaj)
    st.session_state["sektor_notlari"] = sorted(notlar, key=lambda n: n["tarih"], reverse=True)


def _not_html(n: dict) -> str:
    import html as _h
    metin = _h.escape(n["metin"]).replace("\n", "<br>")
    bag = n.get("baglanti") or ""
    link = f" · <a href='{_h.escape(bag)}' target='_blank'>kaynak ↗</a>" if bag.startswith(("http://", "https://")) else ""
    return f"<span class='kucuk'>{_tarih_tr(n['tarih'])}{link}</span><br>{metin}"


def _tarih_tr(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d.%m.%Y")
    except ValueError:
        return iso


def hisse_sektor_notlari(kod: str) -> None:
    """Hisse sayfasında: o hissenin sektörüne yazdığınız son notlar (varsa)."""
    sektor = hisse_sektoru(kod)
    if not sektor:
        return
    notlar = [n for n in sektor_notlari_yukle() if n["sektor"] == sektor]
    if not notlar:
        return
    with st.expander(f"{sektor} sektörü notlarınız ({len(notlar)})", expanded=True):
        for n in notlar[:3]:
            st.markdown(f'<div class="madde">{_not_html(n)}</div>', unsafe_allow_html=True)
        if len(notlar) > 3:
            st.caption("Tümü Diğer › Sektörler'de.")


@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False)
def sirket_faaliyeti(kod: str) -> str | None:
    """KAP şirket bilgilerindeki faaliyet konusu (haftada bir yenilenir)."""
    from borsapy._providers.kap import get_kap_provider
    return (get_kap_provider().get_company_details(kod) or {}).get("businessSummary")


def sirket_kutusu_bolumu(kod: str, r) -> None:
    """Hisse sayfası: "Şirket ne iş yapıyor" (faaliyet, brüt marj, şirketin açıklaması; src/sirket_kutusu.py). Satış ve
    kârın yeri Bilanço, kurum takibinin yeri Kurum tahminleri. Yalnız bilgi."""
    from src import sirket_kutusu as sk, temel_ozet as to
    try:
        faaliyet = sirket_faaliyeti(kod)
    except Exception:
        faaliyet = None
    gs = None
    try:
        v = temel_veri(kod, r.banka)
        if not (r.banka or v.get("finans_formati")):
            gs = to.gelir_serileri(v.get("gelir"))
    except Exception:
        pass
    bolum("Şirket ne iş yapıyor")
    for ad, metin in sk.satirlar(kod, faaliyet, gs, r.metrik)["satirlar"]:
        if ad == "Ne yapıyor":
            st.markdown(metin)
        elif ad in ("Brüt marj", "Şirketin açıklaması"):
            st.markdown(f"**{ad}:** {metin}")


@st.cache_data(ttl=3600, show_spinner=False)
def sektor_haberleri(sektor: str) -> list[dict]:
    from src import sektor_gelismeleri as sg
    return sg.haberler(sektor, gun=7)


@st.cache_data(ttl=3 * 3600, show_spinner=False)
def sektor_duzenleyici(sektor: str) -> list[dict]:
    from src import sektor_gelismeleri as sg
    return sg.duzenleyici(sektor, gun=14)


KURUM_TARAMA_MAX = 15


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def sektor_kurum_degisiklikleri(uyeler: tuple[str, ...], gun: int = 30) -> list[dict]:
    """Sektördeki hisselere son `gun` günde gelen kurum hedef / öneri güncellemeleri."""
    from src.kurum_tahmin import _tarih_coz, oneri_grubu
    sinir = datetime.now() - pd.Timedelta(days=gun)
    sonuc = []
    for kod in uyeler[:KURUM_TARAMA_MAX]:
        try:
            k = kurum_raporlari(kod) or {}
        except Exception:
            continue
        for r in k.get("raporlar") or []:
            t = _tarih_coz(r.get("tarih"))
            if not t or t < sinir or not isinstance(r.get("hedef"), (int, float)):
                continue
            sonuc.append({"tur": "kurum", "tarih": t, "kod": kod, "link": r.get("link") or k.get("sayfa"),
                          "kaynak": r.get("kurum") or "–", "grup": oneri_grubu(r.get("oneri")),
                          "baslik": f"{kod}: hedef {_fmt(r['hedef'])} TL" + (f" · {r['oneri']}" if r.get("oneri") else "")})
    return sonuc


TR_SAAT = ZoneInfo("Europe/Istanbul")
GELISME_ROZET = {"kap": ("KAP", "#3b82f6"), "haber": ("Haber", "#8a8f98"), "düzenleyici": ("Düzenleyici", "#b7791f"),
                 "kurum": ("Kurum", "#1f9d55")}


def _gelisme_satiri(g: dict) -> str:
    import html as _h
    ad, renk = GELISME_ROZET.get(g["tur"], ("•", "#8a8f98"))
    if g["tur"] == "düzenleyici" and g.get("kurum"):
        ad = g["kurum"]
    t = g.get("tarih")
    zaman = t.astimezone(TR_SAAT).strftime("%d.%m %H:%M") if hasattr(t, "tzinfo") and t.tzinfo else (
        t.strftime("%d.%m.%Y") if hasattr(t, "strftime") else "")
    baslik = _h.escape(g.get("baslik") or "")
    if isinstance(g.get("link"), str) and g["link"].startswith("http"):
        baslik = f"<a href='{_h.escape(g['link'])}' target='_blank'>{baslik}</a>"
    return (f"<div class='haber'>{baslik}<small><span style='color:{renk}'>{_h.escape(ad)}</span>, "
            f"{_h.escape(str(g.get('kaynak') or ''))}, {zaman}</small></div>")


def gelismeler_bolumu(sektor: str, uyeler: list[str]) -> None:
    """Sektör gelişmeleri: KAP, haber başlıkları, düzenleyici duyuruları ve kurum hedefleri; otomatik."""
    bolum("Gelişmeler")
    st.caption("Otomatik toplanır: sektördeki şirketlerin KAP bildirimleri, haber başlıkları, düzenleyici "
               "duyuruları ve kurum hedefleri. Yalnızca başlık ve bağlantı gösterilir.")
    kayitlar: list[dict] = []
    hatalar = []
    if uyeler:
        try:
            for b in sektor_kap(tuple(uyeler)):
                t = _tarih_coz_kap(b)
                kayitlar.append({"tur": "kap", "tarih": t, "kaynak": b.get("kod", ""), "link": b.get("url"),
                                 "baslik": f"{b.get('kod', '')}: {b.get('baslik', '')}"})
        except Exception as e:
            hatalar.append(f"KAP ({e})")
    for ad, fn in (("haberler", sektor_haberleri), ("düzenleyici duyuruları", sektor_duzenleyici)):
        try:
            kayitlar += fn(sektor)
        except Exception as e:
            hatalar.append(f"{ad} ({e})")
    kurum_anahtar = f"kurum_tara_{sektor}"
    if st.session_state.get(kurum_anahtar):
        try:
            kayitlar += sektor_kurum_degisiklikleri(tuple(uyeler))
        except Exception as e:
            hatalar.append(f"kurum hedefleri ({e})")

    sayilar = {t: sum(1 for k in kayitlar if k["tur"] == t) for t in GELISME_ROZET}
    secenekler = ["Tümü"] + [f"{GELISME_ROZET[t][0]} ({n})" for t, n in sayilar.items() if n]
    filtre = st.pills("Tür", secenekler, default="Tümü", key=f"gelisme_filtre_{sektor}",
                      label_visibility="collapsed") or "Tümü"
    if filtre != "Tümü":
        tur = next(t for t, (ad, _) in GELISME_ROZET.items() if filtre.startswith(ad))
        kayitlar = [k for k in kayitlar if k["tur"] == tur]

    def sira(k):
        t = k.get("tarih")
        if t is None:
            return 0.0
        return (t if t.tzinfo else t.replace(tzinfo=TR_SAAT)).timestamp()

    kayitlar.sort(key=sira, reverse=True)
    if kayitlar:
        st.markdown("".join(_gelisme_satiri(k) for k in kayitlar[:30]), unsafe_allow_html=True)
    else:
        st.caption("Bu sektör için son günlerde gelişme bulunamadı.")
    if hatalar:
        st.caption("Alınamayanlar: " + ", ".join(hatalar))
    if uyeler and not st.session_state.get(kurum_anahtar):
        if st.button(f"Kurum hedef değişikliklerini de getir (ilk {min(len(uyeler), KURUM_TARAMA_MAX)} hisse)",
                     key=f"kurum_dugme_{sektor}", use_container_width=True):
            st.session_state[kurum_anahtar] = True
            st.rerun()


def _sektor_hissesine_git() -> None:
    kod = st.session_state.get("sektor_hisse_secim")
    st.session_state["sektor_hisse_secim"] = None
    if kod:
        hisseye_git(kod)


def _tarih_coz_kap(b: dict):
    try:
        return datetime.strptime(f"{b.get('tarih', '')} {b.get('saat') or '00:00'}", "%d.%m.%Y %H:%M")
    except ValueError:
        return None


def _senaryo_dosyasi() -> Path:
    """data/sektor_senaryo.json; testler ortam değişkeniyle sahte dosya verebilir."""
    import os

    return Path(os.environ.get("SEKTOR_SENARYO_DOSYASI") or KOK / "data" / "sektor_senaryo.json")


@st.cache_data(ttl=1800, show_spinner=False)
def sektor_senaryo(yol: str, _zaman: float = 0.0) -> dict | None:
    """src/sektor_senaryo.py'nin ürettiği dosya (gizli repodan iner; her cumartesi tazelenir). Yoksa None."""
    yol = Path(yol)
    if not yol.exists():
        return None
    return json.loads(yol.read_text(encoding="utf-8"))


def _yuzde_tr(v, isaret: bool = True) -> str:
    if not isinstance(v, (int, float)) or pd.isna(v):
        return "–"
    return (f"%{v * 100:+.1f}" if isaret else f"%{v * 100:.0f}").replace(".", ",")


def _gecmis_metni(anahtar: str, r: dict) -> str:
    """'olumlu 13 hafta' + {olay, fazla, hukum} -> okunur cümle."""
    yon, _, ufuk = anahtar.partition(" ")
    fazla = r.get("fazla")
    if isinstance(fazla, (int, float)) and not pd.isna(fazla):
        oran = f"%{abs(fazla) * 100:.1f}".replace(".", ",")
        hareket = f"ortalama {oran} " + ("öndeydi" if fazla > 0 else "geride kaldı")
    else:
        hareket = "sonuç yok"
    taraf = "Lehine olanlar" if yon == "olumlu" else "Aleyhine olanlar"
    hukum = str(r.get("hukum") or "").strip("*")
    rozet = "✅" if hukum == "tuttu" else ("❌" if hukum == "tutmadı" else "⚪")
    return f"{rozet} {taraf} {ufuk} içinde {hareket} ({r.get('olay', '–')} olay) · beklenti <b>{hukum or '–'}</b>"


def _bist100_senaryo_degisimi(d: dict, bakis: str) -> float | None:
    """Sektör gücüyle aynı dönemde BIST 100 değişimi: dosyada varsa oradan, yoksa günlük kapanıştan
    (dosya tarihi ve ondan `bakis` hafta önceki son kapanış). Alınamazsa None. Yalnız gösterim."""
    v = d.get(f"bist100_{bakis}h")
    if isinstance(v, (int, float)) and not pd.isna(v):
        return float(v)
    try:
        son = pd.Timestamp(str(d.get("tarih", "")))
        df = endeks_1y("XU100")
        if df is None or pd.isna(son):
            return None
        k = df["Close"].dropna()
        k.index = pd.DatetimeIndex(k.index).tz_localize(None) if getattr(k.index, "tz", None) else pd.DatetimeIndex(k.index)
        gun = son.normalize() + pd.Timedelta(days=1)
        bit = k[k.index < gun]
        bas = k[k.index < gun - pd.Timedelta(weeks=int(bakis))]
        if bit.empty or bas.empty or (son - bit.index[-1]).days > 7:
            return None
        v = float(bit.iloc[-1] / bas.iloc[-1] - 1)
        return v if v == v and abs(v) < 10 else None
    except Exception:
        return None


def sektor_senaryo_bolumu() -> None:
    """Sektör sayfasının üstü: en güçlü sektörler ve şu an açık makro senaryolar (kurallardan; tavsiye değildir)."""
    yol = _senaryo_dosyasi()
    try:
        d = sektor_senaryo(str(yol), yol.stat().st_mtime if yol.exists() else 0.0)
    except Exception:
        d = None
    if not d:
        return
    bolum("Şu an hangi sektörler öne çıkabilir?")
    guclu = d.get("guclu_sektorler") or []
    # Yeni biçim guc_13h (+guc_26h) taşır ve 13 haftaya göre sıralıdır; eski biçimde yalnız guc_26h vardır
    anahtarlar = {k for x in guclu for k in x if k.startswith("guc_")}
    anahtar = "guc_13h" if "guc_13h" in anahtarlar else next(iter(sorted(anahtarlar)), None)
    bakis = re.sub(r"\D", "", anahtar or "") or "26"
    tarih = ".".join(reversed(str(d.get("tarih", "")).split("-")))
    parcalar = []
    if guclu:
        degerler = [x.get(anahtar) for x in guclu]
        hepsi_eksi = all(isinstance(v, (int, float)) and not pd.isna(v) and v < 0 for v in degerler)
        baslik = f"en az düşen {len(guclu)} sektör" if hepsi_eksi else f"en güçlü {len(guclu)} sektör"
        endeks_d = _bist100_senaryo_degisimi(d, bakis)
        endeks_satiri = (f"<div class='aciklama'><b>Aynı {bakis} haftada BIST 100: {_yuzde_tr(endeks_d)}</b>"
                         + (" · Bu dönemde bütün sektörler düştü; yukarıdakiler en az düşen üçü." if hepsi_eksi else "")
                         + "</div>") if endeks_d is not None else (
            "<div class='aciklama'>Bu dönemde bütün sektörler düştü; yukarıdakiler en az düşen üçü.</div>"
            if hepsi_eksi else "")
        parcalar.append(f"<div class='satir'><b>Son {bakis} haftada {baslik}</b>"
                        "<div class='dagilim'>" + "".join(
                            f"<span><b style='font-size:1rem'>{x.get('sektor')}</b>{_yuzde_tr(x.get(anahtar))}</span>"
                            for x in guclu) + "</div>" + endeks_satiri +
                        f"<div class='aciklama'>Güç: sektördeki hisselerin ortalama getirisi. Liste "
                        f"{d.get('gozden_gecirme_hafta', 26)} haftada bir gözden geçirilir. Veri: {tarih}.</div></div>")
    acik = d.get("acik_senaryolar") or []
    if acik:
        for a in acik:
            hedef = []
            if a.get("olumlu"):
                hedef.append("Lehine: " + ", ".join(a["olumlu"]))
            if a.get("olumsuz"):
                hedef.append("Aleyhine: " + ", ".join(a["olumsuz"]))
            gecmis = "<div class='aciklama'><b>Geçmişte ne oldu?</b></div>" + "".join(
                f"<div class='aciklama'>{_gecmis_metni(k, v)}</div>"
                             for k, v in (a.get("gecmiste") or {}).items() if isinstance(v, dict))
            parcalar.append(f"<div class='satir'><b>Açık senaryo:</b> {a.get('aciklama', a.get('senaryo', ''))}"
                            f"<div class='aciklama'>{' · '.join(hedef)}</div>{gecmis}</div>")
    else:
        parcalar.append("<div class='satir'>Şu an açık bir makro senaryo yok.</div>")
    ileri = _ileri_test_metni(d.get("ileri_test"))
    st.markdown("<div class='kart ozet-kart'>" + "".join(parcalar)
                + "<div class='kucuk'>⚠️ Zamanlama sonucu şanstan tam ayırt edilemiyor; ileri testte izleniyor."
                + (f" {ileri}" if ileri else "") + " Kurallardan çıkar, yatırım tavsiyesi değildir.</div></div>",
                unsafe_allow_html=True)
    tum = [x for x in (d.get("tum_sektorler") or []) if isinstance(x, dict) and x.get("sektor")]
    if tum:
        with st.expander(f"Tüm sektörler ({len(tum)}) · son {bakis} hafta"):
            tum = sorted(tum, key=lambda x: x.get(anahtar) if isinstance(x.get(anahtar), (int, float)) else -9, reverse=True)
            st.markdown("".join(f"<div class='poz-satir'><span>{x['sektor']}</span>"
                                f"<span class='sag'>{_yuzde_tr(x.get(anahtar))}</span></div>" for x in tum),
                        unsafe_allow_html=True)


def _ileri_test_metni(it) -> str:
    """ileri_test: {baslangic, hafta, "13 hafta": {tum, ortusmeyen: {gozlem, ort_fazla, onde, ort_yuzdelik}}}."""
    if not isinstance(it, dict):
        return ""
    try:
        bas = ".".join(reversed(str(it.get("baslangic", "")).split("-")))
        r = (it.get("13 hafta") or {}).get("tum") or {}
        metin = f"İleri test {bas} tarihinden beri ({it.get('hafta', '–')} hafta)"
        if isinstance(r, dict) and isinstance(r.get("ort_fazla"), (int, float)):
            metin += f": 13 haftada ortalama fazla getiri {_yuzde_tr(r['ort_fazla'])}"
            if r.get("gozlem") is not None:
                metin += f" ({r['gozlem']} gözlem)"
        return metin + "."
    except Exception:
        return ""


def sekme_sektorler() -> None:
    from src import portfoy_kayit as pk

    bolum("Sektörler")
    sektor_senaryo_bolumu()
    notlar = sektor_notlari_yukle()
    sektorler = sektor_gruplari()
    sektor = st.selectbox("Sektör", sektorler, key="sektor_secim")
    try:
        uyeler = sektor_uyeleri_listesi(sektor)
    except Exception as e:
        uyeler = []
        st.caption(f"Sektördeki hisseler alınamadı: {e}")

    # 1) Otomatik gelişmeler
    gelismeler_bolumu(sektor, uyeler)

    # 2) Sektör gidişatı
    bolum("Sektörün durumu")
    try:
        gidisat = sektor_gidisati(sektor)
    except Exception as e:
        gidisat = []
        st.caption(f"Sektör durumu alınamadı: {e}")
    if gidisat:
        st.markdown("".join(f'<div class="madde">{_nokta(u.get("tur"))}{u.get("metin", "")}</div>'
                            for u in gidisat), unsafe_allow_html=True)
    else:
        st.caption("Sektör için özel bir uyarı yok.")

    # 3) Hisseler
    bolum(f"Sektördeki hisseler ({len(uyeler)})")
    secili = endeks_filtresi("sektor_endeks") if uyeler else None
    if secili is not None:
        uyeler = [k for k in uyeler if k in secili]
        if not uyeler:
            st.caption("Bu sektörde seçilen endekste hisse yok.")
    if uyeler:
        st.pills("Hisseye git", uyeler, key="sektor_hisse_secim", on_change=_sektor_hissesine_git,
                 label_visibility="collapsed")
        if st.button(f"{sektor} hisselerini puanla", use_container_width=True, key="sektor_puanla"):
            try:
                st.session_state["sektor_tarama"] = (sektor, tarama_calistir(tuple(uyeler)))
            except Exception as e:
                st.error(f"Puanlanamadı: {type(e).__name__}: {e}")
        sonuc = st.session_state.get("sektor_tarama")
        if sonuc and sonuc[0] == sektor and isinstance(sonuc[1], pd.DataFrame):
            tarama_kartlari(sonuc[1])
    else:
        st.caption("Sektördeki hisse listesi şu an alınamadı.")

    # 4) İsteğe bağlı kendi notları
    bu_sektor = [n for n in notlar if n["sektor"] == sektor]
    with st.expander(f"Kendi notlarım (isteğe bağlı){f' · {len(bu_sektor)}' if bu_sektor else ''}"):
        if not kullanici_yollari():
            st.caption("Giriş yapmadınız: notlarınız yalnızca bu tarayıcı oturumunda durur.")
        with st.form("sektor_notu", clear_on_submit=True):
            metin = st.text_area("Not", max_chars=pk.NOT_MAX, height=80)
            baglanti = st.text_input("Kaynak linki (isteğe bağlı)")
            if st.form_submit_button("Kaydet", use_container_width=True):
                try:
                    yeni = pk.sektor_notu_dogrula({"sektor": sektor, "metin": metin, "baglanti": baglanti})
                    sektor_notlari_kaydet(notlar + [yeni], f"Sektör notu: {sektor}")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))
        for i, n in enumerate(bu_sektor):
            k1, k2 = st.columns([5, 1])
            k1.markdown(f'<div class="madde">{_not_html(n)}</div>', unsafe_allow_html=True)
            if k2.button("Sil", key=f"not_sil_{i}", help="Notu sil"):
                kalan = [x for x in notlar if x is not n]
                try:
                    sektor_notlari_kaydet(kalan, f"Sektör notu silindi: {sektor}")
                    st.rerun()
                except Exception as e:
                    st.error(f"Silinemedi: {e}")


# ---------------------------------------------------------------- KAP

@st.cache_data(ttl=900, show_spinner=False)
def kap_listesi(gun: int) -> list[dict] | None:
    """Payı borsada işlem gören bütün şirketlerin son bildirimleri. KAP yanıt vermezse hata (önbelleğe girmez)."""
    try:
        from src import kap_akisi
    except ImportError:
        return None
    paylar = {_secimden_kod(x) for x in hisse_listesi()}
    try:
        oncelik = set(endeks_uyeleri("XU100"))
    except Exception:
        oncelik = set()
    return kap_akisi.son(gun, paylar=paylar if len(paylar) > 300 else None, oncelik=oncelik)   # liste alınamadıysa süzme


HABER_TURLERI = ["KAP", "Gündem", "Dünya", "Döviz", "Altın", "Emtia", "Hisse"]
# "Neden düştü / yükseldi" varlıkları (config/faktorler.yaml 'emtia') Emtia sayfasında: EMTIA_NEDEN
AYRISMA_ACIKLANAMAYAN = ("haberler, merkez bankası alımları, fon akışları, spekülatif pozisyonlar gibi ölçülemeyen "
                         "etkenler")
BIST_ACIKLANAMAYAN = "yerel siyaset, faiz kararları, yabancı akışı, şirket haberleri gibi ölçülemeyen etkenler"
PETROL_NOTU = (
    "**Petrol düşerse / yükselirse kim etkilenir?** Türkiye petrolü dışarıdan aldığı için petrol düşüşü genelde "
    "ülkeye yarar: cari açık, enflasyon ve kur üzerindeki baskı azalır; yükseliş tersini yapar.\n"
    "- **Düşüşten kazananlar:** havayolları (THYAO, PGSUS; yakıt en büyük giderleri), kimya ve plastik (PETKM; "
    "ucuz girdi), taşımacılık.\n"
    "- **Karışık:** Tüpraş (elindeki stok değer kaybeder, asıl kazanç rafineri marjından gelir).\n"
    "- **Düşüşten kaybedenler:** petrol arama ve üretim şirketleri.\n\n"
    "Genel ilişkiyi anlatan bilgi notudur, al-sat işareti değildir.")
EMTIA_DONEMLER = {"Haftalık": 7, "Aylık": 30, "3 Aylık": 91, "6 Aylık": 182, "1 Yıllık": 365}


@st.cache_data(ttl=3600, show_spinner=False)
def emtia_aciklama_verisi(varlik: str, gun: int) -> dict | None:
    from src import faktor_ayristirma as fa
    ayar = fa.ayarlari_oku()
    tanim = (ayar.get("emtia") or {}).get(varlik)
    if not tanim:
        return None
    seriler = faktor_serileri(tuple([tanim["hedef"]] + list(tanim.get("faktorler", []))))
    return fa.emtia_aciklamasi(varlik, seriler, gun, ayar)


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def mkk_yatirimci() -> list:
    """MKK aylık pay senedi yatırımcı sayısı (son 12 ay); alınamazsa boş liste (12 saat bellekte)."""
    from src import bist_baglam as bb
    if "pytest" in sys.modules:
        return []
    try:
        return bb.yatirimci_oku()
    except Exception as e:
        print(f"[uyari] MKK yatırımcı: {type(e).__name__}: {e}", file=sys.stderr)
        return []


def bist_baglam_bolumu() -> None:
    """BIST 100 için bilgi amaçlı bağlam: yabancı payı ve akışı, tahvil, yatırımcı sayısı, CDS notu (Dolar/TL ve dünya
    endeksleri kendi tablolarında). Piyasa geneli F/K, PD/DD ve kâr verimi kendi bölümünde (`piyasa_degerleme_bolumu`)."""
    from src import bist_baglam as bb
    from src import sektor_bilgi

    satirlar = []
    try:
        satirlar.append(bb.yabanci_payi_metni(bb.yabanci_payi(evren())))
    except Exception as e:
        print(f"[uyari] yabancı payı: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        satirlar.append(sektor_bilgi.yabanci_akis_satiri())
    except Exception as e:
        print(f"[uyari] yabancı akışı: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        satirlar.append(bb.tahvil_satiri(kuresel_veri(bekle=0)[0]))
    except Exception as e:
        print(f"[uyari] tahvil satırı: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        satirlar.append(bb.yatirimci_satiri(mkk_yatirimci()))
    except Exception as e:
        print(f"[uyari] yatırımcı sayısı: {type(e).__name__}: {e}", file=sys.stderr)
    if not any(satirlar):
        return
    bolum("Yabancı payı, tahvil ve yatırımcı")
    st.markdown("\n".join(f"- {m}" for m in satirlar if m))
    st.caption(bb.CDS_NOTU)


def piyasa_degerleme_bolumu() -> None:
    """Piyasa > Piyasa pahalı mı: BIST geneli F/K, PD/DD ve kâr verimi ile faiz farkı, 10 yıllık ortancayla. Yalnız bilgi."""
    from src import piyasa_degerleme as pdeg

    try:
        o = json.loads((RAPORLAR / "piyasa_degerleme.json").read_text(encoding="utf-8"))
        b, k, kv = o.get("bugun") or {}, o.get("kiyas") or {}, o.get("kar_verimi") or {}
        satirlar = []
        for c, ad, n in (("fk", "F/K", 1), ("pddd", "PD/DD", 2)):
            if b.get(c):
                x = k.get(c) or {}
                satirlar.append([ad, f"<b>{_sayi_tr(b[c], n)}</b>", _sayi_tr(x.get("ortanca_10y"), n),
                                 pdeg.KISA_IFADE.get(x.get("ifade"), "–")])
        if kv.get("fark") is not None:
            x = kv.get("fark_kiyas") or {}
            satirlar.append(["Kâr verimi eksi faiz (puan)", f"<b>{_sayi_tr(kv['fark'], 1).replace('-', '−')}</b>",
                             _sayi_tr(x.get("ortanca_10y"), 1).replace("-", "−"),
                             pdeg.KISA_IFADE.get(x.get("ifade"), x.get("ifade") or "–")])
        uzun = [m for m in (pdeg.satir(o), pdeg.kar_verimi_satiri(o)) if m]
    except FileNotFoundError:
        return
    except Exception as e:
        print(f"[uyari] piyasa değerlemesi: {type(e).__name__}: {e}", file=sys.stderr)
        return
    if not satirlar:
        return
    bolum("Piyasa pahalı mı", "BIST geneli")
    tablo(satirlar, ["Ölçü", "Bugün", "10 yıl ortancası", "Yorum"])
    _aciklama("Piyasa değerlemesi nasıl okunur", *uzun, "Dağılımı ve sepeti değiştirmez.")


def faiz_ve_dagilim_bolumu(pv: dict | None = None) -> None:
    """Piyasa > Faiz ve dağılım: reel faizin tek yeri. Bant tablosu, dağılımın nedeni, piyasa işareti ve izlemedeki
    döviz kuralı. Hedef payların kendisi Bugün'de."""
    from src import birlesik_strateji as bs

    bugun = datetime.now(TR_SAAT).date()
    bolum("Faiz ve dağılım")
    try:
        kapi = (pv or {}).get("kapi") or piyasa_kapisi() or {}
    except Exception:
        kapi = {}
    try:
        h = bs.hedef()
    except Exception:
        h = None
    try:
        ne_olursa_paneli(h, bugun)
    except Exception as e:  # bilgi paneli; hata sayfayı düşürmesin
        print(f"[uyari] ne-olursa paneli: {type(e).__name__}: {e}", file=sys.stderr)
    fark = kapi.get("fark")
    if kapi.get("rejim") in ("yukselis", "dusus") and isinstance(fark, (int, float)):
        ad, yer = ("Güçlü", "üstünde") if kapi["rejim"] == "yukselis" else ("Zayıf", "altında")
        st.markdown(f"**Piyasa işareti: {ad}.** BIST 100, 40 haftalık ortalamanın %{abs(fark) * 100:.0f} {yer}; yalnız bilgi.")
    with st.expander("Dağılım nasıl belirleniyor"):
        satirlar = []
        if h and h.get("dagilim"):
            satirlar.append(_reel_faiz_nedeni(h))
            satirlar.append(f"Hedef paylar {_tarih_tr_kisa(h.get('tarih'))} dengelemesinde belirlendi ve dengelemeye kadar "
                            "değişmez. Strateji kâğıt üzerinde izlenir, alım talimatı değildir.")
            try:
                if not bs.kapi_dagilima_bagli() and (notu := bs.kapiya_gore_dagilim(h["dagilim"], kapi.get("rejim"))[1]):
                    satirlar.append(notu)
            except Exception as e:
                print(f"[uyari] piyasa işareti: {type(e).__name__}: {e}", file=sys.stderr)
        if kapi.get("ort40h") and kapi.get("veri_tarihi"):
            satirlar.append(f"Piyasa işareti: BIST 100 {_fmt(kapi.get('endeks'))}, 40 haftalık basit ortalama "
                            f"{_fmt(kapi['ort40h'])} (Cuma kapanışlı haftalık mumlar, son veri "
                            f"{kapi['veri_tarihi']:%d.%m.%Y}{_veri_saati_metni(pv)}).")
        rf = (h or {}).get("reel_faiz")
        durum = ("durumu bilinmiyor" if rf is None else "şu an açık olurdu" if rf < 0 else "şu an kapalı")
        satirlar.append("Döviz kuralı (izlemede, canlı değil): reel faiz eksiye düşerse katılım fonunun yarısı dövize (yarı "
                        f"yarıya dolar ve euro) geçer; {durum}. İleri kayıt 13.12.2026'da başladı, sonucu Diğer › "
                        "Raporlar'daki İzlemedeki kurallar tablosunda.")
        for s in satirlar:
            st.markdown(f"- {s}")


def emtia_neden_bolumu(varliklar: list[str], anahtar: str) -> None:
    """Neden düştü / yükseldi: etkenlerin ölçülen katkısı ve açıklanamayan kısım. BIST 100 Piyasa'da, altın, gümüş ve
    dolar Emtia'da; tek varlıkta seçim düğmesi çıkmaz."""
    from src import faktor_ayristirma as fa
    bolum("Neden düştü / yükseldi", varliklar[0] if len(varliklar) == 1 else "")
    varlik = varliklar[0]
    if len(varliklar) > 1:
        varlik = st.segmented_control("Varlık", varliklar, default=varlik, key=f"{anahtar}_neden_varlik",
                                      label_visibility="collapsed") or varlik
    aciklanamayan = BIST_ACIKLANAMAYAN if varlik == "BIST 100" else AYRISMA_ACIKLANAMAYAN
    donem = st.segmented_control("Dönem", list(EMTIA_DONEMLER), default="Aylık", key=f"{anahtar}_neden_donem",
                                 label_visibility="collapsed") or "Aylık"
    try:
        with st.spinner("Etkenler hesaplanıyor…"):
            r = emtia_aciklama_verisi(varlik, EMTIA_DONEMLER[donem])
    except Exception as e:
        st.caption(f"Hesaplanamadı: {e}")
        return
    if not r or r.get("toplam") is None:
        st.caption("Bu varlık için veri alınamadı (Yahoo Finance/FRED). Bir süre sonra yeniden deneyin.")
        return
    st.markdown(eksi(r["ozet"].replace(f"{varlik} {fa._yuzde(r['toplam'])}", f"**{varlik}** {fark_html(r['toplam'])}", 1)),
                unsafe_allow_html=True)
    satirlar = [[f["ad"], eksi(fa.degisim_metni(f).removeprefix(f["ad"]).lstrip(": ")),
                 "<span class='sonuk'>ilişki zayıf</span>" if f["katki"] is None else fark_html(f["katki"])]
                for f in r["satirlar"]]
    if r.get("aciklanamayan") is not None:
        satirlar.append(["Açıklanamayan", "", fark_html(r["aciklanamayan"])])
    tablo(satirlar, ["Etken", "Kendi değişimi", "Katkısı"])
    try:
        ayar = fa.ayarlari_oku()["emtia"][varlik]
        baglam = emtia_haber_basliklari(tuple([ayar["hedef"]] + list(ayar.get("faktorler", []))),
                                        EMTIA_DONEMLER[donem])
    except Exception:
        baglam = []
    if baglam:
        with st.expander(f"Dönemin ilgili başlıkları ({len(baglam)})"):
            haber_listesi(baglam[:15])
    _aciklama("Katkılar nasıl ölçülüyor", f"Açıklanamayan kısım: {aciklanamayan}.",
              "Genel kural: " + "; ".join(f"{f['ad']} {f['kural']}" for f in r["satirlar"] if f.get("kural")) + ".",
              r.get("not") or "", "Katkılar son 2 yılın haftalık verisiyle ölçülen duyarlılıktan hesaplanır (Yahoo Finance, FRED). "
               "'Genel kural' piyasanın bilinen eğilimidir (ör. dolar güçlenince altın baskılanır); ölçülen ilişki "
               "dönemden döneme değişebilir.")


@st.cache_data(ttl=900, show_spinner=False)
def kategori_haberleri(ad: str) -> list[dict]:
    from src import sektor_gelismeleri as sg
    return sg.kategori(ad)


@st.cache_data(ttl=1800, show_spinner=False)
def hisse_haberleri(kod: str, ad: str | None, gun: int = 14) -> list[dict]:
    from src import sektor_gelismeleri as sg
    return sg.hisse(kod, ad, gun=gun, en_fazla=15 if gun <= 31 else 40)


@st.cache_data(ttl=3600, show_spinner=False)
def emtia_haber_basliklari(anahtarlar: tuple[str, ...], gun: int) -> list[dict]:
    from src import sektor_gelismeleri as sg
    return sg.faktor_haberleri(list(anahtarlar), gun=gun)


def haber_listesi(kayitlar: list[dict], bos: str = "Haber bulunamadı.") -> None:
    if not kayitlar:
        st.caption(bos)
        return
    st.markdown("".join(_gelisme_satiri(k) for k in kayitlar), unsafe_allow_html=True)


def sektor_basliklari_bolumu(kod: str, adet: int = 5) -> None:
    """Hisse sayfasında sektörün son 7 gün haber başlıkları (ilk birkaçı). Yalnız bilgi, puana girmez (13.12.2026)."""
    try:
        sektor = (sektor_ozeti(kod) or {}).get("sektor")
        kayitlar = sektor_haberleri(sektor) if sektor else []
    except Exception as e:
        st.caption(f"Sektör haberleri alınamadı: {e}")
        return
    if not sektor:
        return
    alt_baslik("Sektör haberleri (son 7 gün)")
    haber_listesi(kayitlar[:adet], "Son 7 günde bu sektörle ilgili haber başlığı bulunamadı.")
    if len(kayitlar) > adet:
        st.caption("Tümü Diğer › Sektörler'de.")


def sekme_haberler() -> None:
    tur = st.segmented_control("Tür", HABER_TURLERI, default="KAP", key="haber_turu",
                               label_visibility="collapsed") or "KAP"
    if tur == "KAP":
        sekme_kap()
        return
    bolum(f"{tur} haberleri")
    st.caption("Yalnızca başlık ve bağlantı; haberi kaynağında okuyun. Google Haberler (birçok yayın) ile AA Ekonomi ve "
               "Bloomberg HT akışları; son 2 gün, 15 dakikada bir yenilenir.")
    try:
        haber_listesi(kategori_haberleri(tur))
    except Exception as e:
        st.caption(f"Haberler alınamadı: {e}")


KAP_ADIM = 60


def sekme_kap() -> None:
    bolum("KAP bildirimleri")
    k1, k2 = st.container(key="kap_suz").columns(2)
    gun = k1.selectbox("Dönem", [1, 3, 7], index=1, format_func=lambda g: f"Son {g} gün", key="kap_gun",
                       label_visibility="collapsed")
    try:
        with st.spinner("KAP bildirimleri alınıyor…"):
            liste = kap_listesi(gun)
    except Exception as e:
        st.error(str(e))
        return
    if liste is None:
        st.info("Tüm BIST KAP akışı bir sonraki güncellemeyle gelecek. Tek hissenin bildirimleri şimdiden "
                "Hisse sayfasındaki Haberler ve KAP bölümünde.")
        return
    df = pd.DataFrame(liste)
    if df.empty:
        st.caption("Bu dönemde bildirim yok.")
        return
    df["kategori"] = df.get("kategori", "Diğer").fillna("Diğer")
    sayilar = df["kategori"].value_counts()
    kategori = k2.selectbox("Kategori", list(sayilar.index), index=None, key="kap_kategori", placeholder="Bütün türler",
                            label_visibility="collapsed", format_func=lambda k: f"{k} ({sayilar[k]})")
    filtre = st.selectbox("Hisseye göre süz", hisse_listesi(), index=None, key="kap_hisse",
                          placeholder="Hisse ara (isteğe bağlı)…", label_visibility="collapsed")
    uyeler = endeks_filtresi("kap_endeks")
    kodlar = [set(b.get("kodlar") or [str(b.get("kod")).upper()]) for b in liste]
    if uyeler is not None:
        df = df.loc[[i for i in df.index if kodlar[i] & uyeler]]
    if filtre:
        df = df.loc[[i for i in df.index if _secimden_kod(filtre) in kodlar[i]]]
    ek = ""
    if kategori:
        df = df[df["kategori"] == kategori]
    elif not filtre and (devre := int((df["kategori"] == "Devre kesici").sum())):
        df = df[df["kategori"] != "Devre kesici"]
        ek = f" Ayrıca {_fmt(devre, 0)} devre kesici bildirimi var; görmek için türlerden seçin."
    sayac = f"kap_adet_{gun}_{kategori}_{filtre}_{st.session_state.get('kap_endeks')}"   # süzgeç değişince baştan başlar
    adet = st.session_state.get(sayac, KAP_ADIM)
    st.caption(f"{_fmt(len(df), 0)} bildirim" + (f", en yeni {adet} tanesi aşağıda." if len(df) > adet else ".") + ek)
    satirlar = []
    for _, b in df.head(adet).iterrows():
        zaman = " ".join(str(x) for x in (b.get("tarih"), b.get("saat")) if isinstance(x, str) and x)
        alt = ", ".join(x for x in (b.get("sirket"), zaman, b.get("ozet")) if isinstance(x, str) and x)
        satirlar.append(haber_html(b.get("baslik") or "KAP bildirimi", alt, b.get("url"), f"<b>{b.get('kod', '')}</b> "))
    st.markdown("".join(satirlar), unsafe_allow_html=True)
    if len(df) > adet and st.button(f"{min(KAP_ADIM, len(df) - adet)} bildirim daha göster", key="kap_daha", use_container_width=True):
        st.session_state[sayac] = adet + KAP_ADIM
        st.rerun()


def sekme_raporlar() -> None:
    bolum("Kayıtlı raporlar")
    rapor_yenile_bolumu()
    alarm = RAPORLAR / "ALARM.md"
    if alarm_guncel_mi(alarm):
        # 11.12.2026: raporun tamamı kırmızı kutuda gösteriliyordu; artık tek satır uyarı, tamamı katlanır bölümde
        st.warning(f"Sert hareket: {risk_alarmi_satiri() or 'günlük makro kontrolde alarm var'}.")
        with st.expander("Alarm raporunun tamamı"):
            st.markdown(alarm.read_text(encoding="utf-8"))
    izleme_bolumu()
    dosyalar = sorted(RAPORLAR.glob("*.md"), key=lambda p: (p.stem.split("_")[-1], p.stem), reverse=True)
    dosyalar = [d for d in dosyalar if d.name != "ALARM.md"]
    # Portföy uygulamadan kaldırıldı (10.12.2026): portföy raporları da gösterilmez
    dosyalar = [d for d in dosyalar if "portfoy" not in d.name.lower()]
    if not dosyalar:
        st.info("Henüz kayıtlı rapor yok.")
        return
    rapor_secici(dosyalar)


def _yuzde(v) -> str:
    return fark_metni(v)


def izleme_tablosu(veri: dict) -> pd.DataFrame:
    """İzlemedeki kurallar (%90-95, 12 ay ileri izleme): src/ileri_kayit raporlar/izleme.json'dan."""
    satir = []
    for k in veri.get("kurallar", []):
        satir.append({"Kural": k["kural"], "Başlangıç": pd.Timestamp(k["baslangic"]).strftime("%d.%m.%Y"),
                      "Getiri": k.get("not") or _yuzde(k.get("getiri")), "Canlı karşılığı": _yuzde(k.get("canli_skor")),
                      "BIST 100": _yuzde(k.get("bist")), "Kalan ay": k.get("kalan_ay")})
    return pd.DataFrame(satir)


def izleme_bolumu() -> None:
    dosya = RAPORLAR / "izleme.json"
    if not dosya.exists():
        return
    try:
        veri = json.loads(dosya.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    tablo = izleme_tablosu(veri)
    if tablo.empty:
        return
    with st.expander("İzlemedeki kurallar", expanded=True):
        st.caption("Testte rastgele seçimlerin %90-95'ini geçen kurallar canlıya alınmadan 12 ay izlenir. "
                   "Getiriler izleme başladığından beri. Canlı karşılığı aynı dönemde: hisse kurallarında takip listesi, "
                   "dağılım kuralında canlı dağılım (hisse ayağı BIST 100 fiyatı). "
                   "Test sepeti 23.12.2026 testini geçti ama sonucu kırılgan: yalnız kâğıtta izlenir, karşılığı uygulamanın sepetidir. "
                   f"Son hesap: {pd.Timestamp(veri.get('tarih')).strftime('%d.%m.%Y')}. Yatırım tavsiyesi değildir.")
        st.dataframe(tablo, hide_index=True, use_container_width=True)
        if veri.get("esit_agirlik"):
            from src import esit_agirlik
            st.markdown("**Puan işe yarıyor mu?** " + esit_agirlik.satir(veri["esit_agirlik"]))
            st.caption("Sepetle aynı kalıp (6 BIST 30 + 4 diğer, sektörde en çok 2, eşit ağırlık), ama hisseler puanla "
                       "değil kurayla seçilir; 500 kuranın ortalaması. Sepet kuraların yarısı civarındaysa puan bir şey "
                       "katmıyor demektir. Yalnız kıyas: 2027 karar kurallarını değiştirmez.")
    aday_hisseleri_bolumu(veri.get("hisseler") or [])


def _tarih(g: str | None) -> str:
    return "–" if not g else pd.Timestamp(g).strftime("%d.%m.%Y")


def dayananlar_metni(v: dict) -> tuple[str, str]:
    """(dönem satırı, toparlanma tetiği satırı) raporlar/dusus_dayanim.json'dan; hesap src/dusus_dayanim'da."""
    d = v.get("donem")
    if not d:
        return "2008'den beri BIST 100'de %15'lik düşüş dönemi bulunamadı.", ""
    if d["suren"]:
        donem = (f"Süren düşüş: BIST 100 {_tarih(d['zirve'])} zirvesinden {_tarih(d['dip'])} dibine "
                 f"%{_sayi_tr(abs(d['derinlik']) * 100, 1)} düştü.")
        tetik = (f"Toparlanma tetiği henüz yok: BIST 100'ün dipten %10 yükselip {_fmt(d['toparlanma_esigi'], 0)} "
                 f"üstüne çıkması gerekiyor (şu an {_fmt(v['endeks_son'], 0)}, %{_sayi_tr(d['esige_kalan'] * 100, 1)} uzakta). "
                 "Tetik gelince o haftanın en iyi 10'u kuralın seçimi olur.")
    else:
        donem = (f"Son tamamlanan düşüş: BIST 100 {_tarih(d['zirve'])} zirvesinden {_tarih(d['dip'])} dibine "
                 f"%{_sayi_tr(abs(d['derinlik']) * 100, 1)} düştü, {_tarih(d['sinyal'])} haftasında dipten %10 toparlandı (tetik).")
        z = v.get("zirve") or {}
        yeni = (f" Yeni düşüş dönemi için BIST 100'ün {_fmt(z['dusus_esigi'], 0)} altına inmesi gerekir "
                f"(zirveden şu an {fark_metni(z['zirveden'])})." if z else "")
        tetik = ((f"Kural bu 10 hisseyi {_tarih(d['tutma_bitis'])} tarihine kadar tutar." if d.get("tutuluyor")
                  else "Kuralın 52 haftalık tutma süresi bitti; şu an elinde hisse yok.") + yeni)
    return donem, tetik


def dayananlar_tablosu(v: dict) -> pd.DataFrame:
    satir = []
    for h in v.get("hisseler", []):
        r = {"": "★" if h["secili"] else "", "Sıra": h["sira"], "Hisse": h["kod"],
             "Zirveden dibe": _yuzde(h["degisim"]), "BIST 100'e göre": _yuzde(h["goreceli"])}
        if "sinyalden_beri" in h:
            r["Tetikten beri"] = _yuzde(h["sinyalden_beri"])
        satir.append(r)
    return pd.DataFrame(satir)


def sekme_dayananlar() -> None:
    """Listeler > Düşüşte dayananlar (Y kuralı, izlemede). Yalnız gösterim: puan, takip listesi ve sepet değişmez."""
    try:
        v = json.loads((RAPORLAR / "dusus_dayanim.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        v = None
    bolum("Düşüşte dayananlar", "izlemede, alım sinyali değil")
    if v is None:
        st.caption("Henüz hesaplanmadı (haftalık iş cumartesi çalışır).")
        return
    donem, tetik = dayananlar_metni(v)
    t = dayananlar_tablosu(v)
    if t.empty:
        st.markdown(donem)
    else:
        secili = [h for h in v.get("hisseler", []) if h["secili"]]
        if secili:
            tetikli = any("sinyalden_beri" in h for h in secili)
            tablo([[f"<b>{h['kod']}</b>", fark_html(h["degisim"]), fark_html(h["goreceli"])]
                   + ([fark_html(h.get("sinyalden_beri"))] if tetikli else []) for h in secili],
                  ["Kuralın seçtiği", "Zirveden dibe", "Endekse göre"] + (["Tetikten beri"] if tetikli else []))
        st.caption(donem)
    with st.expander("Kural, test sonucu ve bütün hisseler"):
        if tetik:
            st.markdown(tetik)
        st.markdown("- **Kural:** BIST 100 zirveden %15 düşünce, düşüş boyunca en az düşen hisseler; dipten %10 "
                    "toparlanma gelince en iyi 10'u 1 yıl tutulur.\n"
                    "- **Geçmiş:** 2019-2025'te çok iyi çalıştı, 2008-2018'de çalışmadı.\n"
                    "- **5 borsada test edildi:** BIST dışında Brezilya, Polonya, Güney Afrika ve Arjantin'de rastgele "
                    "seçimi geçemedi; bu yüzden canlıda değil, izleniyor.")
        if not t.empty:
            st.dataframe(t, hide_index=True, use_container_width=True)
            st.caption(f"En likit 100 hissenin {len(v.get('hisseler', []))}'i (aşırı oynaklar ve o dönemde fiyatı "
                       f"olmayanlar hariç); BIST 100 aynı dönemde {_yuzde(v.get('endeks_degisim'))}. ★ kuralın seçtiği 10 "
                       f"hisse. Son hesap: {_tarih(v.get('tarih'))}, veri {_tarih(v.get('son_hafta'))} haftası.")


def _oran(v, basamak=2) -> str:
    return "–" if v is None else f"%{v:.{basamak}f}".replace(".", ",")


FON_SUTUN = {"akran": ["Fon, puan", "Ücret", "1 yıl net", "Oynama", "Büyüklük"], "endeks": ["Fon, puan", "Ücret", "Endeksine göre", "Büyüklük"],
             "aktif": ["Fon, puan", "Ücret", "Kötü ayda", "Büyüklük"], "karisim": ["Fon, puan", "Ücret", "Zayıf ayda", "Faizli", "Büyüklük"]}
FON_NOTU = {
    "akran": "1 yıl net: %{stopaj} stopaj sonrası. Oynama: benzer fonların ortasından yıllık sapma, düşük olan daha sakin.",
    "endeks": "Endeksine göre: son 3 yılda, temettü dahil endeksinden yıllık fark. Sıfıra yakın olan iyi.",
    "aktif": "Kötü ayda: {kiyas} düştüğünde fonun ona göre ayda ortalama farkı, son 5 yıl. Artı olan daha iyi dayandı.",
    "karisim": "Zayıf ayda: fonun son 3 yılda benzediği karışım en zayıf 12 ayındayken fonun ona göre ayda ortalama farkı. Faizli: tahvil, mevduat, repo "
               "gibi araçların bugün görünen payı, puana girmez. Fonun içindeki başka fonların ne tuttuğu görünmez."}
FON_ACIK = 5        # kova başına açık satır; kalanı katlı


def _fon_adi(ad: str | None) -> str:
    """'... FONU (HİSSE SENEDİ YOĞUN FON)' -> parantezsiz ad."""
    return " ".join(re.sub(r"\([^)]*\)", " ", ad or "").replace("HİSSE SENEDİ YOĞUN BORSA", "BORSA").split())


def fon_satiri(f: dict, tur: str, elde: str | None) -> list[str]:
    """Fonlar tablosunun bir satırı (hesap src/fonlar.py). elde: Mustafa'nın elindeki fonun kodu."""
    ad = f"<b>{f['kod']}</b>" + (" ★" if f.get("oneri") else "") + (
        f" <span class='sonuk'>{f['puan']:.0f}</span>" if f.get("uygun") and f.get("puan") is not None else "") + (" <span class='simdi'>sizde</span>" if f["kod"] == elde else "")
    orta = {"akran": [fark_html(f.get("net_1y")), "–" if f.get("dalgalanma") is None else _oran(f["dalgalanma"] * 100, 1)],
            "endeks": [fark_metni(f.get("takip_fark"))], "aktif": [fark_html(f.get("kotu_donem"))],
            "karisim": [fark_html(f.get("kotu_donem")), "–" if f.get("faizli_pay") is None else _oran(f["faizli_pay"] * 100, 0)]}[tur]
    ucret = "–" if f.get("ucret") is None else ("≈" if f.get("ucret_yaklasik") else "") + _oran(f["ucret"])
    return [ad, ucret, *orta, _kisa_tl(f.get("buyukluk"))]


def fon_satirlari(kova: dict, elde: str | None = None) -> tuple[list, list]:
    """(açık satırlar, kalan uygun satırlar). Elindeki fon sırası geride de olsa, elense de açıkta durur."""
    uygun = [f for f in kova.get("fonlar", []) if f.get("uygun")]
    # öne çıkan her zaman en üstte (lider koruması nedeniyle puanı ikinci olabilir)
    uygun.sort(key=lambda f: not f.get("oneri"))
    acik = uygun[:FON_ACIK]
    benim = next((f for f in kova.get("fonlar", []) if elde and f["kod"] == elde), None)
    if benim is not None and benim not in acik:
        acik = acik + [benim]
    kalan = [f for f in uygun if f not in acik]
    return ([fon_satiri(f, kova["tur"], elde) for f in acik], [fon_satiri(f, kova["tur"], elde) for f in kalan])


def fon_elenenler(kova: dict) -> str:
    """Elenen fonlar nedenine göre tek metin: 'ücreti yüksek: AAA, BBB'."""
    grup: dict[str, list[str]] = {}
    for f in kova.get("fonlar", []):
        if not f.get("uygun"):
            grup.setdefault(f.get("neden") or "bilinmiyor", []).append(f["kod"])
    return "\n".join(f"- **{n[:1].upper() + n[1:] if n[0] != 'i' else 'İ' + n[1:]}:** {', '.join(k)}" for n, k in
                     sorted(grup.items(), key=lambda x: -len(x[1])))


def elindeki_bolumu(v: dict, notu: str | None = None) -> None:
    """'Elimdeki fon iyi mi, daha iyisi var mı?' Cevap sayılardan kurulur (hesap src/fonlar.elindeki_kiyas)."""
    e = v.get("elindeki")
    if not e:
        return
    tur = {f["kod"]: k["ad"].replace(" fonu", "").replace("Katılım para", "Para") for k in v["kovalar"].values() for f in k["fonlar"]}
    fon = {f["kod"]: f for k in v["kovalar"].values() for f in k["fonlar"]}
    ben, iyi = fon[e["kod"]], [fon[k] for k in e["daha_iyi"]]
    bolum(f"Elinizdeki fon: {ben['kod']}")
    if not e["uygun"]:
        st.markdown(f"<b>{ben['kod']}</b> güvenlik elemesine takılıyor: {e['neden']}.", unsafe_allow_html=True)
    elif not iyi:
        st.markdown(f"<b>{ben['kod']}</b> güvenlik elemesinden geçti ve değiştirmeye değer bir fon bulunamadı.", unsafe_allow_html=True)
    else:
        fark = (iyi[0]["net_1y"] - ben["net_1y"]) * 100_000
        st.markdown(f"<b>{ben['kod']}</b> güvenlik elemesinden geçti, ama daha ucuzu var. <b>{iyi[0]['kod']}</b> son bir yılda "
                    f"100.000 TL'de vergi sonrası <b>{_sayi_tr(round(fark, -1), 0)} TL</b> daha fazla kazandırdı, daha az şirket "
                    "riskiyle.", unsafe_allow_html=True)
    # her türden en çok iki seçenek: yalnız en ucuz tür değil, aynı türden benzer de görünsün
    sec: list[dict] = []
    for f in iyi:
        if sum(tur[x["kod"]] == tur[f["kod"]] for x in sec) < 2:
            sec.append(f)
    tablo([[f"<b>{f['kod']}</b><br><span class='sonuk'>{tur[f['kod']]}</span>", _oran(f["ucret"]), fark_html(f.get("net_1y")),
            "–" if f.get("ozel_ks_pay") is None else _oran(f["ozel_ks_pay"] * 100, 0), _kisa_tl(f.get("buyukluk"))]
           for f in [ben] + sec[:4]], ["Fon", "Ücret", "1 yıl net", "Şirket payı", "Büyüklük"])
    st.caption("Şirket payı: paranın özel şirketlerin kira sertifikasındaki kısmı; düşük olan daha güvenli. Geçen yılın farkı "
               "garanti değil, ama düşük ücret her yıl kalır. Faiz inerken vadesi uzun kira sertifikası fonları öne geçebilir.")
    if notu:
        st.markdown(notu)


def karisim_metni(f: dict, ayar: dict) -> str:
    """'%55 BIST 100, %35 para piyasası, %10 altın': fonun son 3 yılda benzediği karışım (%3 altı yazılmaz)."""
    ad = {k: x["ad"] for k, x in ayar["karisim_parcalari"].items()}
    return ", ".join(f"%{round(100 * p)} {ad.get(k, k)}" for k, p in sorted((f.get("karisim") or {}).items(), key=lambda x: -x[1]) if p >= 0.03)


def _varlik_metni(v: list | None) -> str:
    return ", ".join(f"%{y} {a}" for a, y in (v or []))


def _olcut_degeri(o: dict) -> str:
    v = o["deger"]
    if v is None:
        return "–"
    return {"ucret": lambda: _oran(v), "buyukluk": lambda: _kisa_tl(v), "kotu_donem": lambda: fark_html(v), "tutarlilik": lambda: _oran(v * 100, 0),
            "yakinlik": lambda: _oran(v * 100, 1) + " sapma", "dalgalanma": lambda: _oran(v * 100, 1)}[o["olcut"]]()


def zayif_yan_metni(o: dict, tur: str) -> str:
    """En çok puan kaybettiren ölçüt tek cümlede."""
    d = o["deger"]
    kiyas = "benzediği karışımın" if tur == "karisim" else "kıyasının"
    return {"ucret": f"ücreti yılda {_oran(d)}, her yıl kesilir", "buyukluk": f"küçük bir fon, {_kisa_tl(d)} TL",
            "kotu_donem": f"{kiyas} {'zayıf' if tur == 'karisim' else 'düştüğü'} aylarında " + (
                f"ona göre ayda {fark_metni(d)}" if (d or 0) < 0 else f"onu çok az geçti, ayda {fark_metni(d)}"),
            "tutarlilik": f"12 aylık dönemlerin {_oran((d or 0) * 100, 0)}'inde {'karışımını' if tur == 'karisim' else 'kıyasını'} geçti",
            "yakinlik": f"endeksinden yılda {_oran((d or 0) * 100, 1)} sapıyor", "dalgalanma": "benzer fonlardan daha çok oynuyor"}[o["olcut"]]


def _fon_secildi(anahtar: str) -> None:
    kod = st.session_state.get(anahtar)
    if kod:
        st.session_state["fon_ara"] = kod


def fon_listesi(v: dict, bas: str, ayar: dict) -> bool:
    """Yazılan harflerle başlayan fonlar, dokununca açılır. Hiç yoksa False."""
    from src import fonlar as fn
    liste = fn.fon_listele(v, bas, ayar)
    for grup, ad in (("gecen", "Elemeyi geçenler"), ("elenen", "Elenenler"), ("puansiz", "Bu sayfada puanlanmayanlar")):
        kodlar = liste[grup]
        if kodlar:
            # uzun liste sayfayı aşağı itmesin: kendi kutusunda kayar
            with st.container(height=230 if len(kodlar) > 30 else "content", border=False):
                anahtar = f"fon_liste_{grup}"
                st.pills(f"{ad} ({len(kodlar)})", list(kodlar), key=anahtar, on_change=_fon_secildi, args=(anahtar,),
                         format_func=lambda k, t=kodlar, g=grup: f"{k} · {t[k]}" if g == "gecen" else k)
    return any(liste.values())


@st.fragment
def fon_arama_bolumu(v: dict, ayar: dict) -> None:
    """Kodla arama: yazdıkça o harflerle başlayanlar; tam kodda puan ve zayıf yan, elenme nedeni ya da neden puanlanmadığı.
    Yalnız haftalık dosyadan, ağ istemez."""
    import html as _h
    from src import fonlar as fn
    kod = st.text_input("Fon ara", placeholder="Fon kodunu yazın, ör. KTV", key="fon_ara", type="search", live=True)
    if not kod.strip():
        return
    a = fn.fon_ara(v, kod[:20], ayar)
    if a["durum"] == "yok":
        if fon_listesi(v, kod[:20], ayar):
            return
        st.markdown(f"<span class='uyarirenk'>{_h.escape(a['kod'])}</span> listede yok. TEFAS'taki kodu yazın (çoğu üç harfli); yeni kurulan "
                    "fon cumartesi hesabından sonra görünür.", unsafe_allow_html=True)
        return
    if a["durum"] == "kapsam_disi":
        bolum(a["kod"], "puanlanmıyor")
        ad, icinde = _h.escape(_fon_adi(a.get("ad"))), _varlik_metni(a.get("v"))
        st.markdown((f"{ad}<br>" if ad else "") + a["metin"], unsafe_allow_html=True)
        if a.get("u") is not None or icinde:
            st.caption(" ".join(x for x in (f"Ücreti yılda {_oran(a['u'])}." if a.get("u") is not None else "",
                                            f"Parasının dağılımı: {icinde}." if icinde else "") if x))
        return
    f, tur = a["fon"], a["kova"]["tur"]
    ka = ayar["kovalar"][a["anahtar"]]
    bolum(a["kod"], ka["ad"])
    st.markdown(_h.escape(_fon_adi(f.get("ad"))))
    if a["durum"] == "elendi":
        rakam = fn.eleme_rakami(f, ka)
        st.markdown(f"<span class='uyarirenk'>Elendi:</span> {_h.escape(f['neden'])}{f' ({rakam})' if rakam else ''}.", unsafe_allow_html=True)
        satir = [[ad, d] for ad, d in (("Ücret", _oran(f["ucret"]) if f.get("ucret") is not None else None),
                 ("Büyüklük", _kisa_tl(f["buyukluk"]) if f.get("buyukluk") else None), ("1 yıl net", fark_html(f["net_1y"]) if f.get("net_1y") is not None else None)) if d]
        tablo(satir)
    else:
        zayif = fn.zayif_yan(f, ka)
        st.markdown(f"Puanı <b>{_sayi_tr(f['puan'], 0)}</b> / 100, elemeyi geçen {a['uygun']} fon içinde {a['sira']}. sırada."
                    + (f"<br>Zayıf yanı: {zayif_yan_metni(zayif, tur)}." if zayif else ""), unsafe_allow_html=True)
        tablo([[o["ad"], _olcut_degeri(o), f"{_sayi_tr(o['alinan'], 0)} / {_sayi_tr(o['en_cok'], 0)}"] for o in fn.puan_parcalari(f, ka)],
              ["Ölçüt", "Fonda", "Puan"])
    notlar = []
    if f.get("karisim") and not str(f.get("neden") or "").startswith("hareketi"):
        notlar.append(f"Son 3 yılda şu karışım gibi hareket etti: {karisim_metni(f, ayar)}."
                      + (f" Ona göre yılda {fark_metni(f['takip_fark'])}." if f.get("takip_fark") is not None else ""))
    if f.get("varlik"):
        notlar.append(f"Parasının bugünkü dağılımı: {_varlik_metni(f['varlik'])}.")
    if a["durum"] == "puanli":
        notlar.append("Puan kendi türü içindir, başka türün puanıyla karşılaştırılmaz; kazandıracağı anlamına gelmez.")
    st.caption(" ".join(notlar))


def _ay_metni(ay: str | None) -> str:
    adlar = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
             "Aralık"]
    try:
        y, a = str(ay).split("-")
        return f"{adlar[int(a) - 1]} {y}"
    except (ValueError, IndexError):
        return "–"


def fon_icerik_bolumu(kova: dict, endeks: dict) -> None:
    """Hisse fonlarının KAP aylık portföy raporundaki hisseleri (src/fon_icerik.py). Yalnız bilgi."""
    fonlar = [f for f in kova.get("fonlar", []) if f.get("icerik")]
    if not fonlar:
        return
    with st.expander("Fonların içindeki hisseler (KAP'ta açıklanan)"):
        st.caption("Fonlar her ay sonundaki hisselerini ertesi ayın ilk günlerinde KAP'ta açıklar. Liste o ayın son "
                   "gününe aittir; fon o günden sonra değiştirmiş olabilir. Oran, hissenin fonun toplam değerindeki "
                   "payıdır. Yalnız bilgi, puana ve sepete girmez.")
        for f in fonlar:
            ic = f["icerik"]
            if ic.get("hisseler"):
                toplam = sum(h["oran"] for h in ic["hisseler"]) * 100
                st.markdown(f"**{f['kod']}**: {_ay_metni(ic.get('ay'))} sonu, {len(ic['hisseler'])} hisse, "
                            f"fon değerinin {_oran(toplam, 0)}'i (KAP'ta {ic.get('yayin') or '–'} yayımlandı). "
                            "Kalanı nakit, diğer varlıklar ya da rapordan okunamayan satırlar.")
                st.dataframe(pd.DataFrame([{"Hisse": h["kod"], "Fondaki payı": _oran(h["oran"] * 100, 1)}
                                           for h in ic["hisseler"]]),
                             hide_index=True, use_container_width=True, height=220)
            else:
                st.markdown(f"**{f['kod']}**: KAP raporu okunamadı ({ic.get('hata') or 'bilinmiyor'}).")
        if endeks.get("XU030"):
            st.caption("Bir BIST 30 endeks fonu bu 30 hisseyi endeksteki ağırlıklarıyla tutar (eşit ağırlıklı fon "
                       "hepsini eşit tutar): " + ", ".join(endeks["XU030"]) + f". Endeks listesi: "
                       f"{_tarih(endeks.get('tarih'))}.")


def sekme_fonlar() -> None:
    """Fon türlerine göre seçilmiş fonlar. Yalnız bilgi: dağılım kuralı, puan, takip listesi, sepet değişmez."""
    import html as _h
    from src import fonlar as fn
    ayar = fn.ayar_oku()
    v, elde = fn.goster_oku(RAPORLAR / "fonlar.json"), ayar.get("elindeki")
    if not v.get("kovalar"):
        bolum("Fonlar")
        st.caption("Henüz hesaplanmadı (haftalık iş cumartesi çalışır).")
        return
    st.caption(f"★ öne çıkan fon. Ücret yıllıktır ve fonun fiyatından her gün kesilir. Son hesap {_tarih(v.get('tarih'))}.")
    fon_arama_bolumu(v, ayar)
    elindeki_bolumu(v, ayar.get("elindeki_notu"))
    for anahtar, ka in ayar["kovalar"].items():
        kova = v["kovalar"].get(anahtar)
        if not kova:
            continue
        bolum(ka["ad"])
        oneri = next((f for f in kova["fonlar"] if f.get("oneri")), None)
        if oneri:
            reel = "" if oneri.get("reel_net") is None else (
                f" {'Son 3 yılda' if (oneri.get('gun') or 0) >= 725 else 'Kurulduğundan beri'} vergi ve enflasyondan sonra "
                f"yılda {fark_html(oneri['reel_net'])}.")
            if oneri.get("karisim") and oneri.get("takip_fark") is not None:
                reel += f" Şu karışım gibi hareket etti: {karisim_metni(oneri, ayar)}; ona göre yılda {fark_html(oneri['takip_fark'])}."
            st.markdown(f"Öne çıkan <b>{oneri['kod']}</b>, {_h.escape(_fon_adi(oneri.get('ad')))}.{reel}", unsafe_allow_html=True)
        else:
            st.markdown("<span class='uyarirenk'>Bu türde bütün ölçütleri geçen fon yok.</span>", unsafe_allow_html=True)
        acik, kalan = fon_satirlari(kova, elde)
        tablo(acik, FON_SUTUN[kova["tur"]])
        st.caption(FON_NOTU[kova["tur"]].format(kiyas=kova["kiyas"], stopaj=_sayi_tr(kova["stopaj"] * 100, 1 if kova["stopaj"] * 100 % 1 else 0))
                   + (f" Bu tür {_tarih(kova['tarih'])} verisiyle." if kova.get("tarih") != v.get("tarih") else ""))
        # açıklama koddan: düzeltilen metin haftalık hesabı beklemesin
        st.markdown(f"{ka['aciklama']} <span class='sonuk'>{_h.escape(ka['pay_notu'])}</span>", unsafe_allow_html=True)
        with st.expander("Diğer fonlar ve elenenler"):
            if kalan:
                tablo(kalan, FON_SUTUN[kova["tur"]])
            st.markdown(fon_elenenler(kova) or "Elenen fon yok.")
        fon_icerik_bolumu(kova, v.get("endeks_hisseleri") or {})
    bolum("Nasıl seçiliyor")
    st.markdown("Getiriyi fon seçimi değil, paranın hisse, altın ve fon arasında nasıl bölündüğü belirler. Burada her tür "
                "için ucuz, büyük, eski ve şeffaf fon aranır. **Geçmiş getiri puana girmez, çünkü geleceği göstermez.**")
    with st.expander("Puan, eleme ve doğrulanamayanlar"):
        st.markdown(
            "- **Puan:** kira sertifikası, para piyasası ve endeks fonlarında %50 ücret, %30 sakinlik ya da endeksine "
            "yakınlık, %20 büyüklük. Hisse seçen ve yabancı fonlarda %40 ücret, %30 kötü aylarda dayanma, %20 "
            "tutarlılık, %10 büyüklük. Karışık fonlarda ağırlıklar aynı, kıyas her fonun kendi karışımı. Ölçütler sonuçlara bakmadan yazıldı (`config/fonlar.yaml`).\n"
            "- **Güvenlik:** serbest, özel ve kaldıraçlı fonlar yok. Eylül 2026 fon krizinde SPK'nın kapattığı yedi "
            "şirketin (Tera, Pusula, Hedef, Atlas, A1 Capital, Pardus, Bulls) fonları alınmaz. Hisse seçen fonlarda "
            "KAP raporundaki hisselerin en az %60'ı BIST 100'den olmalı, tek hisse %15'i geçmemeli.\n"
            "- **Karışık fonlar:** hisse, faiz, altın ve dövizi değişen oranda tutan fon tek endeksle kıyaslanamaz. Her fon, son 3 yıldaki "
            "hareketine en çok benzeyen sabit karışımla karşılaştırılır: aynı karışımı ucuza ve dokunmadan tutsaydınız ne olurdu. Karışım fonu "
            "açıklayamıyorsa puan verilmez.\n"
            "- **Kararlılık:** öne çıkan fon ancak başka bir fon onu iki hafta üst üste 5 puandan fazla geçerse değişir. "
            "Veri eksik gelirse önceki sağlam sonuç durur.\n"
            "- **≈ işareti:** borsa yatırım fonunun ücreti TEFAS'ta yok; KAP'taki son aylık kesintiden hesaplandı. Bu "
            "fonlar hisse gibi borsadan alınır, komisyon ayrıca ödenir. Fiyatı bazı günler gerçek değerinden %3-5 "
            "sapıp geri döner: piyasa emri yerine limit emir verin, sert hareketli günde almayın.\n"
            "- **Stopaj:** TEFAS'taki hisse yoğun fonlarda %0, diğerlerinde kazançtan %17,5 (genel oran; fon türü tek "
            "tek doğrulanamadı).")
    st.caption("Kaynak: TEFAS, BIST, KAP.")


def kural_sayilari(kurallar: list[dict]) -> dict[str, int]:
    """Hisse -> kaç aday kuralda çıktığı."""
    say: dict[str, int] = {}
    for k in kurallar:
        for h in k.get("hisseler", []):
            say[h["kod"]] = say.get(h["kod"], 0) + 1
    return say


def aday_hisseleri_bolumu(kurallar: list[dict]) -> None:
    """Aday kuralların son ileri kayıttaki hisseleri (hesap ileri kayıtta; burada yalnız gösterim)."""
    if not any(k.get("hisseler") for k in kurallar):
        return
    say = kural_sayilari(kurallar)
    with st.expander("Aday kuralların hisseleri", expanded=False):
        st.info("İzlemede ya da yalnız kâğıtta: canlı sepete girmez, alım önerisi değildir. Hisseleri ayrıca incelemek için.")
        for k in kurallar:
            st.markdown(f"**{k['kural']}** · {k['durum']} · liste "
                        f"{pd.Timestamp(k['tarih']).strftime('%d.%m.%Y')}")
            if not k.get("hisseler"):
                st.caption("Bu tarihte kurala uyan hisse yok.")
            for h in k.get("hisseler", []):
                sol, sag = st.columns([3, 2])
                ek = f" · {say[h['kod']]} kuralda" if say.get(h["kod"], 0) > 1 else ""
                skor = "skor –" if h.get("skor") is None else f"skor {_fmt(h['skor'], 1)}"
                sol.markdown(f"{h['kod']} · {skor}{ek}")
                with sag:
                    rapor_dugmesi(h["kod"], f"aday_{k['kural'][:3]}_{h['kod']}")


# önek -> (kategori, okunur ad); sıra ekrandaki sırayı belirler
RAPOR_TURLERI = {
    "tarama": ("Günlük", "Haftalık tarama"),
    "makro_son": ("Günlük", "Makro ve risk durumu"),
    "emtia_son": ("Günlük", "Altın, gümüş ve dolar"),
    "birlesik_son": ("Günlük", "Birleşik strateji (dağılım)"),
    "canli_takip": ("Canlı takip", "Canlı takip"),
    "geri_test": ("Testler", "Geçmiş veri testi"),
    "temel_test": ("Testler", "Temel analiz testi"),
    "kriz_testi": ("Testler", "Kriz testi"),
    "zaman_yolculugu": ("Testler", "Zaman yolculuğu testi"),
    "dagilim_testi": ("Testler", "Dağılım ve giriş testi"),
    "filtre_testi": ("Testler", "Filtre testi"),
    "sinyal_testi": ("Testler", "Geniş örneklem testi"),
    "dogrulama": ("Testler", "Veri doğrulama"),
    "capraz_kontrol": ("Testler", "Çapraz veri kontrolü"),
}
RAPOR_KATEGORILERI = ["Günlük", "Testler", "Canlı takip", "Diğer"]


def rapor_turu(dosya: Path) -> tuple[str, str, str, str | None]:
    """(önek, kategori, okunur ad, tarih 'GG.AA.YYYY' ya da None)."""
    stem = dosya.stem
    m = re.match(r"^(.*?)_(\d{4})-(\d{2})-(\d{2})$", stem)
    onek, tarih = (m.group(1), f"{m.group(4)}.{m.group(3)}.{m.group(2)}") if m else (stem, None)
    kategori, ad = RAPOR_TURLERI.get(onek, ("Diğer", onek.replace("_", " ").capitalize()))
    return onek, kategori, ad, tarih


@st.cache_data(ttl=600, show_spinner=False)
def rapor_saatleri() -> dict[str, float]:
    """Rapor dosyası adı -> en son yazıldığı an (Unix saniye), git geçmişinden; git yoksa boş.

    Raporlar gizli repodan indiriliyorsa (açık repo) saatler raporlar/_saatler.json dosyasından gelir;
    o dosyayı iş akışlarının kaydetme adımı (.github/actions/kisisel-kaydet) günceller.
    """
    saatler: dict[str, float] = {}
    try:
        cikti = subprocess.run(["git", "log", "--format=@@%ct", "--name-only", "--", "raporlar"], cwd=KOK,
                               capture_output=True, text=True, timeout=15).stdout
    except Exception:
        cikti = ""
    an = None
    for satir in cikti.splitlines():
        if satir.startswith("@@"):
            an = float(satir[2:])
        elif satir.strip() and an is not None:
            saatler.setdefault(Path(satir.strip()).name, an)
    try:
        kayit = json.loads((RAPORLAR / "_saatler.json").read_text(encoding="utf-8"))
        for ad, an in kayit.items():
            if isinstance(an, (int, float)) and an > saatler.get(ad, 0):
                saatler[ad] = float(an)
    except (OSError, ValueError, AttributeError):
        pass
    return saatler


@st.cache_data(ttl=3600, show_spinner=False)
def _rapor_saati_githubdan(ad: str) -> float | None:
    token = _sir("GITHUB_TOKEN")
    if not token:
        return None
    try:
        from src import portfoy_kayit as pk

        repo, _ = pk.kisisel_repo(sr.ayarlari_oku()["github"])  # raporlar gizli repodaysa oradan
        _, veri = _gh_istek(token, f"repos/{repo}/commits?path=raporlar/{ad}&per_page=1")
        tarih = veri[0]["commit"]["committer"]["date"]
        return datetime.fromisoformat(tarih.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def rapor_zamani(dosya: Path, yedek: bool = False) -> str | None:
    """Raporun çalıştığı an, İstanbul saatiyle 'GG.AA.YYYY SS:DD'."""
    an = rapor_saatleri().get(dosya.name)
    if an is None and yedek:
        an = _rapor_saati_githubdan(dosya.name)
    if an is None:
        return None
    return datetime.fromtimestamp(an, ZoneInfo("Europe/Istanbul")).strftime("%d.%m.%Y %H:%M")


def rapor_etiketi(tarih: str | None, zaman: str | None) -> str:
    """Dosya tarihi ve çalışma saati: aynı günse '08.12.2026 18:45', değilse '08.12.2026 · çalıştı 09.12.2026 00:10'."""
    if not zaman:
        return tarih or "tarihsiz"
    if not tarih or zaman.startswith(tarih):
        return zaman
    return f"{tarih} · çalıştı {zaman}"


def rapor_secici(dosyalar: list[Path]) -> None:
    """Telefona uygun seçici: kategori düğmeleri, rapor türü düğmeleri, en son rapor açık; eski tarihler küçük seçimde."""
    gruplar: dict[str, dict[str, list[tuple[str | None, Path]]]] = {}
    adlar: dict[str, str] = {}
    for d in dosyalar:
        onek, kategori, ad, tarih = rapor_turu(d)
        gruplar.setdefault(kategori, {}).setdefault(onek, []).append((tarih, d))
        adlar[onek] = ad
    kategoriler = [k for k in RAPOR_KATEGORILERI if k in gruplar]
    kategori = st.segmented_control("Kategori", kategoriler, default=kategoriler[0], key="rapor_kategori",
                                    label_visibility="collapsed") or kategoriler[0]
    sira = list(RAPOR_TURLERI)
    turler = sorted(gruplar[kategori], key=lambda o: sira.index(o) if o in sira else len(sira))
    anahtar = f"rapor_turu_{kategori}"
    if st.session_state.get(anahtar) not in turler:
        st.session_state[anahtar] = turler[0]
    tur = st.pills("Rapor", turler, format_func=lambda o: adlar[o], key=anahtar,
                   label_visibility="collapsed") or turler[0]

    def tarih_anahtari(x):
        t = x[0]
        return (t[6:] + t[3:5] + t[:2]) if t else ""

    surumler = sorted(gruplar[kategori][tur], key=tarih_anahtari, reverse=True)
    secili = surumler[0]
    if len(surumler) > 1:
        etiketler = [("En son · " if i == 0 else "") + rapor_etiketi(t, rapor_zamani(d))
                     for i, (t, d) in enumerate(surumler)]
        i = st.selectbox("Tarih", range(len(surumler)), format_func=lambda i: etiketler[i], key=f"rapor_tarih_{tur}")
        secili = surumler[i or 0]
    baslik_zamani = rapor_etiketi(secili[0], rapor_zamani(secili[1], yedek=True))
    st.markdown(f"#### {adlar[tur]}" + (f" · {baslik_zamani}" if baslik_zamani != "tarihsiz" else ""))
    rapor_goster(secili[1].read_text(encoding="utf-8"))


_KV = re.compile(r"^\*\*([^*]{1,40}?):\*\*\s*(.+?)\s*$")
_UYARI = re.compile(r"yatırım tavsiyesi değildir", re.I)


def rapor_ayristir(metin: str) -> dict:
    """Rapor markdown'ını parçalar: özet (ilk '## ' başlığından önceki metin), anahtar değerler
    ('**Ad:** değer' satırları), bölümler [(başlık, gövde)] ve yasal not. Metin değişmez, yalnız yeri değişir."""
    satirlar = metin.strip().splitlines()
    if satirlar and satirlar[0].startswith("# "):
        satirlar = satirlar[1:]  # başlık seçicinin üstünde zaten yazıyor
    ozet, bolumler, anahtarlar, notlar = [], [], [], []
    kod = False
    for satir in satirlar:
        if satir.lstrip().startswith("```"):
            kod = not kod
        if not kod and satir.startswith("## "):
            bolumler.append([satir[3:].replace("**", "").strip(), []])
            continue
        if not kod and _UYARI.search(satir) and len(satir) < 160:
            notlar.append(satir.strip())
            continue
        if bolumler:
            # alt başlıklar kutunun içinde büyük durmasın: kalın satıra çevrilir
            m = re.match(r"^#{3,6} (.+)$", satir) if not kod else None
            bolumler[-1][1].append(f"**{m.group(1).replace('**', '')}**" if m else satir)
            continue
        parcalar = [x.strip() for x in satir.split(" · ")]
        parcalar = [x.rstrip("·").strip() for x in parcalar if x.strip(" ·")]
        eslesme = [_KV.match(x) for x in parcalar]
        if parcalar and all(eslesme):
            anahtarlar += [(m.group(1).strip(), m.group(2).strip()) for m in eslesme]
        else:
            ozet.append(satir)
    return {"ozet": "\n".join(ozet).strip(), "anahtarlar": anahtarlar,
            "bolumler": [(b, "\n".join(g).strip()) for b, g in bolumler if b or "".join(g).strip()],
            "not": " ".join(dict.fromkeys(notlar))}


def rapor_goster(metin: str) -> None:
    """Raporu okunur gösterir: üstte vurgulu özet ve anahtar kutular, ayrıntılar katlanır başlıklarda."""
    import html as _h

    p = rapor_ayristir(metin)
    if p["anahtarlar"]:
        tablo([[_h.escape(a), f"<b>{_h.escape(d.replace('**', ''))}</b>"] for a, d in p["anahtarlar"]])
    if p["ozet"]:
        st.info(p["ozet"])
    bolumler = p["bolumler"]
    for i, (baslik, govde) in enumerate(bolumler):
        with st.expander(baslik or "Ayrıntı", expanded=not p["ozet"] and i == 0):
            st.markdown(govde or "_Bu bölüm boş._")
    if not p["ozet"] and not bolumler and not p["anahtarlar"]:
        st.markdown(metin)
    if p["not"]:
        st.caption(p["not"])


def sekme_yardim() -> None:
    bolum("Nasıl kullanılır")
    st.markdown(
        """
- **Bugün:** Bugünkü öneri ve reel faiz, hisseye giriş işaretleri, kâğıt üzerinde izlenen strateji, sepet ve yarış, takip ettiklerindeki yenilikler, kısa piyasa özeti.
- **Hisse:** Kodu ya da şirket adını yaz, listeden seç. Üstte puan, sonuç ve adil değer; altında neden alınır, neden alınmaz, bilanço, fiyat, haberler ve diğer oranlar.
- **Listeler:** Takip listesi, günün yükselen ve düşenleri, şirketine göre büyük yeni anlaşmalar, kendi hissesini geri alan şirketler, düşüşte dayananlar, tarama. Haftalık tarama her pazartesi kendiliğinden çalışır.
- **Piyasa:** Endeksler ve grafikleri, faiz ve dağılım, piyasanın değerlemesi, hareketin nedeni, dünya piyasaları.
- **Emtia:** Altın, gümüş, petrol, dolar ve euro: fiyat, grafik, hareketin nedeni.
- **Fonlar:** Dağılımın her payı için aday fonlar.
- **Diğer:** Raporlar, haberler, sektörler, bildirimler, kör bilanço alıştırması, veri sağlığı.
- **Puan:** 1–5 arası, 5 en iyi. 3,5 ve üstü kriterlere uyuyor, 3,0–3,5 sınırda, altı uymuyor.
- **Renkler:** Yeşil artış, kırmızı düşüş, turuncu uyarı. Gri yazı açıklamadır, mavi yazı başlıktır.
- **Sektör ortancası:** F/K, PD/DD ve FD/FAVÖK sektördeki şirketlerin ortancasıyla (medyan) kıyaslanır.
  Ortancadan %20 düşükse *ucuz*, %20 yüksekse *pahalı* sayılır.

Eşikler `config/arayuz.yaml` ve `config/kurallar.yaml` dosyalarındadır.
Veriler herkese açık sitelerden borsapy ile alınır; gecikmeli veya hatalı olabilir.
        """
    )


# Telefonun geri tuşu: sayfa, alt sayfa ve hisse adres çubuğuna yazılır (?s=hisse&h=THYAO, ?s=diger&b=fonlar). Streamlit adres değişince
# tarayıcı geçmişine kayıt ekler; geri tuşu önceki adrese döner ve uygulama o sayfayı yeniden açar.
SAYFA_ADRES = dict(zip(SAYFALAR, ["bugun", "hisse", "listeler", "piyasa", "emtia", "fonlar", "diger"]))
ADRES_SAYFA = {**{v: k for k, v in SAYFA_ADRES.items()}, "ozet": SAYFALAR[0]}
# 22.12.2026 öncesinin sayfa adları: açık kalmış oturumlar bu adları taşır, eski bağlantılar (?s=fonlar) çalışmaya devam eder
ESKI_SAYFALAR = {"🏠 Özet": (SAYFALAR[0], None), "🔎 Hisse": (SAYFALAR[1], None),
                 "💱 Emtia ve Döviz": ("Emtia", None), "📋 Tarama": (SAYFALAR[2], None),
                 "🏭 Sektör": ("Diğer", "sektor"), "📰 Haberler": ("Diğer", "haberler"),
                 "📄 Raporlar": ("Diğer", "raporlar"), "🛡️ Düşüşte dayananlar": (SAYFALAR[2], None),
                 "💼 Fonlar": ("Fonlar", None), "🔔 Bildirimler": ("Diğer", "bildirimler")}


def sayfa_durumunu_duzelt() -> None:
    """Oturumdaki sayfa ya da alt sayfa eski düzendense yenisine çevirir (Diğer > Fonlar artık Fonlar sayfası)."""
    sayfa, alt = st.session_state.get("sayfa"), st.session_state.get("alt_sayfa")
    if sayfa in ESKI_SAYFALAR:
        sayfaya_git(*ESKI_SAYFALAR[sayfa])
    elif sayfa not in SAYFALAR:
        st.session_state["sayfa"] = SAYFALAR[0]
    elif alt in TASINAN:
        alta_git(alt)
    if st.session_state.get("alt_sayfa") not in DIGER:
        st.session_state["alt_sayfa"] = None


def _adres_durumu() -> dict[str, str]:
    sayfa = st.session_state.get("sayfa") or SAYFALAR[0]
    d = {}
    if sayfa != SAYFALAR[0]:
        d["s"] = SAYFA_ADRES[sayfa]
    alt = st.session_state.get("alt_sayfa")
    if sayfa == "Diğer" and alt in DIGER:
        d["b"] = alt
    kod = st.session_state.get("sorgu_kodu")
    if sayfa == SAYFALAR[1] and kod:
        d["h"] = str(kod)
    return d


def adresten_yukle() -> None:
    """Adres, uygulamanın son yazdığından farklıysa (geri/ileri tuşu, paylaşılan bağlantı) durumu ondan kurar."""
    adres = {k: str(st.query_params.get(k)) for k in ("s", "b", "h") if st.query_params.get(k)}
    son = st.session_state.get("_adres_son")
    if son is None and not adres:
        st.session_state["_adres_son"] = {}  # adres boş; durum farklıysa adrese_yaz yazar
        return
    if adres == son:
        return
    s, b = adres.get("s", ""), adres.get("b")
    if s in ADRES_SAYFA:
        if b in TASINAN:   # tek satırlık 'x if … else y' yazma: Streamlit sonucunu (None) sayfaya basar
            alta_git(b)
        else:
            sayfaya_git(ADRES_SAYFA[s], b)
    else:   # eski bağlantılar: ?s=tarama
        alta_git(s)
    kod = re.sub(r"[^A-Z0-9]", "", adres.get("h", "").upper())[:10]
    if kod:
        st.session_state["sorgu_kodu"] = kod
        st.session_state["hisse_secim"] = None
    st.session_state["_adres_son"] = adres


def adrese_yaz() -> None:
    d = _adres_durumu()
    if d != st.session_state.get("_adres_son"):
        st.session_state["_adres_son"] = d
        st.query_params.from_dict(d)


@st.cache_resource(ttl=1800, show_spinner=False)
def _kisisel_cikti_indir(zaman_dilimi: int) -> int:
    from src import kisisel_senkron as ks, portfoy_kayit as pk

    repo, dal = pk.kisisel_repo(sr.ayarlari_oku()["github"])
    return ks.indir(_sir("GITHUB_TOKEN"), repo, dal)


@st.cache_resource(show_spinner=False)
def _kisisel_durum() -> dict:
    return {"is": None, "dilim": None, "ilk": False, "kilit": threading.Lock()}


def _kisisel_indir_arka(dilim: int, durum: dict) -> None:
    try:
        _kisisel_cikti_indir(dilim)
    except Exception as e:
        print(f"[uyari] gizli repodan raporlar indirilemedi: {type(e).__name__}: {e}", file=sys.stderr)
    finally:
        durum["ilk"] = True


def kisisel_ciktilari_al() -> None:
    """Açık repoda raporlar ve veri çıktıları yoktur: gizli repodan indirilir (yarım saatte bir tazelenir).

    İndirme (11.12.2026: ~20 MB arşiv) arka planda yapılır; sayfa yalnız uygulama yeni başladığında ilk
    indirmeyi en çok 30 sn bekler. Önceden her yarım saatte sayfayı ilk açan kişi indirmeyi bekliyordu.

    Testlerde indirilmez: ortamda GITHUB_TOKEN varsa testler gizli repodaki takip listesini ve raporları
    çalışma klasörüne yazıyordu. Takip listesi değiştiği için ikinci çalıştırmada test_tarama_ve_portfoy_dugmeleri
    düşüyordu. Ayrıca kişisel dosya açık repoya yanlışlıkla eklenebilirdi.
    """
    if "pytest" in sys.modules:
        return
    if not _sir("GITHUB_TOKEN") or not sr.ayarlari_oku()["github"].get("kisisel_repo"):
        return
    durum, dilim = _kisisel_durum(), int(time.time() // 1800)
    with durum["kilit"]:
        is_ = durum["is"]
        if durum["dilim"] != dilim and (is_ is None or not is_.is_alive()):
            durum["dilim"] = dilim
            is_ = durum["is"] = threading.Thread(target=_kisisel_indir_arka, args=(dilim, durum),
                                                 name="kisisel_indir", daemon=True)
            is_.start()
    if not durum["ilk"] and is_ is not None:
        is_.join(30)


# Zamanlama yedeği: GitHub zamanlamayı kaçırırsa (10 ve 11.12.2026'da bu repoda hiç çalışmadı) uygulama
# açılınca saati geçmiş oranlar, hazır veri ve denetim işlerini sırayla birer kez başlatır (src/hazir_veri.py
# > YEDEK_ISLER). Önceki iş bitmeden sonraki başlatılmaz; bir sonraki bakışta (10 dk sonra) sıra ona gelir.
@st.cache_resource(show_spinner=False)
def _yedek_baslatilan() -> dict:
    return {}


def zamanlama_yedegi() -> None:
    """Zamanlanmış işler kaçtıysa GitHub'da başlatır (sunucu başına, iş ve kaçan saat başına bir kez).

    Uygulamayı yavaşlatmasın: en çok 10 dakikada bir, arka planda bakar.
    """
    if "pytest" in sys.modules:
        return
    token = _sir("GITHUB_TOKEN")
    if not token:
        return
    durum = _yedek_baslatilan()
    if time.time() - durum.get("kontrol", 0) < 600:
        return
    durum["kontrol"] = time.time()
    try:
        arka_plan(_zamanlama_yedegi_kontrol, token)
    except Exception:
        pass


def _zamanlama_yedegi_kontrol(token: str) -> None:
    try:
        from src import hazir_veri as hv

        ayar = sr.ayarlari_oku()["github"]
        calismalar = {}
        for t in hv.YEDEK_ISLER:
            c = son_calisma(token, ayar["repo"], t["is"])  # None: okunamadı, körlemesine başlatılmaz
            if c is not None:
                c = dict(c, zaman=datetime.fromisoformat(str(c["zaman"]).replace("Z", "+00:00"))
                         if c.get("zaman") else None)
            calismalar[t["is"]] = c
        baslatilan = _yedek_baslatilan()
        basladi = False
        for is_akisi, kacan in hv.yedek_baslatilacaklar(datetime.now(TR_SAAT), calismalar):
            if baslatilan.get(is_akisi) == kacan:
                continue
            baslatilan[is_akisi] = kacan
            tamam, mesaj = github_tetikle(token, ayar, is_akisi)
            basladi = basladi or tamam
            print(f"[bilgi] zamanlama yedeği: {is_akisi} ({kacan:%d.%m %H:%M} kaçtı): "
                  f"{'başlatıldı' if tamam else mesaj}", file=sys.stderr)
        if basladi:
            son_calisma.clear()
    except Exception as e:
        print(f"[uyari] zamanlama yedeği: {type(e).__name__}: {e}", file=sys.stderr)


@st.cache_data(ttl=60, show_spinner=False)
def surum_bilgisi() -> tuple[str, float | None]:
    """Çalışan sürüm: (kısa commit kodu, o commit'in zamanı Unix saniye). Git yoksa dosya saatine düşer."""
    try:
        cikti = subprocess.run(["git", "log", "-1", "--format=%h %ct"], cwd=KOK,
                               capture_output=True, text=True, timeout=5).stdout.split()
        if len(cikti) == 2:
            return cikti[0], float(cikti[1])
    except Exception:
        pass
    try:
        return "", Path(__file__).stat().st_mtime
    except OSError:
        return "", None


def surum_satiri() -> None:
    """Her sayfanın altında hangi sürümün çalıştığını ve ne zaman güncellendiğini gösterir."""
    kod, an = surum_bilgisi()
    zaman = datetime.fromtimestamp(an, ZoneInfo("Europe/Istanbul")).strftime("%d.%m.%Y %H:%M") if an else "bilinmiyor"
    st.caption(f"Sürüm {kod or 'bilinmiyor'} · son güncelleme {zaman} (İstanbul)")


def main() -> None:
    renk_stili()
    canli_yamalari_kur()
    try:
        arka_plan(tms29_hazirla)  # şirket bilgileri sekmesindeki çeyrek rakamları gösterilmeden önce hazır olsun
    except Exception:
        pass
    isiticiyi_baslat()
    if not giris_kontrolu():
        surum_satiri()
        return
    kisisel_ciktilari_al()
    zamanlama_yedegi()
    kimlik_degisti_mi()
    adresten_yukle()
    sayfa_durumunu_duzelt()
    st.segmented_control("Sayfa", SAYFALAR, key="sayfa", label_visibility="collapsed", on_change=_menu_degisti,
                         width="stretch")
    sayfa = st.session_state.get("sayfa") or st.session_state.get("_son_sayfa") or SAYFALAR[0]
    st.session_state["_son_sayfa"] = sayfa
    adrese_yaz()
    dict(zip(SAYFALAR, (sekme_bugun, sekme_hisse, sekme_listeler, sekme_piyasa, sekme_emtia, sekme_fonlar, sekme_diger)))[sayfa]()
    adrese_yaz()
    st.markdown("<div style='height:1.2rem'></div>", unsafe_allow_html=True)
    st.caption("Kurallardan ve herkese açık verilerden hesaplanır. Yatırım tavsiyesi değildir.")
    surum_satiri()


main()
