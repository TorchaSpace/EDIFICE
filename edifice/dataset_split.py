"""Bina düzeyinde Eğitim / Doğrulama / Test ayrımı ve bağımsız test değerlendirmesi (ODTÜ, İTÜ ve sonraki veri setleri için).

Kurallar
  * Ayırma BİNA düzeyindedir: bir binanın hiçbir ayı iki kümeye birden düşmez (zaman serisi sızıntısı engellenir).
  * Atama deterministiktir: bina kimliğinin SHA-256 özeti + tohum. Yeni bina eklenince eski binaların kümesi DEĞİŞMEZ;
    böylece test binaları hiçbir zaman sonradan eğitime karışmaz.
  * İsteğe bağlı katmanlama (ör. kullanım tipi): her katmanda oranlar korunur, sıra yine özete göredir.
  * Test kümesi yalnız son değerlendirmede kullanılır; model seçimi/ayar Doğrulama kümesiyle yapılır.

Referans model (veri az iken bile çalışan): eğitim binalarından kullanım tipine göre medyan EUI. Fizik/ML modelleri aynı
`evaluate` ile karşılaştırılır; böylece "teknoloji, basit kıyas modelinden ne kadar iyi?" sorusu sayıyla cevaplanır."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from statistics import median
from typing import Callable

from .engine.stats import ErrorStats, error_stats

SPLITS = ("train", "validation", "test")
SPLIT_LABELS = {"train": "Eğitim", "validation": "Doğrulama", "test": "Test"}


def _u(key: str, seed: str) -> float:
    h = hashlib.sha256(f"{seed}:{key}".encode("utf-8")).hexdigest()
    return int(h[:15], 16) / float(16 ** 15)


def assign(building_id: str, ratios=(0.7, 0.15, 0.15), seed: str = "edifice-v1") -> str:
    """Tek binanın kümesi (katmansız). Oranlar toplamı 1 olmalı."""
    if abs(sum(ratios) - 1) > 1e-9 or any(r < 0 for r in ratios):
        raise ValueError("oranlar negatif olmamalı ve toplamı 1 olmalı")
    x = _u(str(building_id), seed)
    if x < ratios[0]:
        return "train"
    return "validation" if x < ratios[0] + ratios[1] else "test"


def split(buildings: dict[str, str | None], ratios=(0.7, 0.15, 0.15), seed: str = "edifice-v1",
          stratify: bool = True) -> dict[str, str]:
    """buildings: bina kimliği -> katman (ör. kullanım tipi; None olabilir). -> bina kimliği -> küme.

    stratify=True: her katmanda binalar özete göre sıralanır ve oranlara göre kesilir (küçük katmanlarda en az bir test binası
    bulunması için katman ≥ 3 binaysa test ve doğrulamaya en az birer bina ayrılır)."""
    if abs(sum(ratios) - 1) > 1e-9:
        raise ValueError("oranlar toplamı 1 olmalı")
    if not stratify:
        return {b: assign(b, ratios, seed) for b in buildings}
    groups: dict[str | None, list[str]] = {}
    for b, s in buildings.items():
        groups.setdefault(s, []).append(str(b))
    out: dict[str, str] = {}
    for _, ids in groups.items():
        ids.sort(key=lambda b: _u(b, seed))
        n = len(ids)
        n_test = round(n * ratios[2])
        n_val = round(n * ratios[1])
        if n >= 3:
            n_test, n_val = max(n_test, 1), max(n_val, 1)
        n_train = n - n_test - n_val
        for i, b in enumerate(ids):
            out[b] = "train" if i < n_train else "validation" if i < n_train + n_val else "test"
    return out


def check_no_leakage(assignment: dict[str, str], records: list[tuple[str, object]]) -> None:
    """records: (bina kimliği, kayıt) çiftleri. Atanmamış bina varsa ya da bir bina birden fazla kümedeyse hata verir."""
    seen: dict[str, str] = {}
    for b, _ in records:
        s = assignment.get(str(b))
        if s is None:
            raise ValueError(f"atanmamış bina: {b}")
        if seen.setdefault(str(b), s) != s:
            raise ValueError(f"sızıntı: {b} birden fazla kümede")


@dataclass
class Sample:
    building_id: str
    use_type: str
    eui_measured: float           # kWh/m²·yıl (ölçülen)
    features: dict = field(default_factory=dict)


@dataclass
class Evaluation:
    split: str
    stats: ErrorStats | None
    n_buildings: int
    note: str = ""


class MedianEUIBaseline:
    """Referans model: kullanım tipine göre eğitim medyanı (tip yoksa tüm eğitim medyanı)."""

    def fit(self, train: list[Sample]) -> "MedianEUIBaseline":
        if not train:
            raise ValueError("eğitim kümesi boş")
        by: dict[str, list[float]] = {}
        for s in train:
            by.setdefault(s.use_type, []).append(s.eui_measured)
        self.by_use = {k: median(v) for k, v in by.items()}
        self.overall = median(s.eui_measured for s in train)
        return self

    def predict(self, s: Sample) -> float:
        return self.by_use.get(s.use_type, self.overall)


def evaluate(predict: Callable[[Sample], float], samples: list[Sample], split_name: str) -> Evaluation:
    if len(samples) < 2:
        return Evaluation(split_name, None, len(samples), "Değerlendirme için en az 2 bina gerekir.")
    return Evaluation(split_name, error_stats([s.eui_measured for s in samples], [predict(s) for s in samples], p=0), len(samples))


def run_baseline(samples: list[Sample], seed: str = "edifice-v1") -> dict[str, Evaluation]:
    """Tam akış: ayır -> eğitimde kur -> doğrulama ve test kümelerinde ölç. Test binaları eğitimde hiç görülmez."""
    asg = split({s.building_id: s.use_type for s in samples}, seed=seed)
    parts = {k: [s for s in samples if asg[s.building_id] == k] for k in SPLITS}
    model = MedianEUIBaseline().fit(parts["train"])
    return {k: evaluate(model.predict, parts[k], k) for k in SPLITS}
