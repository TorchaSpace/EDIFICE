"""Fizik modeli (EN ISO 6946 + derece-gün), birleşik etki, küresel maliyet, Pareto, hata ölçütleri, veri kökeni,
Eğitim/Doğrulama/Test ayrımı ve standart kapsamı kaydı."""
import math
from pathlib import Path

import numpy as np
import pytest

from edifice import weather
from edifice.calc_registry import CALCULATIONS, STANDARDS, TOOLS, render_markdown
from edifice.dataset_split import (MedianEUIBaseline, Sample, check_no_leakage, evaluate, run_baseline, split)
from edifice.engine import envelope as ev
from edifice.engine.finance import global_cost
from edifice.engine.optimizer import best_package, pareto_packages, weighted_best
from edifice.engine.stats import error_stats, fractional_savings_uncertainty
from edifice.engine.weather_norm import _fit
from edifice.models import Assumptions, UtilityType
from edifice.provenance import ESTIMATED, MEASURED, MISSING, classify
from edifice.service import Project
from test_weather_norm import synth_daily

ROOT = Path(__file__).resolve().parent.parent


def env_sample(**kw):
    e = {"volume_m3": 9000.0, "ach": 0.8, "eta": 0.85, "thermal_bridge_du": 0.0,
         "elements": [{"name": "Dış duvar", "kind": "wall", "area": 1200.0, "layers": [[0.20, 0.50], [0.02, 0.87]]},
                      {"name": "Çatı", "kind": "roof", "area": 600.0, "u": 1.2},
                      {"name": "Döşeme", "kind": "floor", "area": 600.0, "u": 0.9},
                      {"name": "Pencere", "kind": "window", "area": 350.0, "u": 2.8}]}
    e.update(kw)
    return e


@pytest.fixture(scope="module")
def dd():
    return weather.monthly_degree_days(synth_daily(2014, 2025, lambda y: 0.0))


# ---------------------------------------------------------------- EN ISO 6946

def test_u_value_from_layers_matches_hand_calculation():
    wall = {"kind": "wall", "layers": [[0.20, 0.50], [0.02, 0.87]]}
    r = 0.13 + 0.20 / 0.50 + 0.02 / 0.87 + 0.04
    assert ev.u_value(wall) == pytest.approx(1 / r)
    roof = {"kind": "roof", "layers": [[0.2, 2.0]]}                     # yukarı akış: R_si 0,10
    assert ev.u_value(roof) == pytest.approx(1 / (0.10 + 0.1 + 0.04))
    floor = {"kind": "floor", "layers": [[0.2, 2.0]], "heat_flow": "down"}
    assert ev.u_value(floor) == pytest.approx(1 / (0.17 + 0.1 + 0.04))


def test_invalid_inputs_are_reported_not_defaulted():
    with pytest.raises(ev.EnvelopeError):
        ev.u_value({"name": "x", "layers": [[0.1, 0]]})
    miss = ev.validate({"elements": []})
    assert any("hacim" in m for m in miss) and any("verim" in m for m in miss) and any("Hava" in m for m in miss)
    rep = ev.building_report({}, {}, {})
    assert not rep.ok and rep.missing


def test_heat_loss_components():
    e = env_sample()
    hl = ev.heat_loss(e)
    ua = sum(ev.u_value(x) * x["area"] for x in e["elements"])
    assert hl.h_tr == pytest.approx(ua)
    assert hl.h_ve == pytest.approx(0.8 * 9000 * 1.204 * 1005 / 3600)
    assert sum(hl.share().values()) == pytest.approx(1.0)
    tb = ev.heat_loss(env_sample(thermal_bridge_du=0.05))
    assert tb.h_tr - hl.h_tr == pytest.approx(0.05 * (1200 + 600 + 600))     # pencere hariç opak alan


def test_monthly_need_is_h_times_degree_hours():
    q = ev.monthly_need_kwh(1000.0, {(2025, 1): 400.0})
    assert q[(2025, 1)] == pytest.approx(1000 * 400 * 24 / 1000)


# ---------------------------------------------------------------- birleşik etki

def test_insulation_adds_resistance_and_input_is_not_mutated():
    e = env_sample()
    before = ev.u_value(e["elements"][0])
    new = ev.apply_measures(e, [{"type": "insulate", "kind": "wall", "thickness_m": 0.08, "conductivity": 0.035}])
    assert ev.u_value(new["elements"][0]) == pytest.approx(1 / (1 / before + 0.08 / 0.035))
    assert ev.u_value(e["elements"][0]) == pytest.approx(before)


def test_combined_effect_is_physical_not_additive():
    e = env_sample()
    ms = [{"type": "insulate", "kind": "wall", "thickness_m": 0.08, "conductivity": 0.035},
          {"type": "boiler", "eta_new": 0.95}]
    pk = ev.evaluate_packages(e, ms, hdd_year=2000.0)
    both = [p for p in pk if len(p.labels) == 2][0]
    singles = [p.reduction for p in pk if len(p.labels) == 1]
    assert both.reduction < sum(singles)                                  # verim artışı küçülen yüke uygulanır
    assert both.reduction == pytest.approx(1 - (1 - singles[0]) * (1 - singles[1]))
    assert both.sum_of_singles == pytest.approx(sum(singles))


def test_insulation_thickness_for_target_and_no_invented_targets():
    wall = {"kind": "wall", "u": 1.5}
    d = ev.insulation_for_target(wall, 0.4, 0.035)
    assert d == pytest.approx(0.07)                                       # 0,035·(1/0,4 − 1/1,5) = 0,064 → 7 cm
    assert 1 / (1 / 1.5 + d / 0.035) <= 0.4
    assert ev.insulation_for_target(wall, 2.0, 0.035) is None
    assert ev.auto_measures(env_sample(), {}, None) == []                 # hedef girilmeden önlem uydurulmaz
    ms = ev.auto_measures(env_sample(), {"wall": 0.5, "roof": 0.3, "window": 1.6}, 0.035, eta_new=0.95,
                          costs={"wall": 900.0})
    kinds = [(m["type"], m.get("kind")) for m in ms]
    assert ("insulate", "wall") in kinds and ("insulate", "roof") in kinds and ("window", None) in kinds
    assert ("boiler", None) in kinds and ("insulate", "floor") not in kinds
    assert ev.measure_cost(env_sample(), ms[0]) == pytest.approx(900.0 * 1200)
    assert ev.measure_cost(env_sample(), ms[1]) is None                   # bedel girilmedi → None


# ---------------------------------------------------------------- kalibrasyon ve ters model

def test_calibration_recovers_known_bias(dd):
    e = env_sample()
    hdd = ev.hdd_from_weather(dd)
    model = ev.delivered_kwh(e, hdd)
    measured = {k: v * 1.2 for k, v in model.items() if k[0] >= 2023 and v > 0}
    cal = ev.calibrate(e, measured, hdd)
    assert cal.ok and cal.ratio == pytest.approx(1.2)
    assert cal.stats.nmbe == pytest.approx(0.2 / 1.2, rel=1e-6)


def test_inverse_model_recovers_heat_loss_coefficient(dd):
    e = env_sample()
    h = ev.heat_loss(e).h_total
    ks = sorted(k for k in dd if k[0] >= 2022)
    y = np.array([3000 + h * dd[k][0] * 24 / 1000 / e["eta"] for k in ks])      # taban + ısıtma
    (a, b, c), r2 = _fit(y, np.array([dd[k][0] for k in ks]), np.array([dd[k][1] for k in ks]))
    assert ev.effective_hlc_from_slope(b, e["eta"]) == pytest.approx(h, rel=1e-6)


def test_building_report_end_to_end(dd):
    e = env_sample(targets={"wall": 0.5, "window": 1.6}, insulation_lambda=0.035, eta_new=0.95)
    hdd = ev.hdd_from_weather(dd)
    gas = {k: v for k, v in ev.delivered_kwh(e, hdd).items() if k[0] == 2025}
    rep = ev.building_report(e, gas, dd, gas_slope=None)
    assert rep.ok and rep.hdd_year > 0 and rep.packages
    best = max(rep.packages, key=lambda p: p.reduction)
    assert len(best.labels) == len(rep.measures)
    assert ev.calibrated_saving_kwh(rep, best) == pytest.approx(rep.measured_gas_year * best.reduction)


# ---------------------------------------------------------------- küresel maliyet (AB 244/2012 Ek I)

def test_global_cost_annuity_and_residual_value():
    a = Assumptions()
    a.discount_rate, a.horizon_years = 0.05, 20
    g = global_cost(1000.0, 100.0, a, component_life=None, escalation=0.0)
    annuity = (1 - 1.05 ** -20) / 0.05
    assert g.running == pytest.approx(100 * annuity)
    assert g.total == pytest.approx(1000 + 100 * annuity)
    g2 = global_cost(1000.0, 0.0, a, component_life=30)               # ömür > τ → kalıntı değer 1/3
    assert g2.replacements == 0 and g2.residual == pytest.approx(1000 * (10 / 30) / 1.05 ** 20)
    g3 = global_cost(1000.0, 0.0, a, component_life=15)               # 15. yılda yenileme, 10/15 kalır
    assert g3.replacements == pytest.approx(1000 / 1.05 ** 15)
    assert g3.residual == pytest.approx(1000 * (10 / 15) / 1.05 ** 20)


# ---------------------------------------------------------------- çok amaçlı optimizasyon

def test_pareto_front_is_non_dominated_and_contains_npv_optimum():
    p = Project.mock()
    k = p.kpis()
    from edifice.engine.opportunities import unit_prices
    prices = unit_prices(p.readings, p.year)
    pts = pareto_packages(p.opportunities, p.building, k, prices, p.assumptions, budget=None)
    front = [x for x in pts if x.pareto]
    assert front
    best_npv = max(pts, key=lambda x: x.npv)
    assert best_npv.pareto
    codes, fin = best_package(p.opportunities, p.building, k, prices, p.assumptions, budget=1e15)
    if fin is not None:
        assert fin.npv == pytest.approx(best_npv.npv)
    max_energy = max(pts, key=lambda x: x.energy_saved_kwh)
    assert max_energy.pareto or any(x.energy_saved_kwh == max_energy.energy_saved_kwh and x.pareto for x in pts)
    w = weighted_best(pts, {"npv": 1.0})
    assert w.npv == pytest.approx(best_npv.npv)


# ---------------------------------------------------------------- hata ölçütleri

def test_error_stats_definitions():
    s = error_stats([10, 10, 10, 10], [10, 10, 10, 10])
    assert s.cv_rmse == 0 and s.nmbe == 0 and s.mape == 0
    s = error_stats([10, 20, 30], [12, 18, 33], p=1)
    assert s.cv_rmse == pytest.approx(math.sqrt((4 + 4 + 9) / 2) / 20)
    assert s.nmbe == pytest.approx((-2 + 2 - 3) / (2 * 20))
    assert fractional_savings_uncertainty(0.1, 24, 12, 0.2) > fractional_savings_uncertainty(0.1, 24, 12, 0.4)
    assert fractional_savings_uncertainty(0.1, 24, 12, 0.0) is None


# ---------------------------------------------------------------- Eğitim / Doğrulama / Test

def _samples(n=60):
    types = ["Ofis", "Okul", "Konut"]
    return [Sample(f"B{i:03d}", types[i % 3], 80 + 40 * (i % 3) + (i % 7)) for i in range(n)]


def test_split_is_disjoint_deterministic_stratified_and_stable():
    s = _samples()
    asg = split({x.building_id: x.use_type for x in s})
    assert asg == split({x.building_id: x.use_type for x in s})
    for t in ("Ofis", "Okul", "Konut"):
        kinds = {asg[x.building_id] for x in s if x.use_type == t}
        assert kinds == {"train", "validation", "test"}
    n_test = sum(v == "test" for v in asg.values())
    assert 6 <= n_test <= 12
    check_no_leakage(asg, [(x.building_id, None) for x in s])
    with pytest.raises(ValueError):
        check_no_leakage(asg, [("YOK", None)])
    unstrat = split({x.building_id: None for x in s}, stratify=False)
    more = split({**{x.building_id: None for x in s}, "YENİ-1": None, "YENİ-2": None}, stratify=False)
    assert all(more[b] == unstrat[b] for b in unstrat)                    # yeni bina eski atamaları değiştirmez


def test_baseline_never_sees_test_buildings():
    s = _samples()
    res = run_baseline(s)
    assert set(res) == {"train", "validation", "test"}
    assert res["test"].stats is not None and res["test"].n_buildings >= 2
    asg = split({x.building_id: x.use_type for x in s})
    train = [x for x in s if asg[x.building_id] == "train"]
    m = MedianEUIBaseline().fit(train)
    test = [x for x in s if asg[x.building_id] == "test"]
    assert not {x.building_id for x in train} & {x.building_id for x in test}
    assert evaluate(m.predict, test, "test").stats.cv_rmse == pytest.approx(res["test"].stats.cv_rmse)


# ---------------------------------------------------------------- veri kökeni

def test_provenance_separates_measured_estimated_missing():
    p = Project.mock()
    items = classify(p, envelope={}, has_weather=False)
    st = {(i.group, i.name): i.status for i in items}
    assert st[("Tüketim", "Elektrik")] == MEASURED
    assert st[("Konum ve iklim", "Derece-gün (HDD/CDD)")] == MISSING
    assert st[("Fizik modeli", "Bina kabuğu (U, alan, hacim, hava değişimi, verim)")] == MISSING
    p.readings = [r for r in p.readings if r.utility != UtilityType.WATER]
    assert {(i.group, i.name): i.status for i in classify(p)}[("Tüketim", "Su")] == MISSING
    t = p.assumptions.default_tariffs[UtilityType.ELECTRICITY]
    for r in p.readings:
        if r.utility == UtilityType.ELECTRICITY:
            r.cost = r.consumption * t
    assert {(i.group, i.name): i.status for i in classify(p)}[("Maliyet", "Elektrik")] == ESTIMATED


# ---------------------------------------------------------------- standart kapsamı kaydı

REQUESTED = ["TS 825", "BEP", "ETKB", "52016-1", "52000-1", "6946", "50006", "IPMVP", "Guideline 14", "Standard 140",
             "16941", "Su Verimliliği", "15459-1", "52120-1", "16798"]


def test_every_requested_standard_and_tool_is_assessed():
    names = " ".join(s[0] for s in STANDARDS)
    for key in REQUESTED:
        assert key in names, key
    tools = " ".join(t[0] for t in TOOLS)
    for key in ("EnergyPlus", "OpenStudio", "PVGIS", "MGM", "SciPy", "Pyomo", "pymoo", "scikit-learn"):
        assert key in tools, key
    for _, title, formula, std, data, mod in CALCULATIONS:
        assert formula and std and data
        assert (ROOT / "edifice" / mod).exists(), mod


def test_standards_document_is_up_to_date():
    doc = ROOT / "docs" / "STANDART_ANALIZI.md"
    assert doc.read_text(encoding="utf-8").strip() == render_markdown().strip(), "python tools/make_docs.py çalıştırın"


# ---------------------------------------------------------------- doğrulama turu düzeltmeleri

def test_gas_emission_factor_is_on_gross_heating_value_basis():
    from edifice.invoice import GAS_KWH_PER_SM3
    assert GAS_KWH_PER_SM3 == pytest.approx(9155 * 4.184 / 3600, abs=0.01)     # EPDK: 9155 kcal/Sm³ ÜID = 10,64 kWh
    assert Assumptions().emission_factor_kg_per_kwh[UtilityType.GAS] == pytest.approx(0.202 * 0.9, abs=5e-4)


def test_stored_gas_factor_migrates_once_and_respects_user_value():
    import json
    from edifice.db import Store, assumptions_to_json
    st = Store(":memory:")
    a = Assumptions()
    a.emission_factor_kg_per_kwh[UtilityType.GAS] = 0.202
    st.conn.execute("INSERT OR REPLACE INTO settings VALUES ('assumptions', ?)", (assumptions_to_json(a),))
    st.conn.execute("DELETE FROM settings WHERE key='gas_ef_gcv'")
    st._migrate_gas_ef_gcv()
    assert st.load_assumptions().emission_factor_kg_per_kwh[UtilityType.GAS] == pytest.approx(0.182)
    a.emission_factor_kg_per_kwh[UtilityType.GAS] = 0.19                       # kullanıcı değeri: dokunulmaz
    st.conn.execute("UPDATE settings SET value=? WHERE key='assumptions'", (assumptions_to_json(a),))
    st.conn.execute("DELETE FROM settings WHERE key='gas_ef_gcv'")
    st._migrate_gas_ef_gcv()
    assert json.loads(st.get_setting("assumptions"))["emission"]["gas"] == pytest.approx(0.19)


def test_calibration_criteria_and_scaled_fit(dd):
    e = env_sample()
    hdd = ev.hdd_from_weather(dd)
    model = ev.delivered_kwh(e, hdd)
    exact = {k: v for k, v in model.items() if k[0] >= 2023 and v > 0}
    assert ev.calibrate(e, exact, hdd).meets_criteria
    biased = {k: v * 1.2 for k, v in exact.items()}
    cal = ev.calibrate(e, biased, hdd)
    assert not cal.meets_criteria and cal.scaled.cv_rmse == pytest.approx(0, abs=1e-9)


# ---------------------------------------------------------------- yağmur suyu / gri su (ÇŞİDB kılavuzu)

def test_rainwater_matches_ministry_worked_example():
    from edifice.engine import water
    y = water.rain_yield_m3(1500, 392.4, 0.8, 0.9)
    assert y * 1000 == pytest.approx(423_792, rel=1e-6)                          # kılavuz örneği: 423.792 L/yıl
    rep = water.assess({"roof_m2": 1500, "precip_mm": 392.4, "runoff": 0.8, "efficiency": 0.9})
    assert rep.rain_tank_min_m3 == pytest.approx(25.43, abs=0.01)                  # %6 → 25,43 m³
    assert rep.rain_required                                                       # çatı > 1.000 m², depo > 7 m³
    assert rep.rain_saving_m3 is None                                              # ihtiyaç girilmeden tasarruf uydurulmaz


def test_rainwater_and_greywater_rules():
    from edifice.engine import water
    small = water.assess({"roof_m2": 300, "precip_mm": 400, "runoff": 0.8, "efficiency": 0.9, "parcel_m2": 900})
    assert small.rain_required is False
    ok, _ = water.grey_required("konaklama", 250, None)
    assert ok and not water.grey_required("eğitim", None, 50_000)[0]
    assert water.grey_required("kamu", None, 30_001)[0] and not water.grey_required("avm", None, 9_000)[0]
    rep = water.assess({"roof_m2": 1500, "precip_mm": 400, "runoff": 0.8, "efficiency": 0.9, "nonpotable_m3_year": 300,
                        "persons": 100, "toilet_l_day": 35, "grey_l_day": 60, "days_year": 250}, measured_water_m3=2000)
    assert rep.grey_tank_min_m3 == pytest.approx(0.5 * 100 * 35 / 1000)          # kılavuz: 100 kişi, 3.500 L → 1.750 L
    assert rep.rain_saving_m3 == 300 and rep.grey_saving_m3 == pytest.approx(3.5 * 250)
    assert rep.total_saving_m3 == 300                                              # aynı klozet ihtiyacı paylaşılır
    with pytest.raises(ValueError):
        water.rain_yield_m3(100, 400, 1.5, 0.9)


# ---------------------------------------------------------------- hızlı kurulum

def test_quick_envelope_geometry_and_calibration():
    ans = {"wall": "Var", "roof": "Bilmiyorum", "window": "Tek cam", "system": "Yoğuşmalı kazan", "glazing": "Orta"}
    r = ev.quick_envelope(4800, 6, ans)
    assert not r.calibrated and r.env["eta"] == 0.95 and r.env["eta_new"] is None
    walls = [e for e in r.env["elements"] if e["kind"] == "wall"][0]
    win = [e for e in r.env["elements"] if e["kind"] == "window"][0]
    facade = 4 * math.sqrt(800) * 3.0 * 6
    assert walls["area"] + win["area"] == pytest.approx(facade, abs=0.2) and win["area"] == pytest.approx(0.25 * facade, abs=0.1)
    assert walls["u"] == 0.60 and win["u"] == 4.63                            # bilinen cevaplar ölçeklenmez
    h0 = ev.heat_loss(r.env).h_total
    rc = ev.quick_envelope(4800, 6, ans, h_eff=h0 * 0.8)
    assert rc.calibrated and ev.heat_loss(rc.env).h_total == pytest.approx(h0 * 0.8, rel=1e-6)
    assert [e for e in rc.env["elements"] if e["kind"] == "wall"][0]["u"] == 0.60
    wild = ev.quick_envelope(4800, 6, ans, h_eff=h0 * 50)
    assert wild.scale == ev.CAL_BOUNDS[1] and "sınırlandı" in wild.note


def test_water_quick_defaults_only_need_rainfall():
    from edifice.engine import water
    p = Project.mock()
    d = water.quick_defaults(p.building)
    assert d["precip_mm"] is None and d["roof_m2"] > 0
    rep = water.assess(d)
    assert not rep.ok and rep.missing == ["Yıllık yağış (MGM il ortalaması)"]
    rep = water.assess({**d, "precip_mm": 400}, measured_water_m3=p.kpis().water_m3)
    assert rep.ok and rep.nonpotable_m3 and rep.total_saving_m3 > 0


def test_quick_usage_factor_default_and_low_bill_goes_to_usage():
    """İşletme katsayısı: cevap yoksa kullanım tipinden; fatura kabuğun alt sınırının da altındaysa fark işletme katsayısına
    yazılır ve model faturayı yine tutturur (yapay sayılarla)."""
    from edifice.engine import envelope as ev
    ans = {"wall": "Yok", "roof": "Bilmiyorum", "window": "Bilmiyorum", "system": "Standart kazan", "glazing": "Orta"}
    office = ev.quick_envelope(5000, 4, ans, use_type="Ofis")
    home = ev.quick_envelope(5000, 4, ans, use_type="Konut")
    assert office.env["usage"] == 0.75 and home.env["usage"] == 1.0
    assert ev.annual_delivered(office.env, 2000) == pytest.approx(0.75 * ev.annual_delivered(home.env, 2000))
    h_typ = ev.heat_loss(home.env).h_total
    low = ev.quick_envelope(5000, 4, {**ans, "schedule": "Sürekli (7/24)"}, h_eff=0.1 * h_typ)
    assert low.calibrated and low.env["usage"] < 1.0 and "işletme katsayısı" in low.note
    assert ev.heat_loss(low.env).h_total * ev.usage_factor(low.env) == pytest.approx(0.1 * h_typ, rel=1e-6)
    ok = ev.quick_envelope(5000, 4, {**ans, "schedule": "Mesai saatleri"}, h_eff=0.6 * h_typ)
    assert ev.heat_loss(ok.env).h_total * ev.usage_factor(ok.env) == pytest.approx(0.6 * h_typ, rel=1e-6)
    # önlemlerin göreli etkisi işletme katsayısından bağımsız
    m = [{"type": "boiler", "eta_new": 0.95}]
    r1 = 1 - ev.annual_delivered(ev.apply_measures(office.env, m), 2000) / ev.annual_delivered(office.env, 2000)
    r2 = 1 - ev.annual_delivered(ev.apply_measures(home.env, m), 2000) / ev.annual_delivered(home.env, 2000)
    assert r1 == pytest.approx(r2)
