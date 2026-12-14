"""Bütçeye göre en yüksek net bugünkü değeri (NPV) veren öneri paketini seçer."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

from ..models import Opportunity
from .finance import FinanceResult, analyze
from .opportunities import run_scenario

BRUTE_FORCE_LIMIT = 14


def best_package(opps: list[Opportunity], building, kpis, prices, a, budget: float
                 ) -> tuple[list[str], FinanceResult | None]:
    """-> (seçilen öneri kodları, finans sonucu). Bütçeye hiçbiri sığmazsa ([], None)."""
    area = building.floor_area_m2

    def evaluate(subset: tuple[Opportunity, ...]):
        scen = run_scenario(list(subset), building, kpis, prices, a)
        return analyze(scen.capex, scen.annual_saving, a)

    candidates = [o for o in opps if o.capex_per_m2 * area <= budget + 1e-6]
    best_codes: list[str] = []
    best: FinanceResult | None = None
    if len(candidates) <= BRUTE_FORCE_LIMIT:
        for size in range(1, len(candidates) + 1):
            for subset in combinations(candidates, size):
                if sum(o.capex_per_m2 for o in subset) * area > budget + 1e-6:
                    continue
                fin = evaluate(subset)
                if best is None or fin.npv > best.npv + 1e-6 or (abs(fin.npv - best.npv) <= 1e-6 and fin.capex < best.capex):
                    best, best_codes = fin, [o.code for o in subset]
    else:  # çok büyük katalog: NPV/CAPEX oranına göre açgözlü seçim
        chosen: list[Opportunity] = []
        spent = 0.0
        ranked = sorted(candidates, key=lambda o: -evaluate((o,)).npv / max(o.capex_per_m2 * area, 1))
        for o in ranked:
            cost = o.capex_per_m2 * area
            if spent + cost <= budget:
                trial = (*chosen, o)
                if best is None or evaluate(trial).npv > best.npv:
                    chosen.append(o)
                    spent += cost
                    best = evaluate(tuple(chosen))
        best_codes = [o.code for o in chosen]
    if best is not None and best.npv <= 0:
        return [], None   # NPV'si pozitif olmayan paket önerilmez
    return best_codes, best


@dataclass
class PackagePoint:
    codes: list[str]
    capex: float
    npv: float
    energy_saved_kwh: float
    carbon_saved_kg: float
    water_saved_m3: float
    pareto: bool = False


def _dominates(p: "PackagePoint", q: "PackagePoint") -> bool:
    """p, q'yu baskılar: hiçbir amaçta kötü değil, en az birinde daha iyi (NPV, enerji, karbon, su büyük; CAPEX küçük iyi)."""
    a = (p.npv, p.energy_saved_kwh, p.carbon_saved_kg, p.water_saved_m3, -p.capex)
    b = (q.npv, q.energy_saved_kwh, q.carbon_saved_kg, q.water_saved_m3, -q.capex)
    return all(x >= y - 1e-9 for x, y in zip(a, b)) and any(x > y + 1e-9 for x, y in zip(a, b))


def pareto_packages(opps: list[Opportunity], building, kpis, prices, a, budget: float | None = None,
                    limit: int = BRUTE_FORCE_LIMIT) -> list[PackagePoint]:
    """Çok amaçlı optimizasyon (enerji, karbon, su, finans): bütçeye sığan TÜM paketler kaba kuvvetle değerlendirilir ve
    baskılanmayanlar (Pareto cephesi) işaretlenir. Birleşik etki run_scenario ile (aynı kalemde çarpımsal) hesaplanır.
    Katalog > limit ise yalnız tek önlemler + tam paket döner (kombinatoryal patlama; ileride pymoo NSGA-II ile)."""
    area = building.floor_area_m2
    cands = [o for o in opps if budget is None or o.capex_per_m2 * area <= budget + 1e-6]
    if len(cands) <= limit:
        subsets = [s for r in range(1, len(cands) + 1) for s in combinations(cands, r)]
    else:
        subsets = [(o,) for o in cands] + [tuple(cands)]
    pts = []
    for s in subsets:
        capex = sum(o.capex_per_m2 for o in s) * area
        if budget is not None and capex > budget + 1e-6:
            continue
        scen = run_scenario(list(s), building, kpis, prices, a)
        fin = analyze(scen.capex, scen.annual_saving, a)
        pts.append(PackagePoint([o.code for o in s], scen.capex, fin.npv,
                                kpis.total_energy_kwh - scen.target.total_energy_kwh,
                                kpis.carbon_kg - scen.target.carbon_kg,
                                kpis.water_m3 - scen.target.water_m3))
    for p in pts:
        p.pareto = not any(_dominates(q, p) for q in pts if q is not p)
    return pts


def weighted_best(points: list[PackagePoint], weights: dict[str, float]) -> PackagePoint | None:
    """Pareto cephesinden, her amacı cephe içinde 0-1'e ölçekleyip ağırlıklı toplamı en yüksek olanı seçer.
    weights anahtarları: npv, energy, carbon, water (kullanıcı tercihi; varsayılan ağırlık yoktur)."""
    front = [p for p in points if p.pareto]
    if not front:
        return None
    attrs = {"npv": "npv", "energy": "energy_saved_kwh", "carbon": "carbon_saved_kg", "water": "water_saved_m3"}

    def norm(p, k):
        vals = [getattr(q, attrs[k]) for q in front]
        lo, hi = min(vals), max(vals)
        return (getattr(p, attrs[k]) - lo) / (hi - lo) if hi > lo else 0.0
    return max(front, key=lambda p: sum(w * norm(p, k) for k, w in weights.items() if k in attrs))
