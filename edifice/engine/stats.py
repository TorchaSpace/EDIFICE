"""Tahmin hatası ölçütleri (model ile ölçüm karşılaştırması). Tek yerde tanımlanır; M&V, fizik modeli kalibrasyonu ve
eğitim/doğrulama/test değerlendirmesi aynı formülleri kullanır.

  CV(RMSE) = sqrt( Σ(y − ŷ)² / (n − p) ) / ȳ
  NMBE     = Σ(y − ŷ) / ((n − p) · ȳ)
  MAPE     = (1/n) Σ |y − ŷ| / y          (y > 0 olan noktalar)

n − p paydası (p = model parametre sayısı) ASHRAE Guideline 14'teki serbestlik derecesi düzeltmeli tanımın yaygın aktarımıdır;
standardın kendisi bu çalışmada okunmadı (doğrulanmadı). p = 0 verilirse düz ortalama (bağımsız test seti için) kullanılır.
NMBE işareti: pozitif = model ölçümün ALTINDA tahmin ediyor."""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class ErrorStats:
    n: int
    cv_rmse: float
    nmbe: float
    mape: float | None
    r2: float | None

    def as_text(self) -> str:
        parts = [f"CV(RMSE) %{self.cv_rmse * 100:.1f}", f"NMBE %{self.nmbe * 100:+.1f}"]
        if self.mape is not None:
            parts.append(f"MAPE %{self.mape * 100:.1f}")
        return " · ".join(parts).replace(".", ",") + f" (n={self.n})"


def error_stats(measured, predicted, p: int = 0) -> ErrorStats:
    y = [float(v) for v in measured]
    f = [float(v) for v in predicted]
    if len(y) != len(f) or not y:
        raise ValueError("ölçüm ve tahmin aynı uzunlukta ve boş olmamalı")
    n = len(y)
    dof = max(n - p, 1)
    mean = sum(y) / n
    if mean == 0:
        raise ValueError("ölçüm ortalaması sıfır: göreli hata tanımsız")
    res = [a - b for a, b in zip(y, f)]
    sse = sum(r * r for r in res)
    cv = math.sqrt(sse / dof) / mean
    nmbe = sum(res) / (dof * mean)
    pos = [(a, b) for a, b in zip(y, f) if a > 0]
    mape = sum(abs(a - b) / a for a, b in pos) / len(pos) if pos else None
    sst = sum((a - mean) ** 2 for a in y)
    r2 = 1 - sse / sst if sst > 0 else None
    return ErrorStats(n, cv, nmbe, mape, r2)


def fractional_savings_uncertainty(cv_rmse: float, n_baseline: int, m_post: int, savings_fraction: float,
                                   t_value: float = 1.645) -> float | None:
    """Kesirsel tasarruf belirsizliği (aylık veri, otokorelasyon yok varsayımı):

        FSU = t · 1,26 · CV · sqrt( (n/m) · (1 + 2/n) ) / F

    Reddy & Claridge (2000) kökenli, ASHRAE Guideline 14 ekinde yer aldığı yaygın olarak aktarılan yaklaşık formül.
    DOĞRULANMADI (standart metni okunmadı); sonuç yön göstericidir. t = 1,645 ≈ %90 güven (iki yönlü)."""
    if savings_fraction <= 0 or n_baseline <= 0 or m_post <= 0:
        return None
    return t_value * 1.26 * cv_rmse * math.sqrt((n_baseline / m_post) * (1 + 2 / n_baseline)) / savings_fraction
