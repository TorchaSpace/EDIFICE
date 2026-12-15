"""Kilitli tahmin takibi: tahmin bir kez yazılır, değişmez; fatura gelince doğru karşılaştırılır. Yapay veri."""
from datetime import date

from test_model_check import HDD, _proj

from edifice.db import Store
from edifice.engine import forecast_track as ft
from edifice.models import UtilityReading, UtilityType


def _dd_ext(dd, years):
    out = dict(dd)
    for y in years:
        for m in range(12):
            out[(y, m + 1)] = (HDD[m], 0.0, 30)
    return out


def test_make_forecasts_next_months_with_interval():
    p, dd = _proj([2022, 2023, 2024])
    fs = ft.make(p, dd, today=date(2025, 1, 5))
    gas = [f for f in fs if f.utility == UtilityType.GAS]
    assert [(f.year, f.month) for f in gas] == [(2025, 1), (2025, 2), (2025, 3)]
    jan = gas[0]
    assert jan.lo < jan.predicted < jan.hi and abs(jan.predicted - (20000 + 400 * 450)) / jan.predicted < 0.1
    assert all(f.utility != UtilityType.ELECTRICITY for f in fs)      # elektrik havaya bağlı değil: tahmin kilitlenmez
    assert len({f.digest for f in fs}) == len(fs)


def test_lock_is_write_once_and_check_compares(tmp_path):
    st = Store(str(tmp_path / "t.db"))
    p, dd = _proj([2022, 2023, 2024])
    bid = st.save_building(p.building, p.readings, [])
    fs = ft.make(p, dd, today=date(2025, 1, 5))
    assert st.lock_forecasts(bid, fs) == len(fs)
    for f in fs:
        f.predicted *= 2
    assert st.lock_forecasts(bid, fs) == 0                          # kilitli: üzerine yazılmaz
    locked = st.load_forecasts(bid)
    assert abs(locked[0].predicted - fs[0].predicted / 2) < 1e-6
    # gerçek faturalar gelir (aynı fizik, %3 sapma)
    real = [UtilityReading(UtilityType.GAS, 2025, m, (20000 + 400 * HDD[m - 1]) * 1.03, 1.0) for m in (1, 2)]
    p2 = st.load_project(bid)
    p2.readings.extend(real)
    checks = ft.check(locked, p2, _dd_ext(dd, [2025]))
    assert [(c.f.year, c.f.month) for c in checks] == [(2025, 1), (2025, 2)]
    assert all(abs(c.err) < 0.12 for c in checks) and all(c.weather_pred for c in checks)
    assert "2 kilitli tahmin" in ft.summary(checks)
    assert "Henüz" in ft.summary([])
    st.delete_building(bid)
    assert st.load_forecasts(bid) == []


def test_too_little_data_gives_no_forecast():
    p, dd = _proj([2024])
    p.readings[:] = [r for r in p.readings if r.month <= 8]
    assert ft.make(p, dd) == []


def test_validation_page_shows_locked_forecasts():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from edifice.ui.validation_page import ValidationPage
    p, dd = _proj([2022, 2023, 2024])
    fs = ft.make(p, dd, today=date(2025, 1, 5))
    vp = ValidationPage(p, lambda: {}, lambda: fs)
    vp.set_dd(dd)
    assert vp.fp.lay.count() >= 2                                    # özet + tablo
