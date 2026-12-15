"""Fizik tabanlı ısıtma modeli: bina kabuğu U-değerleri, ısı kayıp katsayısı, aylık ısıtma ihtiyacı ve dönüşüm önlemlerinin
BİRLEŞİK etkisi. UI'dan bağımsız; girdi düz sözlüktür (JSON olarak saklanır).

Hesap zinciri
  1) Katmanlı opak eleman (EN ISO 6946 ilkesi):  R_tot = R_si + Σ d_i/λ_i + R_se ;  U = 1 / R_tot   [W/m²K]
     Yüzey dirençleri: R_se = 0,04; R_si = 0,10 (ısı akışı yukarı), 0,13 (yatay), 0,17 (aşağı) m²K/W.
     Hava boşluğu, homojen olmayan katman, toprağa oturan döşeme (EN ISO 13370) MODELLENMEZ: bu elemanlar için U doğrudan girilir.
  2) İletim ısı kayıp katsayısı  H_tr = Σ U_j·A_j + ΔU_tb·ΣA_j       [W/K]   (ΔU_tb: ısı köprüsü toptan eki, kullanıcı girdisi)
     Havalandırma               H_ve = ρc_hava · n · V               [W/K]   (ρc_hava ≈ 0,335 Wh/m³K = 1,204 kg/m³ × 1005 J/kgK)
  3) Aylık ısıtma ihtiyacı      Q_H,m = (H_tr + H_ve) · HDD_m · 24 / 1000   [kWh]
     Bu bir DERECE-GÜN yaklaşımıdır: iç/güneş kazançları ayrıca hesaplanmaz, derece-gün taban sıcaklığı (15 °C) içinde
     örtük kabul edilir. TS 825 / EN ISO 52016-1 aylık yöntemi (kazanç-kullanım faktörlü) DEĞİLDİR; yön göstericidir.
  4) Teslim edilen yakıt        E = Q_H / η_sistem
  5) Kalibrasyon: model ölçülen doğalgazla aynı aylarda karşılaştırılır (CV(RMSE), NMBE). Önlem etkisi GÖRELİ olarak
     ölçülen tüketime uygulanır:  tasarruf = E_ölçülen · (1 − E_yeni/E_mevcut). Böylece mutlak seviye ölçümden, önlemin
     etkisi fizikten gelir; birden fazla önlemin etkileşimi (ör. yalıtım sonrası daha küçük yüke kazan verimi) kendiliğinden doğrudur.

Ters model (fatura + hava, kabuk verisi olmadan): aylık gaz = a + b·HDD regresyonundaki eğim b [kWh/HDD]
  H_etkin = b · η · 1000 / 24   [W/K]. Bu, ölçümden türetilen "etkin ısı kayıp katsayısı"dır ve kabuk hesabıyla karşılaştırılır.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import combinations

from .stats import ErrorStats, error_stats

R_SE = 0.04
R_SI = {"up": 0.10, "horizontal": 0.13, "down": 0.17}
AIR_RHO_C_WH = 1.204 * 1005 / 3600          # Wh/(m³·K) ≈ 0,336
KINDS = {"wall": "Dış duvar", "roof": "Çatı / tavan", "floor": "Döşeme", "window": "Pencere", "door": "Kapı"}
DEFAULT_FLOW = {"wall": "horizontal", "window": "horizontal", "door": "horizontal", "roof": "up", "floor": "down"}


class EnvelopeError(ValueError):
    pass


# ---------------------------------------------------------------- 1) U-değeri

def u_value(element: dict) -> float:
    """Eleman U değeri [W/m²K]. "u" verilmişse o; yoksa "layers" [[kalınlık m, λ W/mK], ...] ile EN ISO 6946 toplamı."""
    if element.get("u") is not None:
        u = float(element["u"])
        if u <= 0:
            raise EnvelopeError(f"{element.get('name', '?')}: U değeri pozitif olmalı")
        return u
    layers = element.get("layers") or []
    if not layers:
        raise EnvelopeError(f"{element.get('name', '?')}: U değeri ya da katmanlar girilmeli")
    return 1.0 / total_resistance(layers, element.get("heat_flow") or DEFAULT_FLOW.get(element.get("kind"), "horizontal"))


def total_resistance(layers, heat_flow: str = "horizontal") -> float:
    if heat_flow not in R_SI:
        raise EnvelopeError(f"bilinmeyen ısı akış yönü: {heat_flow}")
    r = R_SI[heat_flow] + R_SE
    for d, lam in layers:
        d, lam = float(d), float(lam)
        if d <= 0 or lam <= 0:
            raise EnvelopeError("katman kalınlığı ve ısı iletkenliği pozitif olmalı")
        r += d / lam
    return r


# ---------------------------------------------------------------- 2) ısı kayıp katsayısı

@dataclass
class HeatLoss:
    h_tr: float                      # W/K
    h_ve: float                      # W/K
    by_element: list[tuple[str, str, float, float, float]] = field(default_factory=list)   # ad, tür, A, U, U·A

    @property
    def h_total(self) -> float:
        return self.h_tr + self.h_ve

    def share(self) -> dict[str, float]:
        """Toplam kayıp içinde payı (tür bazında + havalandırma)."""
        tot = self.h_total or 1.0
        out: dict[str, float] = {}
        for _, kind, _a, _u, ua in self.by_element:
            out[KINDS.get(kind, kind)] = out.get(KINDS.get(kind, kind), 0.0) + ua / tot
        tb = self.h_tr - sum(e[4] for e in self.by_element)
        if tb > 1e-9:
            out["Isı köprüleri"] = tb / tot
        out["Havalandırma / sızıntı"] = self.h_ve / tot
        return out


def validate(env: dict) -> list[str]:
    """Eksik girdilerin listesi (boşsa model çalışır). Varsayılan değer UYDURULMAZ."""
    missing = []
    if not env.get("elements"):
        missing.append("En az bir kabuk elemanı (alan + U ya da katmanlar)")
    if not env.get("volume_m3"):
        missing.append("Isıtılan hacim (m³)")
    if env.get("ach") in (None, ""):
        missing.append("Hava değişim sayısı (1/h)")
    if not env.get("eta"):
        missing.append("Isıtma sistemi mevsimsel verimi (0-1)")
    for e in env.get("elements") or []:
        try:
            if float(e.get("area", 0)) <= 0:
                missing.append(f"{e.get('name', '?')}: alan")
            u_value(e)
        except (EnvelopeError, TypeError, ValueError) as ex:
            missing.append(str(ex))
    eta = env.get("eta")
    if eta and not (0.3 <= float(eta) <= 1.2):
        missing.append("Sistem verimi 0,3-1,2 aralığında olmalı (yoğuşmalı kazan için alt ısıl değere göre 1'i aşabilir)")
    return missing


def heat_loss(env: dict) -> HeatLoss:
    rows = []
    for e in env["elements"]:
        a = float(e["area"])
        u = u_value(e)
        rows.append((e.get("name") or KINDS.get(e.get("kind"), "Eleman"), e.get("kind", "wall"), a, u, u * a))
    tb = float(env.get("thermal_bridge_du") or 0.0) * sum(r[2] for r in rows if r[1] != "window")
    h_tr = sum(r[4] for r in rows) + tb
    h_ve = AIR_RHO_C_WH * float(env["ach"]) * float(env["volume_m3"])
    return HeatLoss(h_tr, h_ve, rows)


# ---------------------------------------------------------------- 3-4) aylık ihtiyaç ve yakıt

def monthly_need_kwh(h_total_w_k: float, hdd: dict) -> dict:
    """hdd: (yıl, ay) -> HDD [K·gün] -> (yıl, ay) -> ısıtma ihtiyacı [kWh]."""
    return {k: h_total_w_k * v * 24 / 1000 for k, v in hdd.items()}


def usage_factor(env: dict) -> float:
    """İşletme katsayısı: sürekli ısıtılan bina 1; mesai/aralıklı ya da kısmen ısıtılan binada derece-gün yaklaşımının
    öngördüğü ihtiyacın ancak bir kısmı harcanır. Önlemlerin GÖRELİ etkisini değiştirmez, yalnız mutlak seviyeyi."""
    return float(env.get("usage") or 1.0)


def delivered_kwh(env: dict, hdd: dict) -> dict:
    h = heat_loss(env).h_total
    eta = float(env["eta"]) / usage_factor(env)
    return {k: v / eta for k, v in monthly_need_kwh(h, hdd).items()}


def hdd_from_weather(dd: dict) -> dict:
    """weather tablosu biçimi (yıl, ay) -> (HDD, CDD, gün) ise HDD'yi ayıklar; yalnız tam ayları alır."""
    return {k: v[0] for k, v in dd.items() if v[2] >= 27}


def effective_hlc_from_slope(slope_kwh_per_hdd: float, eta: float) -> float:
    """Ters model: fatura-hava regresyon eğiminden etkin ısı kayıp katsayısı [W/K]."""
    return slope_kwh_per_hdd * eta * 1000 / 24


# ---------------------------------------------------------------- 5) kalibrasyon

# Aylık kalibrasyon ölçütleri: ASHRAE Handbook Fundamentals (2013) / Guideline 14 aktarımı (evidence: ASHRAE_CAL, ikincil)
CAL_NMBE_MONTHLY, CAL_CVRMSE_MONTHLY = 0.05, 0.15


@dataclass
class Calibration:
    ok: bool
    note: str
    ratio: float = 1.0                 # Σ ölçülen / Σ model (aynı aylar)
    stats: ErrorStats | None = None    # kalibrasyonsuz model vs ölçüm
    n: int = 0
    scaled: ErrorStats | None = None   # oranla ölçeklenmiş model vs ölçüm (aylık dağılımın uyumu)
    meets_criteria: bool = False       # ham model aylık ölçütleri (NMBE ±%5, CV(RMSE) < %15) sağlıyor mu


def calibrate(env: dict, measured_gas: dict, hdd: dict, min_months: int = 6) -> Calibration:
    """measured_gas: (yıl, ay) -> kWh. Yalnız ısıtma ayları (HDD > 0) karşılaştırılır."""
    model = delivered_kwh(env, hdd)
    keys = sorted(k for k in model if k in measured_gas and hdd.get(k, 0) > 0 and measured_gas[k] > 0)
    if len(keys) < min_months:
        return Calibration(False, f"Karşılaştırma için en az {min_months} ısıtma ayı gerekir ({len(keys)} ay var; konum ve doğalgaz verisi gerekli).", n=len(keys))
    y = [measured_gas[k] for k in keys]
    f = [model[k] for k in keys]
    st = error_stats(y, f, p=0)
    ratio = sum(y) / sum(f) if sum(f) else 1.0
    scaled = error_stats(y, [v * ratio for v in f], p=0)
    meets = abs(st.nmbe) <= CAL_NMBE_MONTHLY and st.cv_rmse < CAL_CVRMSE_MONTHLY
    if meets:
        note = "Model aylık kalibrasyon ölçütlerini sağlıyor (NMBE ±%5, CV(RMSE) < %15)."
    elif scaled.cv_rmse < CAL_CVRMSE_MONTHLY:
        note = ("Aylık dağılım uyumlu ama seviye farklı: girdiler (alan, U, hava değişimi, verim) gözden geçirilmeli. "
                "Önlem etkisi göreli uygulandığı için tasarruf hesabı yine kullanılabilir.")
    else:
        note = ("Aylık dağılım da uyumsuz: faturada sıcak su/pişirme gazı, farklı işletme saatleri ya da hatalı girdiler olabilir; "
                "sonuç yalnız yön göstericidir.")
    return Calibration(True, note, ratio, st, len(keys), scaled, meets)


# ---------------------------------------------------------------- önlemler ve birleşik etki

MEASURE_LABELS = {"insulate": "Yalıtım", "window": "Pencere değişimi", "airtight": "Hava sızdırmazlığı", "boiler": "Kazan / ısı üretimi"}


def apply_measures(env: dict, measures: list[dict]) -> dict:
    """Önlemleri kabuğa uygular ve YENİ bir kabuk döndürür (girdi değişmez).

    insulate: {"kind": "wall"|"roof"|"floor", "thickness_m", "conductivity"}  -> o türdeki her elemana katman eklenir
    window:   {"u_new"}                                                     -> pencerelerin U değeri
    airtight: {"ach_new"}                                                   -> hava değişimi
    boiler:   {"eta_new"}                                                   -> sistem verimi"""
    new = {**env, "elements": [dict(e) for e in env["elements"]]}
    for m in measures:
        t = m["type"]
        if t == "insulate":
            r_add = float(m["thickness_m"]) / float(m["conductivity"])
            for e in new["elements"]:
                if e.get("kind") == m["kind"]:
                    flow = e.get("heat_flow") or DEFAULT_FLOW.get(e.get("kind"), "horizontal")
                    r_old = 1.0 / u_value(e)
                    e["u"] = 1.0 / (r_old + r_add)
                    e.pop("layers", None)
                    e["heat_flow"] = flow
        elif t == "window":
            for e in new["elements"]:
                if e.get("kind") == "window":
                    e["u"] = float(m["u_new"])
                    e.pop("layers", None)
        elif t == "airtight":
            new["ach"] = min(float(new["ach"]), float(m["ach_new"]))
        elif t == "boiler":
            new["eta"] = max(float(new["eta"]), float(m["eta_new"]))
        else:
            raise EnvelopeError(f"bilinmeyen önlem: {t}")
    return new


def measure_cost(env: dict, m: dict) -> float | None:
    """Önlemin yatırım bedeli: alan bazlı (₺/m²) ya da sabit (₺). Bedel girilmemişse None (uydurulmaz)."""
    if m.get("cost") is not None:
        return float(m["cost"])
    if m.get("cost_per_m2") is None:
        return None
    kind = m.get("kind") if m["type"] == "insulate" else ("window" if m["type"] == "window" else None)
    if kind is None:
        return None
    return float(m["cost_per_m2"]) * sum(float(e["area"]) for e in env["elements"] if e.get("kind") == kind)


def measure_label(m: dict) -> str:
    if m["type"] == "insulate":
        return f"{KINDS.get(m['kind'], m['kind'])} yalıtımı {float(m['thickness_m']) * 100:.0f} cm".replace(".", ",")
    if m["type"] == "window":
        return f"Pencere U={float(m['u_new']):.2f}".replace(".", ",")
    if m["type"] == "airtight":
        return f"Sızdırmazlık n={float(m['ach_new']):.2f} 1/h".replace(".", ",")
    return f"Kazan η={float(m['eta_new']):.2f}".replace(".", ",")


def annual_delivered(env: dict, hdd_year: float) -> float:
    return heat_loss(env).h_total * hdd_year * 24 / 1000 / float(env["eta"]) * usage_factor(env)


@dataclass
class PackageResult:
    labels: list[str]
    delivered_kwh: float               # fizik modeli (yıllık, normal yıl HDD ile)
    reduction: float                   # 1 − E_yeni / E_mevcut
    capex: float | None
    sum_of_singles: float | None = None   # tek tek etkilerin toplamı (etkileşimi göstermek için)


def evaluate_packages(env: dict, measures: list[dict], hdd_year: float, max_combo: int = 4) -> list[PackageResult]:
    """Her önlem tek başına + (en fazla max_combo'lu) tüm kombinasyonlar. Birleşik etki fizikten hesaplanır (toplanmaz)."""
    base = annual_delivered(env, hdd_year)
    if base <= 0:
        raise EnvelopeError("mevcut durumda ısıtma ihtiyacı sıfır (HDD ya da ısı kaybı sıfır)")
    singles = {}
    out = []
    for r in range(1, min(max_combo, len(measures)) + 1):
        for combo in combinations(range(len(measures)), r):
            ms = [measures[i] for i in combo]
            e = annual_delivered(apply_measures(env, ms), hdd_year)
            red = 1 - e / base
            costs = [measure_cost(env, m) for m in ms]
            capex = None if any(c is None for c in costs) else sum(costs)
            res = PackageResult([measure_label(m) for m in ms], e, red, capex)
            if r == 1:
                singles[combo[0]] = red
            else:
                res.sum_of_singles = sum(singles[i] for i in combo)
            out.append(res)
    return out


def insulation_for_target(element: dict, u_target: float, conductivity: float, step_m: float = 0.01) -> float | None:
    """U_target'a inmek için gereken yalıtım kalınlığı [m], step_m'ye yukarı yuvarlanır. Zaten sağlıyorsa None."""
    u_now = u_value(element)
    if u_target <= 0 or u_now <= u_target:
        return None
    d = conductivity * (1 / u_target - 1 / u_now)
    return math.ceil(d / step_m - 1e-9) * step_m


def auto_measures(env: dict, targets: dict, conductivity: float | None, eta_new: float | None = None,
                  ach_new: float | None = None, costs: dict | None = None) -> list[dict]:
    """Binaya özgü önlem listesi: hedef U'yu (KULLANICI girer; TS 825 sınır değerleri doğrulanmadığı için varsayılan yok)
    aşan her eleman türü için gereken yalıtım kalınlığı; pencere hedefi aşılırsa pencere değişimi; isteğe bağlı kazan ve sızdırmazlık."""
    costs = costs or {}
    out = []
    for kind in ("wall", "roof", "floor"):
        tgt = targets.get(kind)
        if not tgt or not conductivity:
            continue
        els = [e for e in env["elements"] if e.get("kind") == kind]
        need = [insulation_for_target(e, tgt, conductivity) for e in els]
        need = [d for d in need if d]
        if need:
            out.append({"type": "insulate", "kind": kind, "thickness_m": max(need), "conductivity": conductivity,
                        "cost_per_m2": costs.get(kind)})
    wt = targets.get("window")
    if wt and any(u_value(e) > wt for e in env["elements"] if e.get("kind") == "window"):
        out.append({"type": "window", "u_new": wt, "cost_per_m2": costs.get("window")})
    if ach_new and env.get("ach") and float(ach_new) < float(env["ach"]):
        out.append({"type": "airtight", "ach_new": ach_new, "cost": costs.get("airtight")})
    if eta_new and env.get("eta") and float(eta_new) > float(env["eta"]):
        out.append({"type": "boiler", "eta_new": eta_new, "cost": costs.get("boiler")})
    return out


# ---------------------------------------------------------------- bina raporu (UI ve asistan için tek çağrı)

@dataclass
class PhysicsReport:
    ok: bool
    missing: list[str] = field(default_factory=list)
    loss: HeatLoss | None = None
    hdd_year: float = 0.0                       # normal yıl HDD (tam yılların ortalaması)
    model_kwh_year: float = 0.0                 # model: normal yıl teslim edilen ısıtma yakıtı
    calibration: Calibration | None = None
    inverse_hlc: float | None = None            # ölçümden etkin H [W/K]
    measures: list[dict] = field(default_factory=list)
    packages: list[PackageResult] = field(default_factory=list)
    measured_gas_year: float = 0.0
    note: str = ""


def normal_year_hdd(hdd: dict, years: int = 10) -> float:
    by: dict[int, dict[int, float]] = {}
    for (y, m), v in hdd.items():
        by.setdefault(y, {})[m] = v
    full = sorted(y for y, ms in by.items() if len(ms) == 12)[-years:]
    return sum(sum(by[y].values()) for y in full) / len(full) if full else 0.0


def building_report(env: dict, gas_monthly: dict, dd: dict, gas_slope: float | None = None) -> PhysicsReport:
    """env: kabuk girdisi (+ isteğe bağlı "targets", "insulation_lambda", "eta_new", "ach_new", "costs");
    gas_monthly: (yıl, ay) -> ölçülen gaz kWh; dd: weather tablosu biçimi; gas_slope: weather_norm'dan kWh/HDD."""
    miss = validate(env) if env else ["Kabuk verisi girilmedi"]
    if miss:
        return PhysicsReport(False, miss, note="Fizik modeli için eksik girdiler var.")
    hdd = hdd_from_weather(dd or {})
    rep = PhysicsReport(True, loss=heat_loss(env))
    rep.hdd_year = normal_year_hdd(hdd)
    if rep.hdd_year <= 0:
        rep.ok = False
        rep.missing = ["Derece-gün verisi (konum + internet ile indirilir)"]
        rep.note = "Hava verisi olmadan yıllık ihtiyaç hesaplanamaz; ısı kaybı dağılımı yine de gösterilir."
        return rep
    rep.model_kwh_year = annual_delivered(env, rep.hdd_year)
    rep.calibration = calibrate(env, gas_monthly, hdd)
    if gas_slope and gas_slope > 0:
        rep.inverse_hlc = effective_hlc_from_slope(gas_slope, float(env["eta"]))
    full_years: dict[int, float] = {}
    for (y, _m), v in gas_monthly.items():
        full_years[y] = full_years.get(y, 0.0) + v
    rep.measured_gas_year = full_years[max(full_years)] if full_years else 0.0
    rep.measures = auto_measures(env, env.get("targets") or {}, env.get("insulation_lambda"), env.get("eta_new"),
                                 env.get("ach_new"), env.get("costs"))
    if rep.measures:
        rep.packages = evaluate_packages(env, rep.measures, rep.hdd_year)
    else:
        rep.note = "Otomatik önlem üretmek için hedef U değerlerini ve yalıtım ısı iletkenliğini (λ) girin."
    return rep


def calibrated_saving_kwh(rep: PhysicsReport, pkg: PackageResult) -> float:
    """Paket tasarrufu, ölçülen yıllık gaz üzerinden (model yalnız göreli etkiyi verir). Ölçüm yoksa model değeri."""
    base = rep.measured_gas_year if rep.measured_gas_year > 0 else rep.model_kwh_year
    return base * pkg.reduction


# ---------------------------------------------------------------- HIZLI KURULUM (minimum veri)
# Kullanıcıya yalnız 5 basit soru sorulur; gerisi bina bilgisinden (alan, kat) türetilir ve faturayla kalibre edilir.
# Her tipik değer evidence.py'de kaynağı ve düzeyiyle listelenir; "Bilmiyorum/Yok" cevaplı bileşenler ölçülen
# doğalgazdan (ters model) ölçeklenir, böylece mutlak seviye uydurulmaz, faturadan gelir.

STOREY_HEIGHT_M = 3.0                                    # varsayım
WINDOW_RATIO = {"Az": 0.15, "Orta": 0.25, "Çok": 0.40}    # cephe içinde pencere payı, varsayım
WINDOW_U = {"Tek cam": 4.63, "Çift cam (ısıcam)": 2.56, "Low-E çift cam": 1.80}   # Altun vd. 2020, Tablo 5 (ikincil)
# TS 825:2008 sınır değerleri, 2. bölge (Altun vd. 2020 Tablo 1 aktarımı, ikincil): "yalıtımlı" cevabı için
INSULATED_U = {"wall": 0.60, "roof": 0.40, "floor": 0.60}
# Yalıtımsız ilk tahmin (faturayla kalibre edilir): 2 cm sıva + 19 cm yatay delikli tuğla (λ 0,45) + 2 cm sıva;
# betonarme döşeme/tavan 15 cm (λ 2,5) + 5 cm şap (λ 1,4). Katman değerleri VARSAYIM.
UNINSULATED_LAYERS = {"wall": [[0.02, 0.87], [0.19, 0.45], [0.02, 0.87]],
                      "roof": [[0.15, 2.5], [0.05, 1.4]], "floor": [[0.15, 2.5], [0.05, 1.4]]}
SYSTEM_ETA = {"Eski kazan (15+ yıl)": 0.75, "Standart kazan": 0.85, "Yoğuşmalı kazan": 0.95}   # mevsimsel, varsayım
ACH_INITIAL = 0.5                                        # 1/h ilk tahmin, varsayım; faturayla kalibre edilir
# Otomatik paket hedefleri: TS 825:2008 3. bölge sınırları (ikincil) ve Low-E cam; yalıtım λ = 0,035 (varsayım)
QUICK_TARGETS = {"wall": 0.50, "roof": 0.30, "window": 1.80}
QUICK_LAMBDA = 0.035
QUICK_ETA_NEW = 0.95
CAL_BOUNDS = (0.3, 3.0)                                  # bilinmeyen bileşen ölçek katsayısının makul aralığı
# İşletme düzeni -> işletme katsayısı (derece-gün ihtiyacının harcanan payı). VARSAYIM: sürekli ısıtma ile aralıklı/kısmi
# ısıtma arasındaki farkın kaba bir ilk tahmini; faturadan kalibrasyonda düzeltilir. EN ISO 13790 aralıklı ısıtma
# düzeltmesinin fikrine dayanır, katsayılar o standarttan alınmadı.
SCHEDULE_USAGE = {"Sürekli (7/24)": 1.0, "Mesai saatleri": 0.75, "Kısmi / seyrek": 0.5}
SCHEDULE_BY_USE = {"Konut": "Sürekli (7/24)", "Otel": "Sürekli (7/24)", "Hastane": "Sürekli (7/24)", "Ofis": "Mesai saatleri",
                   "Okul": "Mesai saatleri", "Ticari / AVM": "Mesai saatleri", "Sanayi": "Mesai saatleri", "Karma": "Mesai saatleri"}
USAGE_MIN = 0.15                                         # faturadan türetilen işletme katsayısının alt sınırı (sağduyu)

QUESTIONS = {
    "wall": ("Dış duvarda ısı yalıtımı (mantolama) var mı?", ["Bilmiyorum", "Yok", "Var"]),
    "roof": ("Çatıda / son kat tavanında yalıtım var mı?", ["Bilmiyorum", "Yok", "Var"]),
    "window": ("Pencereler nasıl?", ["Bilmiyorum"] + list(WINDOW_U)),
    "system": ("Isıtma sistemi?", ["Bilmiyorum"] + list(SYSTEM_ETA)),
    "glazing": ("Cephede pencere oranı?", list(WINDOW_RATIO)),
    "schedule": ("Bina nasıl ısıtılıyor?", ["Bilmiyorum"] + list(SCHEDULE_USAGE)),
}


@dataclass
class QuickResult:
    env: dict
    calibrated: bool
    scale: float | None
    estimated: list[str]               # tahmini (tipik/kalibre) bileşenler
    note: str


def _geometry(area_m2: float, floors: int) -> dict:
    floors = max(int(floors or 1), 1)
    foot = area_m2 / floors
    side = math.sqrt(foot)
    facade = 4 * side * STOREY_HEIGHT_M * floors
    return {"footprint": foot, "facade": facade, "volume": area_m2 * STOREY_HEIGHT_M}


def quick_envelope(area_m2: float, floors: int, answers: dict, h_eff: float | None = None,
                   use_type: str | None = None) -> QuickResult:
    """Cevaplar + alan/kat -> kabuk sözlüğü. h_eff (faturadan etkin ısı kaybı, W/K) verilirse bilinmeyen/yalıtımsız
    bileşenler ve hava değişimi, H × işletme katsayısı = h_eff olacak biçimde ölçeklenir. Ölçek alt sınıra dayanırsa
    (fatura tipik kabuğun öngördüğünden çok düşük) kalan fark işletme katsayısına yazılır ve söylenir."""
    if area_m2 <= 0:
        raise EnvelopeError("Brüt alan girilmemiş")
    g = _geometry(area_m2, floors)
    ratio = WINDOW_RATIO.get(answers.get("glazing") or "Orta", WINDOW_RATIO["Orta"])
    win_area = g["facade"] * ratio
    est: list[str] = ["Geometri (kare plan, 3 m kat yüksekliği)", "Pencere alanı"]
    elements, unknown = [], []
    for kind, area in (("wall", g["facade"] - win_area), ("roof", g["footprint"]), ("floor", g["footprint"])):
        ans = answers.get(kind) if kind != "floor" else "Bilmiyorum"
        el = {"name": KINDS[kind], "kind": kind, "area": round(area, 1), "heat_flow": DEFAULT_FLOW[kind]}
        if ans == "Var":
            el["u"] = INSULATED_U[kind]
        else:
            el["layers"] = [list(x) for x in UNINSULATED_LAYERS[kind]]
            unknown.append(len(elements))
            est.append(KINDS[kind])
        elements.append(el)
    wu = WINDOW_U.get(answers.get("window") or "")
    elements.append({"name": "Pencere", "kind": "window", "area": round(win_area, 1), "u": wu or WINDOW_U["Çift cam (ısıcam)"]})
    if wu is None:
        unknown.append(len(elements) - 1)
        est.append("Pencere U")
    eta = SYSTEM_ETA.get(answers.get("system") or "", SYSTEM_ETA["Standart kazan"])
    sched = answers.get("schedule")
    if sched not in SCHEDULE_USAGE:
        sched = SCHEDULE_BY_USE.get(use_type or "", "Sürekli (7/24)")
        est.append(f"İşletme düzeni ({sched.lower()}, kullanım tipinden)")
    usage = SCHEDULE_USAGE[sched]
    env = {"volume_m3": round(g["volume"], 0), "ach": ACH_INITIAL, "eta": eta, "elements": elements,
           "targets": dict(QUICK_TARGETS), "insulation_lambda": QUICK_LAMBDA,
           "eta_new": QUICK_ETA_NEW if eta < QUICK_ETA_NEW else None, "quick": dict(answers), "usage": usage}
    est.append("Hava değişimi")
    if not h_eff or h_eff <= 0:
        return QuickResult(env, False, None, est, "Faturayla kalibre edilmedi (konum, hava verisi ve 12+ ay doğalgaz gerekir): tipik değerler kullanıldı.")
    hl = heat_loss(env)
    known = hl.h_tr - sum(hl.by_element[i][4] for i in unknown)
    flexible = hl.h_total - known
    if flexible <= 0:
        return QuickResult(env, False, None, est, "Ölçeklenecek bilinmeyen bileşen yok.")
    target = h_eff / usage
    k = (target - known) / flexible
    lo, hi = CAL_BOUNDS
    clipped = min(max(k, lo), hi)
    for i in unknown:
        e = elements[i]
        e["u"] = u_value(e) * clipped
        e.pop("layers", None)
    env["ach"] = env["ach"] * clipped
    c = lambda v: f"{v:.2f}".replace(".", ",")
    if k == clipped:
        note = f"Bilinmeyen bileşenler faturadan ölçeklendi (katsayı {c(clipped)}, işletme katsayısı {c(usage)})."
    elif k < lo:
        h_now = heat_loss(env).h_total
        env["usage"] = max(min(h_eff / h_now, 1.0), USAGE_MIN)
        note = (f"Fatura, bu alan ve kabuk için beklenenden çok düşük: kabuk alt sınıra kadar ölçeklendi (katsayı {c(lo)}), kalan fark "
                f"işletme katsayısına yazıldı ({c(usage)} → {c(env['usage'])}). Bina kısmen ya da aralıklı ısıtılıyor olabilir "
                "(laboratuvar, salon, mesai dışı kapalı) ya da brüt alan fazla girilmiş olabilir. Önlemlerin göreli etkisi değişmez.")
    else:
        note = (f"Fatura tipik değerlerden çok yüksek (katsayı {c(k)}, {c(hi)} ile sınırlandı): doğalgazda sıcak su/pişirme olabilir "
                "ya da cevaplar gözden geçirilmeli.")
    return QuickResult(env, True, clipped, est, note)


# ---- ölçülen kazan verimiyle kazan değişimi tasarrufu (öneri kataloğundaki BOILER için) ------------------------------
BOILER_ETA_NEW = 0.886            # yoğuşmalı kazanın sahada ölçülen ortalama verimi (MnCEE, 12 bina; ikincil)
SEASONAL_GAP = (0.0, 0.05, 0.10)  # baca gazı (yanma) verimi − mevsimsel verim: alt / tipik / üst. VARSAYIM: yanma verimi
                                  # anlık ölçümdür, devreye girip çıkma ve bekleme kayıplarını içermez.


def boiler_saving_measured(eta_combustion: float) -> tuple[float, float, float]:
    """Ölçülen yanma verimi -> kazanı yoğuşmalıyla değiştirmenin gaz tasarrufu (düşük, tipik, yüksek), 0-0,9 aralığında.
    tasarruf = 1 − η_eski,mevsimsel / η_yeni ; η_eski,mevsimsel = η_yanma − fark."""
    out = []
    for gap in SEASONAL_GAP:
        eta_old = max(0.3, float(eta_combustion) - gap)
        out.append(min(0.9, max(0.0, 1 - eta_old / BOILER_ETA_NEW)))
    return out[0], out[1], out[2]
