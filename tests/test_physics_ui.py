"""Fizik modeli ve optimizasyon sekmeleri: girdi kaydı, hava gelince yeniden hesap, eksik girdide çökmeden açıklama."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QTableWidget  # noqa: E402

from edifice import weather  # noqa: E402
from edifice.db import Store  # noqa: E402
from edifice.ui.main_window import MainWindow  # noqa: E402
from edifice.ui.physics_page import OptimizationPage, PhysicsPage, format_layers, parse_layers  # noqa: E402
from test_weather_norm import synth_daily  # noqa: E402


def _app():
    return QApplication.instance() or QApplication([])


def _texts(page):
    return " ".join(l.text() for l in page.out.findChildren(QLabel))


def test_layer_text_roundtrip():
    assert parse_layers("0,20:0,50; 0,02:0,87") == [[0.2, 0.5], [0.02, 0.87]]
    assert parse_layers(format_layers([[0.2, 0.5]])) == [[0.2, 0.5]]


def test_physics_page_saves_and_computes_packages():
    _app()
    store = Store(":memory:")
    bid = store.seed_demo()
    p = store.load_project(bid)
    page = PhysicsPage(p, store)
    assert "soruları cevaplayıp" in _texts(page)                                      # boşken uydurmaz, hızlı kuruluma yönlendirir
    env = {"volume_m3": 9000, "ach": 0.8, "eta": 0.85, "insulation_lambda": 0.035, "eta_new": 0.95,
           "targets": {"wall": 0.5, "window": 1.6}, "costs": {"wall": 900},
           "elements": [{"name": "Duvar", "kind": "wall", "area": 1200, "layers": [[0.2, 0.5]]},
                        {"name": "Pencere", "kind": "window", "area": 300, "u": 2.8}]}
    store.save_envelope(bid, env)
    page = PhysicsPage(p, store)
    got, errs = page.read_env()
    assert not errs and len(got["elements"]) == 2 and got["elements"][0]["layers"] == [[0.2, 0.5]]
    assert got["elements"][0]["area"] == 1200
    page.save()
    assert store.load_envelope(bid)["eta"] == 0.85
    page.set_dd(weather.monthly_degree_days(synth_daily(2014, 2025, lambda y: 0.0)))
    tables = page.out.findChildren(QTableWidget)
    assert len(tables) == 2 and tables[1].rowCount() == 7                # 3 önlem: 3 tekli + 3 ikili + 1 üçlü
    assert "Normal yıl HDD" in _texts(page)


def test_optimization_page_and_tabs_open():
    _app()
    store = Store(":memory:")
    bid = store.seed_demo()
    w = MainWindow(store.load_project(bid), store)
    for tab in ("Fizik modeli", "Optimizasyon"):
        w.go("Projeler", tab)
        assert w._tab_of(w.cur) == tab
    w.go("Raporlar", "Kaynaklar ve Yöntem")
    page = OptimizationPage(store.load_project(bid))
    assert page.points and any(x.pareto for x in page.points)
    page.w["carbon"].setValue(5.0)                                         # ağırlık değişince yeniden çizer
    assert "önerilen" in " ".join(l.text() for l in page.out.findChildren(QLabel))


def test_water_page_saves_without_clobbering_envelope():
    _app()
    from edifice.ui.physics_page import WaterPage
    store = Store(":memory:")
    bid = store.seed_demo()
    p = store.load_project(bid)
    store.save_envelope(bid, {"volume_m3": 100.0, "elements": []})
    page = WaterPage(p, store)
    assert "Eksik girdiler" in _texts(page)
    page.roof.setValue(1500)
    page.precip.setValue(392.4)
    page.runoff.setValue(0.8)
    page.eff.setValue(0.9)
    page.save()
    env = store.load_envelope(bid)
    assert env["volume_m3"] == 100.0 and env["water"]["roof_m2"] == 1500
    assert "423,8" in _texts(page)
    ph = PhysicsPage(p, store)
    ph.save()                                                                   # fizik sekmesi kaydı su girdisini silmez
    assert store.load_envelope(bid)["water"]["roof_m2"] == 1500


def test_quick_setup_builds_calibrated_model_from_five_answers():
    _app()
    store = Store(":memory:")
    bid = store.seed_demo()
    p = store.load_project(bid)
    page = PhysicsPage(p, store)
    assert not page.form.isVisible()                                         # gelişmiş form varsayılan olarak gizli
    page.q["wall"].setCurrentText("Yok")
    page.q["window"].setCurrentText("Tek cam")
    page.q["system"].setCurrentText("Standart kazan")
    page.quick_save()
    assert store.load_envelope(bid)["quick"]["wall"] == "Yok"
    page.set_dd(weather.monthly_degree_days(synth_daily(2014, 2025, lambda y: 0.0)))
    txt = _texts(page)
    assert "Hızlı kurulum" in txt and "Tahmini olanlar" in txt
    tables = page.out.findChildren(QTableWidget)
    assert len(tables) == 2 and tables[1].rowCount() >= 3                    # duvar, çatı, pencere, kazan paketleri
