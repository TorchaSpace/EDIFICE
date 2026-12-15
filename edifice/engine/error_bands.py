"""Hava modeli tahminlerinin görülmemiş yıldaki hata bandı (yıllık toplam, %80 aralık).

Kaynak: BDG2 (Building Data Genome 2) sınaması; 2016 ile kurulan aylık a + b·HDD + c·CDD modeli 2017'de
denendi, |NMBE| (yıllık toplam sapma) dağılımının 80. yüzdeliği. ABD/Avrupa kampüs binaları, Türkiye değil:
düzey "ikincil". Basamak (hava dışı kalıcı değişim) olan binalarda sapma çok daha geniştir."""
from __future__ import annotations

from ..models import UtilityType

# Kullanımı değişmeyen (basamaksız) binalar, yıllık toplam |sapma| P80
ANNUAL_P80 = {
    UtilityType.ELECTRICITY: {"Ofis": 0.055, "Okul": 0.08, "Konut": 0.067, "Otel": 0.067, "Hastane": 0.078, "_default": 0.08},
    UtilityType.GAS: {"_default": 0.17},
}
# Hava dışı kalıcı değişim (basamak) tespit edilmiş ya da bilinmiyorsa
ANNUAL_P80_WITH_STEP = {UtilityType.ELECTRICITY: 0.21, UtilityType.GAS: 0.22}


def annual_band(utility: UtilityType, use_type: str = "", has_step: bool = False) -> float | None:
    """Yıllık toplam tahminin ±oranı (%80 aralık). Su için bilinmiyor: None."""
    if utility not in ANNUAL_P80:
        return None
    if has_step:
        return ANNUAL_P80_WITH_STEP[utility]
    table = ANNUAL_P80[utility]
    return table.get(use_type, table["_default"])
