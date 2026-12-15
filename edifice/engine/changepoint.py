"""Hava dışı kalıcı değişimi (basamak) bulma: aylık tüketim = a + b·HDD + c·CDD + s·[t ≥ k].

Her aday ay k için (iki yanda en az MIN_SIDE ay) basamaklı model kurulur; hata karesini en çok düşüren k seçilir.
Basamak ancak (1) F istatistiği F_MIN'i aşarsa (birçok k denendiği için klasik %5 eşiğinden yüksek tutuldu, VARSAYIM) ve
(2) basamak öncesi ortalamanın en az MIN_STEP kadarıysa raporlanır. Neden söylenmez: yeni bina/yük, işletme değişikliği,
sayaç değişimi ya da tasarruf projesi olabilir."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

MIN_SIDE = 6
F_MIN = 12.0
# BDG2 sentetik basamak sınaması: elektrikte F≥16 yanlış alarm ≈%5, gazda F≥20 ≈%7 (F=12: %8 / %17).
F_MIN_BY_UTILITY = {"ELECTRICITY": 16.0, "GAS": 20.0}
MIN_STEP = 0.05


@dataclass
class Step:
    year: int
    month: int
    size: float            # aylık tüketim değişimi (aynı birim)
    pct: float             # basamak öncesi ortalamaya göre
    f_stat: float
    r2_before: float       # basamaksız model
    r2_after: float        # basamaklı model


def _sse(X, y):
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    r = y - X @ beta
    return float(r @ r), beta


MAX_STEPS = 3


def detect_steps(points: list[tuple[int, int, float, float, float]], max_steps: int = MAX_STEPS, f_min: float = F_MIN) -> list[Step]:
    """Birden çok basamak: her turda mevcut basamaklara bir tane daha eklenir (ileri seçim), eklenen her basamak
    F_MIN ve MIN_STEP koşullarını tek başına sağlamalıdır. points: [(yıl, ay, tüketim, HDD, CDD)]. Zaman sırasıyla döner."""
    pts = sorted(points)
    n = len(pts)
    if n < 2 * MIN_SIDE + 4:
        return []
    y = np.array([p[2] for p in pts], dtype=float)
    h = np.array([p[3] for p in pts], dtype=float)
    c = np.array([p[4] for p in pts], dtype=float)
    base = [np.ones(n)] + [v for v in (h, c) if v.std() > 1e-9]
    sst = float(((y - y.mean()) ** 2).sum())
    if sst <= 0:
        return []
    ks: list[int] = []
    found: list[Step] = []
    idx = np.arange(n)
    while len(ks) < max_steps:
        cols = base + [(idx >= k).astype(float) for k in ks]
        sse0, _ = _sse(np.column_stack(cols), y)
        best = None
        for k in range(MIN_SIDE, n - MIN_SIDE + 1):
            if any(abs(k - j) < MIN_SIDE for j in ks):
                continue
            sse1, beta = _sse(np.column_stack(cols + [(idx >= k).astype(float)]), y)
            if best is None or sse1 < best[0]:
                best = (sse1, k, float(beta[-1]))
        if best is None:
            break
        sse1, k, s_ = best
        dof = n - len(cols) - 1
        f = (sse0 - sse1) / (sse1 / dof) if sse1 > 0 and dof > 0 else float("inf")
        prev = max([j for j in ks if j < k], default=0)
        pre = float(y[prev:k].mean())
        pct = s_ / pre if pre else 0.0
        if f < f_min or abs(pct) < MIN_STEP:
            break
        ks.append(k)
        found.append(Step(pts[k][0], pts[k][1], s_, pct, f, 1 - sse0 / sst, 1 - sse1 / sst))
    if found:                                   # büyüklükleri tüm basamaklar birlikte kurulmuş modelden yeniden hesapla
        order = sorted(range(len(ks)), key=lambda i: ks[i])
        ks_sorted = [ks[i] for i in order]
        _, beta = _sse(np.column_stack(base + [(idx >= k).astype(float) for k in ks_sorted]), y)
        steps = beta[len(base):]
        out = []
        for j, (i, k) in enumerate(zip(order, ks_sorted)):
            prev = ks_sorted[j - 1] if j else 0
            pre = float(y[prev:k].mean())
            st = found[i]
            out.append(Step(st.year, st.month, float(steps[j]), float(steps[j]) / pre if pre else 0.0, st.f_stat, st.r2_before, st.r2_after))
        return out
    return []


def detect_step(points: list[tuple[int, int, float, float, float]]) -> Step | None:
    """En belirgin tek basamak (geriye uyumluluk)."""
    st = detect_steps(points, max_steps=1)
    return st[0] if st else None
