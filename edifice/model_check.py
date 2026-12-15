"""Model doğrulama: uygulamanın tahminleri GERÇEK veride ne kadar tutuyor? (UI'dan bağımsız)

İki bağımsız soru:
  1) Zaman içinde (tek bina): hava modeli (aylık tüketim = a + b·HDD + c·CDD) eski yıllarla kurulur, hiç görmediği sonraki
     yıllarda sınanır. Yıllar: eğitim = ilk yıllar, doğrulama = sondan bir önceki, test = son yıl (2 yıl varsa doğrulama yok).
     Bu, hava düzeltmesi, M&V baz modeli ve iklim öngörüsünün güvenilirliğini sayıyla verir.
  2) Binalar arasında (portföy): bir binanın EUI'si, onu hiç görmeden diğer binalardan ne kadar iyi tahmin edilir?
     Birini-dışarıda-bırak ile (a) portföyün kendi medyanı (kullanım tipine göre) ve (b) uygulamadaki genel kıyas değeri
     karşılaştırılır. Böylece "kendi binalarımızdan öğrenmek kıyas tablosundan iyi mi?" sorusu cevaplanır.

Eşikler M&V ile aynıdır (`engine/mv.py`: aylık CV(RMSE) ≤ %15, |NMBE| ≤ %5; ASHRAE aktarımı, Guideline 14 metni okunmadı)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .dataset_split import MedianEUIBaseline, Sample
from .engine.mv import CVRMSE_LIMIT, NMBE_LIMIT
from .engine.stats import ErrorStats, error_stats
from .engine.weather_norm import _fit
from .models import UtilityType

MIN_MONTHS_PER_YEAR = 10     # bir yılın kümeye girmesi için hava verisi + tüketimi olan ay sayısı
UTIL_LABEL = {UtilityType.GAS: "Doğalgaz", UtilityType.ELECTRICITY: "Elektrik"}


@dataclass
class SplitScore:
    name: str                       # Eğitim | Doğrulama | Test
    years: list[int]
    stats: ErrorStats | None
    passed: bool | None = None
    actual: float = 0.0             # dönem toplamı (ölçülen)
    predicted: float = 0.0


@dataclass
class TemporalResult:
    utility: UtilityType
    ok: bool
    note: str = ""
    coef: tuple = ()                # (a, b, c)
    r2: float = 0.0
    step: object = None             # en son basamak (engine.changepoint.Step) | None
    steps: list = field(default_factory=list)
    scores: list[SplitScore] = field(default_factory=list)


def _points(project, dd: dict, u: UtilityType) -> dict[int, list[tuple]]:
    by: dict[int, list[tuple]] = {}
    for y in sorted({r.year for r in project.readings}):
        vals = project.monthly(y, u)
        for m, v in enumerate(vals, start=1):
            w = dd.get((y, m))
            if v > 0 and w is not None and w[2] >= 27:
                by.setdefault(y, []).append((m, v, w[0], w[1]))
    return {y: p for y, p in by.items() if len(p) >= MIN_MONTHS_PER_YEAR}


def temporal(project, dd: dict) -> list[TemporalResult]:
    out = []
    for u in (UtilityType.GAS, UtilityType.ELECTRICITY):
        pts = _points(project, dd or {}, u)
        years = sorted(pts)
        if len(years) < 2:
            out.append(TemporalResult(u, False, f"En az 2 yıl (her biri ≥{MIN_MONTHS_PER_YEAR} ay tüketim + hava verisi) gerekir; "
                                               f"{len(years)} yıl var." + ("" if dd else " Hava verisi yok (bina konumu gerekir).")))
            continue
        if len(years) == 2:
            groups = [("Eğitim", years[:1]), ("Test", years[1:])]
        else:
            groups = [("Eğitim", years[:-2]), ("Doğrulama", [years[-2]]), ("Test", [years[-1]])]
        tr = [p for y in groups[0][1] for p in pts[y]]
        y_ = np.array([p[1] for p in tr])
        (a, b, c), r2 = _fit(y_, np.array([p[2] for p in tr]), np.array([p[3] for p in tr]))
        res = TemporalResult(u, True, coef=(a, b, c), r2=r2)
        for name, ys in groups:
            ps = [p for y in ys for p in pts[y]]
            meas = [p[1] for p in ps]
            pred = [a + b * p[2] + c * p[3] for p in ps]
            st = error_stats(meas, pred, p=2 if name == "Eğitim" else 0)
            passed = st.cv_rmse <= CVRMSE_LIMIT and abs(st.nmbe) <= NMBE_LIMIT
            res.scores.append(SplitScore(name, ys, st, passed, sum(meas), sum(pred)))
        test = res.scores[-1]
        if r2 < 0.3:
            res.note = f"Tüketim havaya zayıf bağlı (R² {r2:.2f}); fark hava dışı nedenlerden (kullanım, işletme, yeni yük)."
        elif test.passed:
            res.note = "Model hiç görmediği son yılda ölçütü sağladı: hava düzeltmesi ve M&V baz modeli bu bina için güvenilir."
        elif abs(test.stats.nmbe) <= NMBE_LIMIT:
            res.note = "Yıllık toplam tuttu ama aylık dağılım ölçütü aşıyor: yıllık karşılaştırma güvenilir, aylık sapmalar yorumlanmamalı."
        else:
            res.note = (f"Son yılda model {'altında' if test.stats.nmbe > 0 else 'üstünde'} kaldı (NMBE {test.stats.nmbe:+.0%}): "
                        "tüketimde hava dışı bir değişim var (yeni bina/yük, işletme değişikliği ya da tasarruf).")
        from .engine.changepoint import F_MIN_BY_UTILITY, detect_steps
        allp = [(y, p[0], p[1], p[2], p[3]) for y in years for p in pts[y]]
        res.steps = detect_steps(allp, f_min=F_MIN_BY_UTILITY.get(u.name, 12.0))
        res.step = res.steps[-1] if res.steps else None
        if res.steps:
            parts = ", ".join(f"{st_.month:02d}.{st_.year} itibarıyla {'+' if st_.pct > 0 else '−'}%{abs(st_.pct) * 100:.0f}" for st_ in res.steps)
            res.note += (f" Hava dışı kalıcı değişim: {parts} (basamaklarla model R² {res.steps[0].r2_before:.2f} → "
                         f"{max(st_.r2_after for st_ in res.steps):.2f}). Neden olabilir: yeni bina/yük, işletme değişikliği, sayaç değişimi ya da tasarruf projesi.")
            if u == UtilityType.GAS:
                res.note += " (Doğalgazda tespit düşük güvenlidir: aylık gaz dalgalı, 2-3 yılda %30'dan küçük değişimler güvenilir görülemez.)"
        out.append(res)
    return out


@dataclass
class LooRow:
    name: str
    use_type: str
    eui: float
    pred_portfolio: float
    pred_benchmark: float

    @property
    def err_portfolio(self) -> float:
        return self.pred_portfolio / self.eui - 1 if self.eui else 0.0

    @property
    def err_benchmark(self) -> float:
        return self.pred_benchmark / self.eui - 1 if self.eui else 0.0


@dataclass
class PortfolioResult:
    ok: bool
    note: str
    rows: list[LooRow] = field(default_factory=list)
    mape_portfolio: float | None = None
    mape_benchmark: float | None = None


def portfolio_loo(projects: list, min_buildings: int = 3) -> PortfolioResult:
    """projects: Project listesi. Elektrik ya da gaz verisi eksik binalar da girer ama not edilir (EUI eksik olur)."""
    samples, bench, names = [], {}, {}
    for i, p in enumerate(projects):
        if p.building.floor_area_m2 <= 0:                     # alanı 0 olan bina EUI hesaplatmaz (sıfıra bölme), atlanır
            continue
        try:
            k = p.kpis()
        except (ValueError, ZeroDivisionError):
            continue
        if k.eui_kwh_m2 <= 0:
            continue
        sid = str(i)
        samples.append(Sample(sid, p.building.use_type, k.eui_kwh_m2))
        bench[sid] = p.assumptions.benchmark_for(p.building.use_type)
        names[sid] = p.building.name
    if len(samples) < min_buildings:
        return PortfolioResult(False, f"Binalar arası doğrulama için en az {min_buildings} bina gerekir ({len(samples)} var).")
    rows = []
    for s in samples:
        others = [t for t in samples if t.building_id != s.building_id]
        pred = MedianEUIBaseline().fit(others).predict(s)
        rows.append(LooRow(names[s.building_id], s.use_type, s.eui_measured, pred, bench[s.building_id]))
    mp = sum(abs(r.err_portfolio) for r in rows) / len(rows)
    mb = sum(abs(r.err_benchmark) for r in rows) / len(rows)
    better = "portföyün kendi medyanı" if mp < mb else "genel kıyas değeri"
    note = (f"Her bina, onu hiç görmeyen modelle tahmin edildi. Ortalama mutlak hata: portföy medyanı %{mp * 100:.0f}, "
            f"genel kıyas %{mb * 100:.0f}. Bu portföyde {better} daha iyi tahmin ediyor.")
    return PortfolioResult(True, note, rows, mp, mb)
