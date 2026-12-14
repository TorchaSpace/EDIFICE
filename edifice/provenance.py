"""Veri kökeni: her hesap girdisinin ÖLÇÜLEN, TAHMİNİ ya da EKSİK olduğunu ayırır (UI'dan bağımsız).

  Ölçülen  - fatura/sayaç kaynaklı tüketim ve gerçek fatura tutarı
  Tahmini  - tarifeden türetilmiş tutar, beyan edilen bina bilgisi, kaynağı "varsayım/ikincil" olan hesap parametresi
  Eksik    - hesabın ihtiyaç duyduğu ama girilmemiş veri (eksik ay, konum, bina kabuğu, ekipman)

Bu ayrım hesap sonucunun ne kadarının ölçüme dayandığını gösterir; veri güvenilirliği skoru (quality.py) ile birlikte okunur."""
from __future__ import annotations

from dataclasses import dataclass

from .models import UtilityType
from .quality import TARIFF_MATCH

MEASURED, ESTIMATED, MISSING = "Ölçülen", "Tahmini", "Eksik"
LABELS = {UtilityType.ELECTRICITY: "Elektrik", UtilityType.GAS: "Doğalgaz", UtilityType.WATER: "Su"}


@dataclass
class Item:
    group: str        # Tüketim | Maliyet | Bina | Konum ve iklim | Fizik modeli | Parametre
    name: str
    status: str       # Ölçülen | Tahmini | Eksik
    detail: str


def classify(project, envelope: dict | None = None, has_weather: bool | None = None) -> list[Item]:
    out: list[Item] = []
    year = None
    try:
        year = project.year
    except ValueError:
        pass
    tariffs = project.assumptions.default_tariffs
    for u in (UtilityType.ELECTRICITY, UtilityType.GAS, UtilityType.WATER):
        lab = LABELS[u]
        rows = [r for r in project.readings if r.utility == u and (year is None or r.year == year)]
        months = {r.month for r in rows if r.consumption > 0}
        if not months:
            out.append(Item("Tüketim", lab, MISSING, "Bu türde tüketim verisi yok; ilgili KPI ve öneriler hesaplanamaz."))
            continue
        if len(months) < 12:
            out.append(Item("Tüketim", lab, MISSING, f"{year}: {12 - len(months)} ay eksik ({len(months)}/12)."))
        else:
            out.append(Item("Tüketim", lab, MEASURED, f"{year}: 12/12 ay fatura/sayaç verisi."))
        ratios = [(r.cost / r.consumption) / tariffs[u] for r in rows if r.consumption > 0 and tariffs.get(u)]
        if not any(r.cost > 0 for r in rows):
            out.append(Item("Maliyet", lab, MISSING, "Fatura tutarı yok; maliyet ve NPV hesaplanamaz."))
        elif ratios and all(abs(x - 1) <= TARIFF_MATCH for x in ratios):
            out.append(Item("Maliyet", lab, ESTIMATED, "Tutarlar varsayılan tarifeden türetilmiş; gerçek fatura tutarı değil."))
        else:
            out.append(Item("Maliyet", lab, MEASURED, "Fatura tutarları girilmiş."))
    b = project.building
    out.append(Item("Bina", "Brüt alan, kat, kişi, yapım yılı", ESTIMATED if b.floor_area_m2 > 0 else MISSING,
                    "Kullanıcı beyanı (proje/tapu/etüt belgesiyle doğrulanmalı)." if b.floor_area_m2 > 0 else "Alan girilmemiş."))
    out.append(Item("Bina", "Ekipman envanteri", ESTIMATED if project.equipment else MISSING,
                    f"{len(project.equipment)} kalem saha beyanı." if project.equipment else "Ekipman yok: öneri uygunluğu belirlenemez."))
    has_loc = b.lat is not None and b.lon is not None
    out.append(Item("Konum ve iklim", "Konum", ESTIMATED if has_loc else MISSING,
                    "Adres otomatik tamamlamasından koordinat." if has_loc else "Konum yok: hava normalizasyonu, GES ve fizik modeli çalışmaz."))
    if has_weather is not None:
        out.append(Item("Konum ve iklim", "Derece-gün (HDD/CDD)", ESTIMATED if has_weather else MISSING,
                        "Open-Meteo yeniden analiz verisi (istasyon ölçümü değil; MGM istasyon verisi henüz bağlı değil)." if has_weather
                        else "Hava verisi indirilmedi."))
    if envelope is not None:
        from .engine.envelope import validate
        miss = validate(envelope) if envelope else ["Kabuk verisi girilmedi"]
        out.append(Item("Fizik modeli", "Bina kabuğu (U, alan, hacim, hava değişimi, verim)", ESTIMATED if not miss else MISSING,
                        "Saha etüdü / proje beyanı." if not miss else "; ".join(miss[:3]) + ("…" if len(miss) > 3 else "")))
    from .evidence import parameter_rows
    rows = parameter_rows(project.assumptions)
    weak = [r for r in rows if r[4] in ("varsayım", "ikincil")]
    out.append(Item("Parametre", "Hesap parametreleri", ESTIMATED,
                    f"{len(rows)} parametrenin {len(weak)} tanesi varsayım/ikincil kaynak; geri kalanı birincil/özet kaynaktan."))
    return out


def summary(items: list[Item]) -> dict[str, int]:
    out = {MEASURED: 0, ESTIMATED: 0, MISSING: 0}
    for i in items:
        out[i.status] += 1
    return out
