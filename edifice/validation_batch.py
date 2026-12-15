"""Toplu doğrulama hattı: bir veri setindeki TÜM binalar için tek adımda
veri kalitesi -> zaman içinde model sınaması (eğitim/doğrulama/test) -> binalar arası birini-dışarıda-bırak -> özet -> Excel.

Amaç: gerçek veri (ör. kurum sayaç tabloları) geldiğinde "model gerçek binalarda ne kadar sapıyor?" sorusunun cevabını
bina bina ve toplu olarak tek komutla üretmek. Hesap yapmaz, mevcut motorları çağırır (`model_check`, `quality`);
eşikler `engine/mv.py` ile aynıdır (aylık CV(RMSE) ≤ %15, |NMBE| ≤ %5; ASHRAE aktarımı, ikincil).

Gizlilik: rapor yalnız kullanıcının bilgisayarına yazılır; veri ya da rapor repoya konmaz.
UI'dan bağımsızdır; komut satırı: `python tools/validate_dataset.py`."""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import date

from .engine.mv import CVRMSE_LIMIT, NMBE_LIMIT
from .model_check import UTIL_LABEL, PortfolioResult, TemporalResult, portfolio_loo, temporal
from .models import UtilityType
from .quality import assess


@dataclass
class BuildingRow:
    name: str
    use_type: str
    area_m2: float
    quality_score: float | None
    quality_level: str
    quality_issues: int
    eui: float | None
    has_weather: bool
    results: dict[UtilityType, TemporalResult] = field(default_factory=dict)
    error: str = ""

    def test_of(self, u: UtilityType):
        r = self.results.get(u)
        return r.scores[-1] if r and r.ok and r.scores else None


@dataclass
class UtilitySummary:
    utility: UtilityType
    n_tested: int
    n_passed: int
    n_annual_ok: int                    # |NMBE| ≤ eşik (yıllık toplam tuttu)
    median_cv: float | None
    median_abs_nmbe: float | None
    p90_cv: float | None
    n_steps: int                        # hava dışı kalıcı değişim bulunan bina sayısı

    @property
    def pass_rate(self) -> float | None:
        return self.n_passed / self.n_tested if self.n_tested else None


@dataclass
class BatchReport:
    created: str
    rows: list[BuildingRow]
    summaries: dict[UtilityType, UtilitySummary]
    portfolio: PortfolioResult
    notes: list[str] = field(default_factory=list)


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def run(projects: list, weather_by_index: dict[int, dict] | None = None) -> BatchReport:
    """projects: Project listesi; weather_by_index: liste sırası -> monthly_degree_days sözlüğü (yoksa zaman sınaması
    yapılamaz ve nedeni yazılır). Bir binadaki hata diğerlerini durdurmaz."""
    weather_by_index = weather_by_index or {}
    rows: list[BuildingRow] = []
    for i, p in enumerate(projects):
        b = p.building
        row = BuildingRow(b.name, b.use_type, b.floor_area_m2, None, "-", 0, None, bool(weather_by_index.get(i)))
        try:
            q = assess(p)
            row.quality_score, row.quality_level, row.quality_issues = q.score, q.level, len(q.issues)
        except Exception as ex:                       # noqa: BLE001 - toplu çalışmada tek bina hatası raporlanır
            row.error = f"Veri kalitesi hesaplanamadı: {ex}"
        try:
            row.eui = p.kpis().eui_kwh_m2
        except (ValueError, ZeroDivisionError) as ex:
            row.error = (row.error + " " if row.error else "") + f"KPI yok: {ex}"
        try:
            for r in temporal(p, weather_by_index.get(i) or {}):
                row.results[r.utility] = r
        except Exception as ex:                       # noqa: BLE001
            row.error = (row.error + " " if row.error else "") + f"Model sınaması başarısız: {ex}"
        rows.append(row)

    summaries = {}
    for u in (UtilityType.GAS, UtilityType.ELECTRICITY):
        tests = [(r, r.test_of(u)) for r in rows]
        tests = [(r, t) for r, t in tests if t is not None and t.stats is not None]
        cvs = [t.stats.cv_rmse for _, t in tests]
        nm = [abs(t.stats.nmbe) for _, t in tests]
        summaries[u] = UtilitySummary(
            u, len(tests), sum(1 for _, t in tests if t.passed), sum(1 for v in nm if v <= NMBE_LIMIT),
            statistics.median(cvs) if cvs else None, statistics.median(nm) if nm else None, _pct(cvs, 0.9),
            sum(1 for r, _ in tests if r.results[u].steps))
    # model_check.portfolio_loo alanı 0 olan binada KPI'yı çağırınca ZeroDivisionError atıyor: önce ayıkla
    portfolio = portfolio_loo([p for p in projects if p.building.floor_area_m2 > 0])

    notes = [f"Kabul ölçütü (aylık, hiç görülmemiş test yılı): CV(RMSE) ≤ %{CVRMSE_LIMIT * 100:.0f} ve |NMBE| ≤ %{NMBE_LIMIT * 100:.0f} "
             "(ASHRAE aktarımı, ikincil kaynak; Guideline 14 metni okunmadı)."]
    no_w = sum(1 for r in rows if not r.has_weather)
    if no_w:
        notes.append(f"{no_w} binada hava verisi yok: zaman içinde sınama yapılamadı (bina konumu ve hava önbelleği gerekir).")
    low = sum(1 for r in rows if r.quality_level == "Düşük")
    if low:
        notes.append(f"{low} binanın veri güvenilirliği düşük: bu binalardaki sapma veri hatasından kaynaklanıyor olabilir.")
    return BatchReport(date.today().isoformat(), rows, summaries, portfolio, notes)


def summary_text(rep: BatchReport) -> str:
    lines = [f"Toplu doğrulama ({rep.created}): {len(rep.rows)} bina."]
    for u, s in rep.summaries.items():
        if not s.n_tested:
            lines.append(f"{UTIL_LABEL[u]}: sınanabilen bina yok.")
            continue
        lines.append(
            f"{UTIL_LABEL[u]}: {s.n_tested} binada test yılı; ölçütü geçen {s.n_passed} (%{100 * s.pass_rate:.0f}), "
            f"yıllık toplamı tutan {s.n_annual_ok}; medyan CV(RMSE) %{100 * s.median_cv:.1f}, "
            f"medyan |NMBE| %{100 * s.median_abs_nmbe:.1f}, P90 CV(RMSE) %{100 * s.p90_cv:.1f}; "
            f"hava dışı kalıcı değişim {s.n_steps} binada.")
    lines.append(rep.portfolio.note)
    lines.extend(rep.notes)
    return "\n".join(lines)


def write_xlsx(rep: BatchReport, path: str) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    head = PatternFill("solid", fgColor="0B3D2E")
    bad = PatternFill("solid", fgColor="FBE3E6")
    good = PatternFill("solid", fgColor="DDF7EC")
    wb = Workbook()
    ws = wb.active
    ws.title = "Özet"
    for line in summary_text(rep).split("\n"):
        ws.append([line])
    ws.column_dimensions["A"].width = 140

    def table(title, header, rows, widths, flag_col=None):
        t = wb.create_sheet(title)
        t.append(header)
        for c in t[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), head
        for r in rows:
            t.append(r)
            if flag_col is not None and r[flag_col] in ("Geçti", "Kaldı"):
                t.cell(t.max_row, flag_col + 1).fill = good if r[flag_col] == "Geçti" else bad
        for i, w in enumerate(widths):
            t.column_dimensions[chr(65 + i)].width = w
        t.freeze_panes = "A2"

    rows = []
    for r in rep.rows:
        for u in (UtilityType.GAS, UtilityType.ELECTRICITY):
            res = r.results.get(u)
            t = r.test_of(u)
            st = t.stats if t else None
            rows.append([
                r.name, r.use_type, UTIL_LABEL[u], r.quality_level,
                round(r.quality_score, 0) if r.quality_score is not None else None,
                round(r.eui, 1) if r.eui else None,
                ", ".join(str(y) for y in t.years) if t else "",
                round(100 * st.cv_rmse, 1) if st else None, round(100 * st.nmbe, 1) if st else None,
                round(res.r2, 2) if res and res.ok else None,
                ("Geçti" if t.passed else "Kaldı") if t else "Sınanamadı",
                len(res.steps) if res and res.ok else None,
                (res.note if res else "") + (f" {r.error}" if r.error else ""),
            ])
    table("Bina bazında", ["Bina", "Kullanım", "Enerji", "Veri güv.", "Puan", "EUI kWh/m²", "Test yılı",
                           "CV(RMSE) %", "NMBE %", "R² (eğitim)", "Sonuç", "Basamak", "Not"],
          rows, [28, 12, 10, 10, 7, 11, 10, 11, 9, 10, 11, 9, 90], flag_col=10)

    if rep.portfolio.ok:
        table("Binalar arası", ["Bina", "Kullanım", "EUI ölçülen", "Portföy medyanı tahmini", "Hata %",
                                "Genel kıyas", "Hata %"],
              [[x.name, x.use_type, round(x.eui, 1), round(x.pred_portfolio, 1), round(100 * x.err_portfolio, 1),
                round(x.pred_benchmark, 1), round(100 * x.err_benchmark, 1)] for x in rep.portfolio.rows],
              [28, 12, 12, 20, 9, 12, 9])
    wb.save(path)
    return path
