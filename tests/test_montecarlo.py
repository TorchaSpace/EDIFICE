"""Monte Carlo belirsizlik analizi: deterministik çekirdek finance.analyze ile aynı sonucu verir, olasılıklar mantıklı yönde değişir."""
from dataclasses import replace

import numpy as np
import pytest

from edifice.db import Store
from edifice.engine import montecarlo as mc
from edifice.engine.finance import analyze


@pytest.fixture()
def proj():
    st = Store(":memory:")
    return st.load_project(st.seed_demo())


def test_vectorised_core_matches_finance_analyze(proj):
    a = proj.assumptions
    rng = np.random.default_rng(1)
    for _ in range(50):
        capex, s0 = rng.uniform(1e5, 5e6), rng.uniform(1e4, 8e5)
        r, e, d = rng.uniform(0.01, 0.12), rng.uniform(0, 0.05), rng.uniform(0, 0.03)
        ref = analyze(capex, s0, replace(a, discount_rate=r, energy_escalation=e, savings_degradation=d))
        npv, pb = mc._npv_payback(np.array([s0]), np.array([capex]), np.array([r]), np.array([e]), np.array([d]), int(a.horizon_years))
        assert npv[0] == pytest.approx(ref.npv, rel=1e-9, abs=1e-6)
        assert pb[0] == pytest.approx(ref.simple_payback, rel=1e-9) if np.isfinite(ref.simple_payback) else np.isinf(pb[0])


def test_base_case_equals_typical_finance_and_is_deterministic(proj):
    codes = proj.applicable_codes()
    r1, r2 = mc.simulate(proj, codes), mc.simulate(proj, codes)
    assert r1.npv_base == pytest.approx(proj.finance(codes).npv, rel=1e-9)
    assert r1.prob_positive == r2.prob_positive and r1.npv_p50 == r2.npv_p50
    assert r1.npv_p10 <= r1.npv_p50 <= r1.npv_p90
    assert proj.finance(codes, "low").npv <= r1.npv_p10 and r1.npv_p90 <= proj.finance(codes, "high").npv * 1.5 + 1
    assert [t.swing for t in r1.tornado] == sorted((t.swing for t in r1.tornado), reverse=True)
    assert sum(r1.histogram[1]) == r1.n


def test_probability_moves_with_savings(proj):
    codes = proj.applicable_codes()
    base = mc.simulate(proj, codes).prob_positive
    rich = replace(proj, opportunities=[replace(o, saving_pct=min(0.8, o.saving_pct * 2), saving_low=min(0.8, o.saving_for("low") * 2),
                                                saving_high=min(0.85, o.saving_for("high") * 2)) for o in proj.opportunities]) \
        if hasattr(proj, "__dataclass_fields__") else None
    if rich is None:
        for o in proj.opportunities:
            o.saving_low, o.saving_pct, o.saving_high = min(0.8, o.saving_for("low") * 2), min(0.8, o.saving_pct * 2), min(0.85, o.saving_for("high") * 2)
        rich = proj
    assert mc.simulate(rich, codes).prob_positive > base


def test_empty_package_returns_none(proj):
    assert mc.simulate(proj, []) is None
