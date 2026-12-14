"""Yağmur suyu ve gri su (TS EN 16941-1/-2 yaklaşımı, ÇŞİDB Yağmur Suyu ve Gri Su Sistemleri Kılavuzu 2025) ve
Planlı Alanlar İmar Yönetmeliği Md. 57/A(5) zorunluluk kontrolü. UI'dan bağımsız.

  Yıllık yağmur suyu verimi   Y = A · h · e · η / 1000        [m³]  (A çatı izdüşümü m², h yıllık yağış mm)
  Asgari depo                 V_y ≥ 0,06 · Y                    [m³]
  Gri su asgari depo          V_g ≥ 0,5 · günlük klozet ihtiyacı [m³]
  Şebeke suyu tasarrufu       min(Y, yıllık içilemez su ihtiyacı) [m³/yıl]  (yağmur suyu) ;
                              min(gri su üretimi, klozet ihtiyacı) · gün   (gri su)

e (akış katsayısı, TS EN 16941-1 Çizelge 2) ve η (hidrolik arıtma verimi) kullanıcı girer; kılavuzdaki örnek e = 0,8, η = 0,9
(eğimli pürüzlü çatı) yalnız ipucu olarak gösterilir. Yağış MGM il ortalamasından girilmelidir (MGM verisi bağlı değil).
Aylık depo simülasyonu (TS EN 16941-1 ayrıntılı yöntem) yapılmaz: verim yıllık dengedir, mevsimsel taşma/boş kalma hesaba katılmaz."""
from __future__ import annotations

from dataclasses import dataclass, field

TANK_SHARE_RAIN = 0.06          # ÇŞİDB kılavuzu + PAİY 57/A(5)(a)
TANK_SHARE_GREY = 0.5           # günlük klozet ihtiyacının yarısı, PAİY 57/A(5)(b)
RAIN_TANK_TRIGGER_M3 = 7.0      # depo ihtiyacı bunu aşarsa zorunluluk doğar
RAIN_PARCEL_M2, RAIN_ROOF_M2 = 2000.0, 1000.0
GREY_HOTEL_BEDS, GREY_MALL_M2, GREY_PUBLIC_M2 = 200, 10_000.0, 30_000.0


@dataclass
class WaterReport:
    ok: bool
    missing: list[str] = field(default_factory=list)
    rain_yield_m3: float = 0.0
    rain_tank_min_m3: float = 0.0
    rain_saving_m3: float | None = None
    grey_tank_min_m3: float | None = None
    grey_saving_m3: float | None = None
    rain_required: bool | None = None
    grey_required: bool | None = None
    reasons: list[str] = field(default_factory=list)
    measured_water_m3: float | None = None
    nonpotable_m3: float | None = None

    @property
    def total_saving_m3(self) -> float:
        tot = (self.rain_saving_m3 or 0.0) + (self.grey_saving_m3 or 0.0)
        if self.nonpotable_m3:
            tot = min(tot, self.nonpotable_m3)          # ikisi aynı klozet ihtiyacını paylaşır
        if self.measured_water_m3:
            tot = min(tot, self.measured_water_m3)      # ölçülen tüketimden fazla tasarruf olamaz
        return tot


def rain_yield_m3(roof_m2: float, precip_mm: float, runoff: float, efficiency: float) -> float:
    for name, v in (("çatı alanı", roof_m2), ("yağış", precip_mm)):
        if v < 0:
            raise ValueError(f"{name} negatif olamaz")
    if not (0 < runoff <= 1 and 0 < efficiency <= 1):
        raise ValueError("akış katsayısı ve verim 0-1 aralığında olmalı")
    return roof_m2 * precip_mm * runoff * efficiency / 1000.0


def rain_required(parcel_m2: float | None, roof_m2: float, public: bool, tank_need_m3: float) -> tuple[bool, str]:
    trig = (parcel_m2 or 0) > RAIN_PARCEL_M2 or roof_m2 > RAIN_ROOF_M2 or public
    if not trig:
        return False, "Parsel ≤ 2.000 m², çatı izdüşümü ≤ 1.000 m² ve kamu yapısı değil: yağmur suyu sistemi zorunlu değil."
    if tank_need_m3 <= RAIN_TANK_TRIGGER_M3:
        return False, f"Depo ihtiyacı {tank_need_m3:.1f} m³ ≤ 7 m³: zorunlu değil.".replace(".", ",", 1)
    return True, "Yağmur suyu sistemi zorunlu (PAİY 57/A-5-a; yeni yapılarda aranır)."


def grey_required(kind: str, beds: int | None, construction_m2: float | None) -> tuple[bool, str]:
    kind = (kind or "").lower()
    if kind in ("sağlık", "eğitim"):
        return False, "Sağlık ve eğitim yapılarında gri su zorunlu değil."
    if kind == "konaklama" and (beds or 0) > GREY_HOTEL_BEDS:
        return True, "200'den fazla yataklı konaklama: gri su zorunlu (PAİY 57/A-5-b)."
    if kind == "avm" and (construction_m2 or 0) > GREY_MALL_M2:
        return True, "İnşaat alanı 10.000 m²'yi aşan AVM: gri su zorunlu."
    if kind == "kamu" and (construction_m2 or 0) > GREY_PUBLIC_M2:
        return True, "İnşaat alanı 30.000 m²'yi aşan kamu binası: gri su zorunlu."
    return False, "Gri su için yönetmelik eşiği aşılmıyor."


# Ön doldurma (kullanıcı değiştirebilir): kılavuzun örnek değerleri ve kullanım tipine göre yılda kullanım günü (varsayım)
GUIDE_RUNOFF, GUIDE_EFFICIENCY = 0.8, 0.9          # ÇŞİDB kılavuzu örneği: eğimli pürüzlü çatı
GUIDE_TOILET_L, GUIDE_GREY_L = 35.0, 60.0           # kılavuz temel yaklaşım: 100 kişi → 3.500 L klozet, 6.000 L gri su / gün
DAYS_BY_USE = {"Konut": 365, "Otel": 365, "Hastane": 365, "Ofis": 250, "Okul": 180, "Ticari / AVM": 360, "Sanayi": 250, "Karma": 300}
KIND_BY_USE = {"Otel": "Konaklama", "Ticari / AVM": "AVM", "Hastane": "Sağlık", "Okul": "Eğitim"}


def quick_defaults(building) -> dict:
    """Bina bilgisinden ön doldurulmuş su girdisi; yağış bilerek boş bırakılır (MGM il ortalaması kullanıcıdan)."""
    floors = max(int(building.floors or 1), 1)
    kind = KIND_BY_USE.get(building.use_type, "Diğer")
    return {"roof_m2": round(building.floor_area_m2 / floors, 0) if building.floor_area_m2 else None, "precip_mm": None,
            "runoff": GUIDE_RUNOFF, "efficiency": GUIDE_EFFICIENCY, "kind": kind.lower(), "kind_label": kind,
            "construction_m2": building.floor_area_m2 or None, "persons": building.occupants or None,
            "toilet_l_day": GUIDE_TOILET_L, "grey_l_day": GUIDE_GREY_L, "days_year": DAYS_BY_USE.get(building.use_type, 300)}


def assess(w: dict, measured_water_m3: float | None = None) -> WaterReport:
    """w: roof_m2, precip_mm, runoff, efficiency, parcel_m2, public(bool), kind, beds, construction_m2,
    nonpotable_m3_year (klozet+bahçe yıllık ihtiyacı), persons, toilet_l_day (kişi başı), grey_l_day (kişi başı üretim), days_year."""
    rep = WaterReport(False, measured_water_m3=measured_water_m3)
    need = [("roof_m2", "Çatı izdüşüm alanı"), ("precip_mm", "Yıllık yağış (MGM il ortalaması)"),
            ("runoff", "Akış katsayısı e (TS EN 16941-1 Çizelge 2)"), ("efficiency", "Hidrolik arıtma verimi η")]
    rep.missing = [label for key, label in need if not w.get(key)]
    if rep.missing:
        return rep
    rep.rain_yield_m3 = rain_yield_m3(float(w["roof_m2"]), float(w["precip_mm"]), float(w["runoff"]), float(w["efficiency"]))
    rep.rain_tank_min_m3 = TANK_SHARE_RAIN * rep.rain_yield_m3
    if not w.get("nonpotable_m3_year") and w.get("persons") and w.get("toilet_l_day") and w.get("days_year"):
        w = {**w, "nonpotable_m3_year": float(w["persons"]) * float(w["toilet_l_day"]) * float(w["days_year"]) / 1000}
        rep.reasons.append("İçilemez su ihtiyacı kişi × klozet suyu × gün ile tahmin edildi (bahçe sulama dahil değil).")
    if w.get("nonpotable_m3_year"):
        rep.nonpotable_m3 = float(w["nonpotable_m3_year"])
        rep.rain_saving_m3 = min(rep.rain_yield_m3, float(w["nonpotable_m3_year"]))
    else:
        rep.reasons.append("Yıllık içilemez su ihtiyacı (klozet, bahçe) girilmedi: tasarruf yağmur verimiyle sınırlanamadı, hesaplanmadı.")
    req, why = rain_required(w.get("parcel_m2"), float(w["roof_m2"]), bool(w.get("public")), rep.rain_tank_min_m3)
    rep.rain_required = req
    rep.reasons.append(why)
    persons, toilet = w.get("persons"), w.get("toilet_l_day")
    if persons and toilet:
        daily_toilet_m3 = float(persons) * float(toilet) / 1000
        rep.grey_tank_min_m3 = TANK_SHARE_GREY * daily_toilet_m3
        if w.get("grey_l_day"):
            days = float(w.get("days_year") or 0) or None
            if days:
                rep.grey_saving_m3 = min(float(persons) * float(w["grey_l_day"]) / 1000, daily_toilet_m3) * days
            else:
                rep.reasons.append("Yılda kullanım günü girilmedi: gri su tasarrufu hesaplanmadı.")
    g, gwhy = grey_required(w.get("kind", ""), w.get("beds"), w.get("construction_m2"))
    rep.grey_required = g
    rep.reasons.append(gwhy)
    if rep.rain_saving_m3 and rep.grey_saving_m3:
        rep.reasons.append("Yağmur suyu ve gri su aynı klozet ihtiyacını paylaşır: toplam tasarruf içilemez su ihtiyacı ve ölçülen tüketimle sınırlandı.")
    rep.ok = True
    return rep
