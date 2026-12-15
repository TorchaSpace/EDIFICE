"""Kilitli tahmin takibi (ileriye dönük doğrulama): uygulama gelecek ayların tüketimini, gerçek fatura gelmeden ÖNCE
kaydeder ve bir daha değiştirmez; fatura gelince tahmin-gerçekleşen karşılaştırılır. Model o veriyi hiç görmediği için
en güçlü doğrulama budur.

Tahmin: son 24 ayın aylık hava modeli (a + b·HDD + c·CDD, weather_norm._fit), normal yıl havası (son 10 yıl) ile;
±%95 aralık = 1,96 × model artık hatası (hava belirsizliği dahil DEĞİL). Ay sonu havası biliniyorsa ikinci bir
"gerçek havayla" tahmin de verilir: fark modelden mi havadan mı, ayrılır."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date

import numpy as np

from ..models import UtilityType
from .weather_norm import _fit, normal_year

HORIZON = 3            # kaç ay ileri tahmin kilitlenir
FIT_MONTHS = 24        # modelin kurulduğu son ay sayısı
MIN_FIT = 12
R2_MIN = 0.3


@dataclass
class Forecast:
    utility: UtilityType
    year: int
    month: int
    predicted: float
    lo: float
    hi: float
    created: str            # ISO tarih
    model: str              # "a|b|c|r2|n"
    digest: str = ""

    def key(self):
        return (self.utility.value, self.year, self.month)


@dataclass
class Check:
    f: Forecast
    actual: float
    err: float                       # (tahmin − gerçek) / gerçek
    inside: bool
    weather_pred: float | None       # aynı model, ayın gerçek havasıyla


def _next_months(y: int, m: int, n: int):
    for _ in range(n):
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        yield y, m


def _series(project, u: UtilityType) -> dict[tuple[int, int], float]:
    out = {}
    for r in project.readings:
        if r.utility == u and r.consumption > 0:
            out[(r.year, r.month)] = out.get((r.year, r.month), 0.0) + r.consumption
    return out


def make(project, dd: dict, today: date | None = None) -> list[Forecast]:
    """Son okunan aydan sonraki HORIZON ay için tahmin üretir (kaydetmez)."""
    today = today or date.today()
    out = []
    for u in (UtilityType.GAS, UtilityType.ELECTRICITY):
        s = _series(project, u)
        if not s:
            continue
        last = max(s)
        pts = [(k, v) for k, v in sorted(s.items()) if k in dd and dd[k][2] >= 27][-FIT_MONTHS:]
        if len(pts) < MIN_FIT:
            continue
        y = np.array([v for _, v in pts])
        h = np.array([dd[k][0] for k, _ in pts])
        c = np.array([dd[k][1] for k, _ in pts])
        (a, b, cc), r2 = _fit(y, h, c)
        if r2 < R2_MIN:
            continue
        res = y - (a + b * h + cc * c)
        sd = float(np.sqrt((res ** 2).sum() / max(1, len(y) - 2)))
        norm = normal_year(dd, last[0])
        for ny, nm in _next_months(*last, HORIZON):
            if nm not in norm:
                continue
            hn, cn = norm[nm]
            p = max(0.0, a + b * hn + cc * cn)
            f = Forecast(u, ny, nm, p, max(0.0, p - 1.96 * sd), p + 1.96 * sd, today.isoformat(),
                         f"{a:.6g}|{b:.6g}|{cc:.6g}|{r2:.3f}|{len(y)}")
            f.digest = hashlib.sha256(f"{f.key()}|{f.predicted:.6f}|{f.lo:.6f}|{f.hi:.6f}|{f.created}|{f.model}".encode()).hexdigest()[:16]
            out.append(f)
    return out


def check(forecasts: list[Forecast], project, dd: dict) -> list[Check]:
    """Gerçekleşmesi gelen kilitli tahminlerin karşılaştırması (ay sırasıyla)."""
    out = []
    series = {u: _series(project, u) for u in (UtilityType.GAS, UtilityType.ELECTRICITY)}
    for f in sorted(forecasts, key=lambda x: (x.year, x.month, x.utility.value)):
        act = series.get(f.utility, {}).get((f.year, f.month))
        if not act:
            continue
        wp = None
        w = dd.get((f.year, f.month)) if dd else None
        if w is not None and w[2] >= 27:
            try:
                a, b, c = (float(x) for x in f.model.split("|")[:3])
                wp = max(0.0, a + b * w[0] + c * w[1])
            except ValueError:
                wp = None
        out.append(Check(f, act, (f.predicted - act) / act, f.lo <= act <= f.hi, wp))
    return out


def summary(checks: list[Check]) -> str:
    if not checks:
        return "Henüz gerçekleşen kilitli tahmin yok: fatura geldikçe burada karşılaştırılır."
    mape = sum(abs(c.err) for c in checks) / len(checks)
    inside = sum(c.inside for c in checks) / len(checks)
    wx = [c for c in checks if c.weather_pred]
    extra = ""
    if wx:
        mape_w = sum(abs((c.weather_pred - c.actual) / c.actual) for c in wx) / len(wx)
        extra = (f" Ayın gerçek havasıyla aynı model: ortalama hata %{mape_w * 100:.0f}"
                 f"{' (hatanın önemli kısmı hava tahmininden)' if mape_w < 0.7 * mape else ''}.")
    return (f"{len(checks)} kilitli tahmin gerçekleşti: ortalama mutlak hata %{mape * 100:.0f}, "
            f"%95 aralığın içinde kalan %{inside * 100:.0f} (beklenen ≈ %95).{extra}")
