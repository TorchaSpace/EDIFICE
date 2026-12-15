"""Belirsizlik analizi (Monte Carlo): öneri paketinin NPV ve geri ödemesinin olasılık dağılımı.

Her çekilişte birlikte değişenler:
- her önlemin tasarruf oranı: üçgen dağılım (literatür alt sınırı, tipik, üst sınırı); önlemler birbirinden bağımsız (VARSAYIM),
- yatırım bedeli çarpanı: üçgen (CAPEX_LOW, 1, CAPEX_HIGH); maliyet aşımı daha olası olduğu için sağa çarpık (VARSAYIM),
- iskonto oranı: tekdüze, ayarlardaki değer ± DISCOUNT_SPAN (duyarlılık tablosuyla aynı ±2 puan),
- enerji fiyatı reel artışı: üçgen (0, ayar, 2 × ayar),
- yıllık tasarruf kaybı: üçgen (0, ayar, max(ayar, DEGRADATION_MAX)).
Paket hesabı run_scenario ile aynıdır (aynı enerji türündeki önlemler çarpımsal birleşir). Dağılım biçimleri ve aralıklar
resmî bir kaynaktan değil, sonucun ne kadar belirsiz olduğunu dürüstçe göstermek içindir (evidence.py'de "varsayım")."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import numpy as np

from ..models import UtilityType

N_DRAWS = 4000
CAPEX_LOW, CAPEX_HIGH = 0.85, 1.30
DISCOUNT_SPAN = 0.02
DEGRADATION_MAX = 0.03


@dataclass
class TornadoRow:
    name: str
    npv_low: float          # bu girdi P10 değerindeyken (diğerleri tipik)
    npv_high: float         # bu girdi P90 değerindeyken

    @property
    def swing(self) -> float:
        return abs(self.npv_high - self.npv_low)


@dataclass
class MCResult:
    n: int
    npv_p10: float
    npv_p50: float
    npv_p90: float
    prob_positive: float                   # NPV > 0 olasılığı (0-1)
    payback_p10: float                     # basit geri ödeme (yıl; dönmüyorsa inf)
    payback_p50: float
    payback_p90: float
    prob_payback_within: float             # analiz süresi içinde geri dönme olasılığı
    npv_base: float
    tornado: list[TornadoRow] = field(default_factory=list)
    histogram: tuple[list[float], list[int]] = ((), ())   # (kenarlar, sayılar)


def _tri(rng, lo, mode, hi, size):
    lo, mode, hi = float(lo), float(mode), float(hi)
    if hi - lo < 1e-12:
        return np.full(size, mode)
    mode = min(max(mode, lo), hi)
    return rng.triangular(lo, mode, hi, size)


def _npv_payback(saving0, capex, rate, esc, deg, n_years):
    """Vektörel: finance.analyze ile aynı nakit akışı (yıl t tasarrufu = S0·((1+e)(1-d))^(t-1))."""
    t = np.arange(1, n_years + 1)[None, :]
    g = ((1 + esc) * (1 - deg))[:, None] ** (t - 1)
    flows = saving0[:, None] * g
    npv = -capex + (flows / (1 + rate)[:, None] ** t).sum(axis=1)
    cum = -capex[:, None] + np.cumsum(flows, axis=1)
    prev = np.concatenate([-capex[:, None], cum[:, :-1]], axis=1)
    cross = (prev < 0) & (cum >= 0)
    first = np.where(cross.any(axis=1), cross.argmax(axis=1), -1)
    pb = np.full(len(capex), np.inf)
    ok = first >= 0
    i = first[ok]
    p, c = prev[ok, i], cum[ok, i]
    pb[ok] = i + (-p / np.where(c - p == 0, 1, c - p))
    pb[capex <= 0] = 0.0
    return npv, pb


def simulate(project, codes: list[str], n: int = N_DRAWS, seed: int | None = None) -> MCResult | None:
    sel = [o for o in project.opportunities if o.code in codes]
    if not sel:
        return None
    k, prices, a, b = project.kpis(), project.prices(), project.assumptions, project.building
    base = {UtilityType.ELECTRICITY: k.electricity_kwh, UtilityType.GAS: k.gas_kwh}
    if seed is None:                                            # aynı paket = aynı sonuç (ekranda titreşmesin)
        seed = int(hashlib.sha256(",".join(sorted(codes)).encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    capex0 = sum(o.capex_per_m2 for o in sel) * b.floor_area_m2
    n_years = int(a.horizon_years)

    ranges = {o.code: (o.saving_for("low"), o.saving_for("typ"), o.saving_for("high")) for o in sel}
    rate_rng = (max(-0.5, a.discount_rate - DISCOUNT_SPAN), a.discount_rate + DISCOUNT_SPAN)
    esc_rng = (0.0, a.energy_escalation, max(0.0, 2 * a.energy_escalation))
    deg_rng = (0.0, a.savings_degradation, max(a.savings_degradation, DEGRADATION_MAX))

    def package_saving(s: dict) -> np.ndarray:
        rem = {u: np.ones(len(next(iter(s.values())))) for u in base}
        for o in sel:
            rem[o.affects] = rem[o.affects] * (1 - s[o.code])
        return sum(base[u] * (1 - rem[u]) * prices.get(u, 0.0) for u in base)

    draws = {c: _tri(rng, *ranges[c], n) for c in ranges}
    capex = capex0 * _tri(rng, CAPEX_LOW, 1.0, CAPEX_HIGH, n)
    rate = rng.uniform(*rate_rng, n)
    esc = _tri(rng, *esc_rng, n)
    deg = _tri(rng, *deg_rng, n)
    npv, pb = _npv_payback(package_saving(draws), capex, rate, esc, deg, n_years)

    # Tornado: her girdi tek başına kendi P10/P90 değerinde, diğerleri tipik
    def one(**over):
        s = {c: np.array([over.get(c, ranges[c][1])]) for c in ranges}
        v, _ = _npv_payback(package_saving(s), np.array([capex0 * over.get("_capex", 1.0)]),
                            np.array([over.get("_rate", a.discount_rate)]), np.array([over.get("_esc", a.energy_escalation)]),
                            np.array([over.get("_deg", a.savings_degradation)]), n_years)
        return float(v[0])
    q = lambda x: (float(np.percentile(x, 10)), float(np.percentile(x, 90)))
    rows = []
    for o in sel:
        lo, hi = q(draws[o.code])
        rows.append(TornadoRow(f"Tasarruf: {o.name}", one(**{o.code: lo}), one(**{o.code: hi})))
    lo, hi = q(capex / capex0)
    rows.append(TornadoRow("Yatırım bedeli", one(_capex=hi), one(_capex=lo)))
    lo, hi = q(rate)
    rows.append(TornadoRow("İskonto oranı", one(_rate=hi), one(_rate=lo)))
    lo, hi = q(esc)
    rows.append(TornadoRow("Enerji fiyatı artışı", one(_esc=lo), one(_esc=hi)))
    lo, hi = q(deg)
    rows.append(TornadoRow("Tasarruf kaybı", one(_deg=hi), one(_deg=lo)))
    rows.sort(key=lambda r: -r.swing)

    cnt, edges = np.histogram(npv, bins=24)
    fin_pb = pb[np.isfinite(pb)]
    pq = lambda p: float(np.percentile(pb, p, method="inverted_cdf")) if len(fin_pb) else float("inf")
    return MCResult(n=n, npv_p10=float(np.percentile(npv, 10)), npv_p50=float(np.percentile(npv, 50)),
                    npv_p90=float(np.percentile(npv, 90)), prob_positive=float((npv > 0).mean()),
                    payback_p10=pq(10), payback_p50=pq(50), payback_p90=pq(90),
                    prob_payback_within=float(np.isfinite(pb).mean()), npv_base=one(),
                    tornado=rows, histogram=([float(e) for e in edges], [int(c) for c in cnt]))
