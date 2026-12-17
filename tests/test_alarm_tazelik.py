"""Özet ve Raporlar'daki "Sert hareket" uyarısı yalnız son makro kontrolün alarmını gösterir.

17.12.2026: 11.12'deki Brent %-5,6 alarmı (canlidoviz: 89,72 -> 84,64) sonraki alarmsız
kontrollerden sonra da Özet'te kaldı; ALARM.md gizli repodan hiç silinmiyordu."""
from datetime import date

ALARM = ("# Günlük makro kontrol – 2026-12-12\n\n"
         "**RİSK ALARMI:** Brent petrol günlük -5.6% (eşik ±5%)\n")


def _makro(gun: str) -> str:
    return f"# Günlük makro kontrol – {gun}\n\nSert hareket yok.\n"


def test_sonraki_alarmsiz_kontrolden_sonra_alarm_eskidir(tmp_path):
    import streamlit_app as app
    (tmp_path / "ALARM.md").write_text(ALARM, encoding="utf-8")
    (tmp_path / "makro_son.md").write_text(_makro("2026-12-16"), encoding="utf-8")
    assert not app.alarm_guncel_mi(tmp_path / "ALARM.md", tmp_path / "makro_son.md")


def test_ayni_kontrolun_alarmi_gosterilir(tmp_path):
    import streamlit_app as app
    (tmp_path / "ALARM.md").write_text(ALARM, encoding="utf-8")
    (tmp_path / "makro_son.md").write_text(ALARM, encoding="utf-8")
    assert app.alarm_guncel_mi(tmp_path / "ALARM.md", tmp_path / "makro_son.md")


def test_makro_son_yoksa_eski_alarm_gun_sinirina_bakar(tmp_path):
    import streamlit_app as app
    (tmp_path / "ALARM.md").write_text(ALARM, encoding="utf-8")
    yok = tmp_path / "makro_son.md"
    assert app.alarm_guncel_mi(tmp_path / "ALARM.md", yok, bugun=date(2026, 12, 14))
    assert not app.alarm_guncel_mi(tmp_path / "ALARM.md", yok, bugun=date(2026, 12, 17))


def test_alarm_yoksa_ya_da_tarihsizse(tmp_path):
    import streamlit_app as app
    assert not app.alarm_guncel_mi(tmp_path / "ALARM.md", tmp_path / "makro_son.md")
    (tmp_path / "ALARM.md").write_text("# Günlük makro kontrol\n\n**RİSK ALARMI:** x\n", encoding="utf-8")
    assert app.alarm_guncel_mi(tmp_path / "ALARM.md", tmp_path / "makro_son.md")  # eski biçim: gösterilir


def test_uyari_satiri_kontrol_gununu_soyler(tmp_path, monkeypatch):
    import streamlit_app as app
    monkeypatch.setattr(app, "RAPORLAR", tmp_path)
    (tmp_path / "ALARM.md").write_text(ALARM, encoding="utf-8")
    (tmp_path / "makro_son.md").write_text(ALARM, encoding="utf-8")
    assert app.risk_alarmi_satiri() == "Brent petrol günlük -5.6% (eşik ±5%) (12.12.2026 kontrolü)"
    (tmp_path / "makro_son.md").write_text(_makro("2026-12-16"), encoding="utf-8")
    assert app.risk_alarmi_satiri() is None
