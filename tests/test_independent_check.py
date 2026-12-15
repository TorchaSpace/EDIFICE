"""Bağımsız sınama: motorun sonuçları, motor kodu KULLANILMADAN başka yöntemle yeniden hesaplanır ve karşılaştırılır.

Her test, aynı sonucu farklı bir yoldan (kapalı form, polinom kökü, kaba kuvvet, pandas, statistics) bulur:
  - Finans: NPV büyüyen anüite kapalı formu, IRR polinom kökleri (numpy.roots), geri ödeme logaritmik kapalı form
  - Küresel maliyet: elle çözülmüş örnek
  - U-değeri ve ısı kaybı: elle çözülmüş EN ISO 6946 örneği
  - Derece-gün: sabit sıcaklıkla analitik değer
  - Hava regresyonu (b, c ≥ 0): tüm alt kümeleri deneyen kaba kuvvet NNLS
  - Hata ölçütleri: pandas ile ayrı hesap
  - Enerji sınıfı ve yüzdelik: sınır değerleri, statistics.NormalDist
  - KPI: pandas groupby
  - M&V: bilinen tasarrufun geri kazanılması
"""
from __future__ import annotations

import itertools
import math
import random
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

from edifice.engine import envelope, finance, rating, stats, weather_norm
from edifice.engine.kpi import compute_kpis
from edifice.models import Assumptions, Building, UtilityReading, UtilityType
from edifice import weather

RNG = random.Random(20261215)


# ------------------------------------------------------------------ finans

def _ref_npv(capex, s, r, g, n):
    """Büyüyen anüite: Σ_{t=1..n} s·(1+g)^(t-1)/(1+r)^t."""
    if abs(r - g) < 1e-12:
        return -capex + s * n / (1 + r)
    return -capex + s / (r - g) * (1 - ((1 + g) / (1 + r)) ** n)


def _ref_irr(flows):
    """Σ f_t·x^t = 0, x = 1/(1+irr): polinom kökleri; gerçek, pozitif kökten irr."""
    roots = np.roots(list(reversed(flows)))
    irrs = [1 / x.real - 1 for x in roots if abs(x.imag) < 1e-9 and x.real > 0]
    irrs = [i for i in irrs if -0.95 < i < 10]
    return irrs


def _ref_payback(capex, s, g, n):
    """Σ_{t=1..k} s·q^(t-1) = capex çözümü (q=1+g), yıl içinde doğrusal ara değer."""
    run = 0.0
    for t in range(1, n + 1):
        f = s * (1 + g) ** (t - 1)
        if run + f >= capex:
            return (t - 1) + (capex - run) / f
        run += f
    return math.inf


@pytest.mark.parametrize("i", range(300))
def test_finance_matches_closed_form(i):
    a = Assumptions()
    a.discount_rate = RNG.uniform(0.0, 0.15)
    a.energy_escalation = RNG.uniform(-0.02, 0.06)
    a.savings_degradation = RNG.uniform(0.0, 0.02)
    a.horizon_years = RNG.choice([10, 15, 20, 30])
    capex = RNG.uniform(1e4, 5e6)
    s = capex / RNG.uniform(1.5, 40)
    r = finance.analyze(capex, s, a)
    g = (1 + a.energy_escalation) * (1 - a.savings_degradation) - 1
    n = a.horizon_years
    assert r.npv == pytest.approx(_ref_npv(capex, s, a.discount_rate, g, n), rel=1e-9, abs=1e-6)
    ref_pb = _ref_payback(capex, s, g, n)
    if math.isinf(ref_pb):
        assert math.isinf(r.simple_payback)
    else:
        assert r.simple_payback == pytest.approx(ref_pb, rel=1e-9)
    irrs = _ref_irr(r.cash_flows)
    if r.irr is None:
        assert sum(r.cash_flows) <= 0 or not irrs
    else:
        # Tek işaret değişimi -> Descartes: tek pozitif gerçek kök
        assert len(irrs) == 1
        assert r.irr == pytest.approx(irrs[0], abs=1e-7)
        flows = r.cash_flows
        assert abs(sum(f / (1 + r.irr) ** t for t, f in enumerate(flows))) < 1e-4 * capex
    # NPV işareti ile IRR ≶ iskonto tutarlı olmalı
    if r.irr is not None:
        assert (r.npv > 0) == (r.irr > a.discount_rate) or abs(r.npv) < 1e-6 * capex


def test_global_cost_hand_example():
    a = Assumptions()
    a.discount_rate, a.energy_escalation, a.horizon_years = 0.05, 0.0, 20
    gc = finance.global_cost(100_000, 10_000, a, component_life=15)
    running = 10_000 * (1 - 1.05 ** -20) / 0.05                  # 124.622,10
    repl = 100_000 / 1.05 ** 15                                  # 48.101,71
    residual = 100_000 * (10 / 15) / 1.05 ** 20                  # 15 yıl ömür, 15. yılda yenilendi, 5 yıl kullanıldı
    assert gc.running == pytest.approx(running, rel=1e-12)
    assert gc.replacements == pytest.approx(repl, rel=1e-12)
    assert gc.residual == pytest.approx(residual, rel=1e-12)
    assert gc.total == pytest.approx(100_000 + running + repl - residual, rel=1e-12)


# ------------------------------------------------------------------ fizik

def test_u_value_hand_example():
    # 2 cm sıva (0,87) + 19 cm tuğla (0,45) + 2 cm sıva, yatay akış: Rsi 0,13 Rse 0,04
    r = 0.13 + 0.04 + 0.02 / 0.87 * 2 + 0.19 / 0.45
    u = envelope.u_value({"layers": [[0.02, 0.87], [0.19, 0.45], [0.02, 0.87]], "kind": "wall"})
    assert u == pytest.approx(1 / r, rel=1e-12)
    assert u == pytest.approx(1.5671, abs=1e-3)
    # Çatı yukarı akış Rsi 0,10
    u_roof = envelope.u_value({"layers": [[0.10, 0.035]], "kind": "roof"})
    assert u_roof == pytest.approx(1 / (0.10 + 0.04 + 0.10 / 0.035), rel=1e-12)


def test_heat_loss_and_monthly_need_hand_example():
    env = {"elements": [{"kind": "wall", "area": 400, "u": 1.5}, {"kind": "window", "area": 100, "u": 2.8},
                        {"kind": "roof", "area": 300, "u": 0.4}],
           "thermal_bridge_du": 0.05, "ach": 0.6, "volume_m3": 3000, "eta": 0.85}
    hl = envelope.heat_loss(env)
    h_tr = 400 * 1.5 + 100 * 2.8 + 300 * 0.4 + 0.05 * (400 + 300)   # ısı köprüsü pencere hariç opak alana
    h_ve = 1.204 * 1005 / 3600 * 0.6 * 3000
    assert hl.h_tr == pytest.approx(h_tr)
    assert hl.h_ve == pytest.approx(h_ve)
    need = envelope.monthly_need_kwh(hl.h_total, {(2025, 1): 400.0})
    assert need[(2025, 1)] == pytest.approx((h_tr + h_ve) * 400 * 24 / 1000)
    # Ters model: eğim (kWh/HDD) -> H = eğim·η·1000/24 ; ileri modelle gidiş-dönüş
    slope = (h_tr + h_ve) * 24 / 1000 / 0.85
    assert envelope.effective_hlc_from_slope(slope, 0.85) == pytest.approx(h_tr + h_ve)


def test_degree_days_analytic():
    from datetime import date, timedelta
    d0 = date(2025, 1, 1)
    daily = [(d0 + timedelta(days=i), 5.0) for i in range(31)]
    daily += [(date(2025, 7, 1) + timedelta(days=i), 27.0) for i in range(31)]
    dd = weather.monthly_degree_days(daily)
    assert dd[(2025, 1)] == pytest.approx(((weather.HDD_BASE_C - 5) * 31, 0.0, 31))
    assert dd[(2025, 7)] == pytest.approx((0.0, (27 - weather.CDD_BASE_C) * 31, 31))


# ------------------------------------------------------------------ regresyon

def _ref_nnls(y, h, c):
    """b, c ≥ 0 kısıtlı en küçük kareler: tüm etkin küme alt kümeleri denenir, en küçük SSE'li uygun çözüm."""
    best = None
    for cols in ([0], [0, 1], [0, 2], [0, 1, 2]):
        X = np.column_stack([[np.ones_like(y), h, c][i] for i in cols])
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        if any(b < -1e-12 for i, b in zip(cols, beta) if i > 0):
            continue
        full = [0.0, 0.0, 0.0]
        for i, b in zip(cols, beta):
            full[i] = float(b)
        sse = float(((y - (full[0] + full[1] * h + full[2] * c)) ** 2).sum())
        if best is None or sse < best[1] - 1e-9:
            best = (full, sse)
    return best


@pytest.mark.parametrize("i", range(200))
def test_weather_fit_is_true_nnls(i):
    rs = np.random.default_rng(i)
    n = int(rs.integers(12, 37))
    h = rs.uniform(0, 500, n)
    c = rs.uniform(0, 150, n) * (rs.random(n) < 0.5)
    b_true, c_true = rs.uniform(-30, 60), rs.uniform(-80, 120)       # negatif gerçek eğimler de denenir
    y = 5000 + b_true * h + c_true * c + rs.normal(0, rs.uniform(10, 3000), n)
    (a, b, cc), _ = weather_norm._fit(y, h, c)
    ref, ref_sse = _ref_nnls(y, h, c)
    sse = float(((y - (a + b * h + cc * c)) ** 2).sum())
    assert b >= 0 and cc >= 0
    assert sse == pytest.approx(ref_sse, rel=1e-9, abs=1e-6), f"motor {a, b, cc} ref {ref}"


# ------------------------------------------------------------------ hata ölçütleri

@pytest.mark.parametrize("p", [0, 1, 3])
def test_error_stats_against_pandas(p):
    rs = np.random.default_rng(p)
    y = pd.Series(rs.uniform(100, 1000, 24))
    f = y * rs.normal(1, 0.1, 24)
    e = stats.error_stats(y.tolist(), f.tolist(), p=p)
    res = y - f
    dof = len(y) - p
    assert e.cv_rmse == pytest.approx(math.sqrt((res ** 2).sum() / dof) / y.mean())
    assert e.nmbe == pytest.approx(res.sum() / (dof * y.mean()))
    assert e.mape == pytest.approx((res.abs() / y).mean())
    assert e.r2 == pytest.approx(1 - (res ** 2).sum() / ((y - y.mean()) ** 2).sum())


# ------------------------------------------------------------------ sınıf

@pytest.mark.parametrize("ep,cls", [(0, "A"), (39.999, "A"), (40, "B"), (79.99, "B"), (80, "C"), (99.99, "C"),
                                    (100, "D"), (119.99, "D"), (120, "E"), (139.99, "E"), (140, "F"),
                                    (174.99, "F"), (175, "G"), (900, "G")])
def test_energy_class_boundaries_cevre_table(ep, cls):
    # ÇŞİDB tablosu: A 0-39, B 40-79, C 80-99, D 100-119, E 120-139, F 140-174, G 175+ (referans = 100)
    assert rating.energy_class(ep * 1.5, 150.0) == cls


def test_percentile_is_lognormal_cdf():
    nd = NormalDist(0, rating.LOG_SIGMA)
    for eui in (50, 100, 150, 220, 400):
        assert rating.percentile_worse_than(eui, 150) == pytest.approx(100 * nd.cdf(math.log(eui / 150)))


# ------------------------------------------------------------------ KPI

def test_kpis_against_pandas():
    rs = np.random.default_rng(7)
    rows = []
    for y in (2024, 2025):
        for m in range(1, 13):
            for u, scale in ((UtilityType.ELECTRICITY, 30000), (UtilityType.GAS, 50000), (UtilityType.WATER, 300)):
                q = float(rs.uniform(0.5, 1.5) * scale)
                rows.append(UtilityReading(u, y, m, q, q * float(rs.uniform(1, 4))))
    b = Building("T", "", "Ofis", 4321.0, 2000, 5, 200)
    a = Assumptions()
    k = compute_kpis(b, rows, a)
    df = pd.DataFrame([{"u": r.utility, "y": r.year, "q": r.consumption, "c": r.cost} for r in rows])
    d = df[df.y == 2025].groupby("u")[["q", "c"]].sum()
    e, g, w = d.loc[UtilityType.ELECTRICITY], d.loc[UtilityType.GAS], d.loc[UtilityType.WATER]
    ef = a.emission_factor_kg_per_kwh
    assert k.eui_kwh_m2 == pytest.approx((e.q + g.q) / 4321.0)
    assert k.carbon_kg == pytest.approx(e.q * ef[UtilityType.ELECTRICITY] + g.q * ef[UtilityType.GAS])
    assert k.water_m3 == pytest.approx(w.q)
    assert k.total_cost == pytest.approx(e.c + g.c + w.c)


# ------------------------------------------------------------------ M&V

def test_fsu_formula():
    # t·1,26·CV·sqrt((n/m)(1+2/n))/F, elle: 1,645·1,26·0,10·sqrt(1·(1+2/12))/0,15
    v = stats.fractional_savings_uncertainty(0.10, 12, 12, 0.15)
    assert v == pytest.approx(1.645 * 1.26 * 0.10 * math.sqrt(1 + 2 / 12) / 0.15)


# ------------------------------------------------------------------ hava normalizasyonu ve M&V uçtan uca

def test_normal_year_uses_exactly_last_n_years():
    # Her yılın Ocak HDD'si = yıl numarası; normal yıl = son NORMAL_YEARS yılın (dahil) ortalaması
    dd = {(y, m): (float(y), 0.0, 31) for y in range(2000, 2026) for m in range(1, 13)}
    n = weather.NORMAL_YEARS
    nm = weather_norm.normal_year(dd, 2025)
    assert nm[1][0] == pytest.approx(sum(range(2025 - n + 1, 2026)) / n)


def test_normalization_is_identity_when_weather_is_normal():
    """Her yıl aynı hava -> normal yıl = gerçekleşen -> düzeltme tüketimi değiştirmemeli."""
    from edifice.service import Project
    p = Project.mock()
    hdd = [420, 360, 260, 120, 30, 0, 0, 0, 10, 110, 250, 380]
    cdd = [0, 0, 0, 0, 10, 60, 140, 130, 40, 0, 0, 0]
    dd = {(y, m): (float(hdd[m - 1]), float(cdd[m - 1]), 30) for y in range(2010, 2031) for m in range(1, 13)}
    wn = weather_norm.normalize(p, dd)
    assert wn is not None
    for un in wn.by_utility.values():
        for y, v in un.raw.items():
            assert un.normalized[y] == pytest.approx(v, rel=1e-9)


def test_mv_recovers_known_saving_independently():
    """Gaz = 8000 + 650·HDD (gürültüsüz), projeden sonra %20 düşüş -> ölçülen tasarruf tam %20, belirsizlik ≈ 0."""
    from edifice.engine.mv import measure
    from edifice.service import Project
    p = Project.mock()
    p.readings = [r for r in p.readings if r.utility != UtilityType.GAS]
    rs = np.random.default_rng(3)
    dd = {}
    for y in (2023, 2024, 2025):
        for m in range(1, 13):
            h = float(rs.uniform(0, 500)) if m in (1, 2, 3, 4, 10, 11, 12) else 0.0
            dd[(y, m)] = (h, 0.0, 30)
            q = 8000 + 650 * h
            if (y, m) >= (2025, 1):
                q *= 0.8
            p.readings.append(UtilityReading(UtilityType.GAS, y, m, q, q))
    r = measure(p, dd, {"BOILER": (2025, 1)})[0]
    assert r.ok and r.model_ok
    expected = sum(8000 + 650 * dd[(2025, m)][0] for m in range(1, 13)) * 0.2
    assert r.saved_kwh == pytest.approx(expected, rel=1e-6)
    assert r.saved_pct == pytest.approx(0.2, abs=1e-9)
    assert r.uncertainty_kwh == pytest.approx(0.0, abs=1e-3)
