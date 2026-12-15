"""Hava dışı basamak tespiti: yapay seride bilinen basamaklar doğru ay ve büyüklükte bulunur; basamaksız seride alarm yok."""
import math

import numpy as np

from edifice.engine.changepoint import detect_step, detect_steps


def _series(steps=(), noise=0.02, years=(2020, 2021, 2022, 2023, 2024), seed=3):
    rng = np.random.default_rng(seed)
    out, level = [], 100_000.0
    for y in years:
        for m in range(1, 13):
            hdd = max(0.0, 300 * math.cos((m - 1) / 12 * 2 * math.pi)) + rng.uniform(0, 20)
            mult = 1.0
            for (sy, sm, pct) in steps:
                if (y, m) >= (sy, sm):
                    mult *= 1 + pct
            v = (level * mult + 120 * hdd) * (1 + rng.normal(0, noise))
            out.append((y, m, v, hdd, 0.0))
    return out


def test_single_step_found_at_right_month_and_size():
    st = detect_step(_series([(2022, 4, 0.15)]))
    assert st is not None and (st.year, st.month) == (2022, 4)
    assert abs(st.pct - 0.15) < 0.04 and st.r2_after > st.r2_before


def test_two_steps_and_negative_step():
    sts = detect_steps(_series([(2021, 3, 0.25), (2023, 6, -0.10)]))
    assert [(s.year, s.month) for s in sts] == [(2021, 3), (2023, 6)]
    assert sts[0].pct > 0.18 and -0.15 < sts[1].pct < -0.05


def test_no_false_alarm_without_step():
    for seed in range(10):
        assert detect_steps(_series(seed=seed)) == []


def test_short_series_returns_nothing():
    assert detect_steps(_series(years=(2024,))) == []
