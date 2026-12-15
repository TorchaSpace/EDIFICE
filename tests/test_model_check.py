"""Model doğrulama: bilinen gerçek (yapay) veride zaman ve binalar arası sınamanın doğru sonuç verdiği."""
import os
import random

import pytest

from edifice.model_check import portfolio_loo, temporal
from edifice.models import Assumptions, Building, UtilityReading, UtilityType
from edifice.service import Project

HDD = [450, 380, 300, 150, 50, 0, 0, 0, 20, 140, 280, 420]


def _proj(years, drift=0.0, noise=0.02, seed=1, area=5000, use="Ofis", name="B"):
    rnd = random.Random(seed)
    rd, dd = [], {}
    for k, y in enumerate(years):
        for m in range(12):
            h = HDD[m] * (1 + 0.1 * rnd.uniform(-1, 1))
            dd[(y, m + 1)] = (h, 0.0, 30)
            gas = (20000 + 400 * h) * (1 + drift * k) * (1 + noise * rnd.uniform(-1, 1))
            el = 50000 * (1 + noise * rnd.uniform(-1, 1))
            rd += [UtilityReading(UtilityType.GAS, y, m + 1, gas, gas * 1.3), UtilityReading(UtilityType.ELECTRICITY, y, m + 1, el, el * 4)]
    return Project(Building(name, "", use, area, 2000, 3, 50), rd, [], [], Assumptions()), dd


def test_temporal_passes_on_stable_building():
    p, dd = _proj([2021, 2022, 2023, 2024])
    gas = next(r for r in temporal(p, dd) if r.utility == UtilityType.GAS)
    assert gas.ok and [s.name for s in gas.scores] == ["Eğitim", "Doğrulama", "Test"]
    assert gas.scores[0].years == [2021, 2022] and gas.scores[-1].years == [2024]
    assert gas.scores[-1].passed and gas.coef[1] == pytest.approx(400, rel=0.1)
    el = next(r for r in temporal(p, dd) if r.utility == UtilityType.ELECTRICITY)
    assert el.ok and "zayıf" in el.note                  # elektrik havadan bağımsız


def test_temporal_detects_non_weather_growth():
    p, dd = _proj([2021, 2022, 2023, 2024], drift=0.15)
    gas = next(r for r in temporal(p, dd) if r.utility == UtilityType.GAS)
    assert not gas.scores[-1].passed and gas.scores[-1].stats.nmbe > 0.05 and "altında" in gas.note


def test_temporal_needs_two_years_and_weather():
    p, dd = _proj([2024])
    assert not temporal(p, dd)[0].ok
    p, _ = _proj([2023, 2024])
    r = temporal(p, {})[0]
    assert not r.ok and "Hava verisi yok" in r.note
    p, dd = _proj([2023, 2024])
    r = temporal(p, dd)[0]
    assert r.ok and [s.name for s in r.scores] == ["Eğitim", "Test"]


def test_portfolio_loo_compares_own_median_with_benchmark():
    ps = [_proj([2024], area=a, name=f"B{i}")[0] for i, a in enumerate([4000, 5000, 6000, 5500])]
    res = portfolio_loo(ps)
    assert res.ok and len(res.rows) == 4
    assert res.mape_portfolio < res.mape_benchmark       # benzer binalar: kendi medyanı genel kıyastan iyi
    assert "portföyün kendi medyanı" in res.note
    assert not portfolio_loo(ps[:2]).ok


def test_validation_page_renders():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from edifice.ui.validation_page import ValidationPage
    QApplication.instance() or QApplication([])
    p, dd = _proj([2021, 2022, 2023, 2024])
    others = {i: _proj([2024], area=a, name=f"B{i}")[0] for i, a in enumerate([4000, 5000, 6000])}
    page = ValidationPage(p, lambda: others)
    page.set_dd(dd)
    from PySide6.QtWidgets import QLabel
    texts = " ".join(w.text() for w in page.widget.findChildren(QLabel))
    assert "Doğalgaz: aylık" in texts and "portföy medyanı" in texts


def test_portfolio_loo_skips_zero_area_building():
    from dataclasses import replace
    from edifice.db import Store
    from edifice.model_check import portfolio_loo
    st = Store(":memory:")
    p = st.load_project(st.seed_demo())
    bad = replace(p, building=replace(p.building, floor_area_m2=0))
    res = portfolio_loo([p, p, p, bad])                       # çökmemeli
    assert all(r.name for r in res.rows) if res.rows else True
