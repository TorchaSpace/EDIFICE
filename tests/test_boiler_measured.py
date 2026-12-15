"""Ölçülen kazan verimi: 'Yoğuşmalı kazan' önerisi binaya özgü hesaplanır; genel katalog değişmez. Yapay değerler."""
import pytest

from edifice.db import Store
from edifice.engine.envelope import BOILER_ETA_NEW, boiler_saving_measured


def test_saving_formula_and_clipping():
    lo, typ, hi = boiler_saving_measured(0.80)
    assert lo == pytest.approx(1 - 0.80 / BOILER_ETA_NEW) and typ == pytest.approx(1 - 0.75 / BOILER_ETA_NEW)
    assert lo <= typ <= hi
    assert boiler_saving_measured(0.95)[0] == 0.0                 # zaten verimli: alt sınır 0


def test_measured_efficiency_overrides_only_this_building(tmp_path):
    st = Store(str(tmp_path / "t.db"))
    bid = st.seed_demo()
    base = {o.code: o for o in st.load_project(bid).opportunities}["BOILER"]
    st.save_envelope(bid, {"eta_measured": 0.93})
    p = st.load_project(bid)
    b = {o.code: o for o in p.opportunities}["BOILER"]
    assert b.saving_pct < base.saving_pct and b.saving_low == 0.0 and "ölçülen" in b.basis
    assert {o.code: o for o in st.load_opportunities()}["BOILER"].saving_pct == base.saving_pct   # katalog aynı
    st.save_envelope(bid, {"eta_measured": "bozuk"})
    assert {o.code: o for o in st.load_project(bid).opportunities}["BOILER"].saving_pct == base.saving_pct


def test_settings_catalog_is_not_polluted_by_building_override(tmp_path):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from edifice.ui.settings_page import SettingsPage
    st = Store(str(tmp_path / "t.db"))
    bid = st.seed_demo()
    base = {o.code: o.saving_pct for o in st.load_opportunities()}
    st.save_envelope(bid, {"eta_measured": 0.93})
    page = SettingsPage(st.load_project(bid), st, lambda: None)
    assert {o.code: o.saving_pct for o in page.catalog} == base
