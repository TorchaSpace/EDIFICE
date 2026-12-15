"""Raporlar > Model doğrulama: uygulamanın tahminleri gerçek veride ne kadar tutuyor (zaman içinde ve binalar arasında)."""
from __future__ import annotations

from .. import model_check as mc
from .pages import _clear_layout, _fit_height, _page, _set_row, _table
from .widgets import AMBER, G, RED, Panel, fmt, header, muted

UNIT = "kWh"


def _pct(x: float) -> str:
    return f"%{fmt(x * 100, 0)}"


class ValidationPage:
    def __init__(self, project, all_projects, forecasts=None):
        self.project = project
        self.all_projects = all_projects            # () -> {id: Project}
        self.forecasts = forecasts or (lambda: [])  # () -> [Forecast] (kilitli tahminler)
        self.dd: dict = {}
        self.widget, lay = _page()
        lay.addWidget(header("Doğrulama", "Model doğrulama",
                             "Tahminler, modelin hiç görmediği veriyle sınanır: aynı binanın sonraki yılları ve portföydeki diğer binalar. "
                             "Ölçüt: aylık CV(RMSE) ≤ %15 ve |NMBE| ≤ %5 (ASHRAE aktarımı). Bu sıkı bir eşiktir: 1.086 gerçek binada (BDG2) "
                             "aynı model elektrikte binaların %38'inde geçti, medyan aylık sapma %12,5. 'Geçmedi' modelin bozuk olduğu anlamına gelmez; "
                             "çoğunlukla binada hava dışı bir değişim vardır."))
        self.tp = Panel("Zaman içinde · bu bina", "Hava modeli ilk yıllarla kurulur; sondan bir önceki yıl doğrulama, son yıl test")
        lay.addWidget(self.tp)
        self.pp = Panel("Binalar arası · portföy", "Her bina, onu görmeyen modelle tahmin edilir (birini dışarıda bırak)")
        lay.addWidget(self.pp)
        self.fp = Panel("İleriye dönük · kilitli tahminler",
                        "Uygulama gelecek 3 ayın tüketimini fatura gelmeden kaydeder ve bir daha değiştirmez; fatura gelince burada karşılaştırılır.")
        lay.addWidget(self.fp)
        self.render()

    def set_dd(self, dd: dict):
        self.dd = dd or {}
        self.render_temporal()
        self.render_forecasts()

    def render(self):
        self.render_temporal()
        self.render_portfolio()
        self.render_forecasts()

    def render_forecasts(self):
        from ..engine import forecast_track as ft
        _clear_layout(self.fp.lay)
        fs = self.forecasts()
        if not fs:
            self.fp.lay.addWidget(muted("Henüz kilitli tahmin yok. Bina konumu ve en az 12 ay tüketim + hava verisi olunca, "
                                        "hava verisi yüklendiğinde otomatik oluşur."))
            return
        checks = ft.check(fs, self.project, self.dd)
        self.fp.lay.addWidget(muted(ft.summary(checks)))
        done = {(c.f.utility, c.f.year, c.f.month): c for c in checks}
        t = _table(["Ay", "Enerji türü", "Tahmin (kilit tarihi)", "%95 aralık", "Gerçekleşen", "Hata", "Gerçek havayla", "Kilit kodu"], left_cols=2)
        t.setRowCount(len(fs))
        for i, f in enumerate(fs):
            c = done.get((f.utility, f.year, f.month))
            row = [f"{f.month:02d}.{f.year}", mc.UTIL_LABEL[f.utility], f"{fmt(f.predicted / 1000, 1)} MWh ({f.created})",
                   f"{fmt(f.lo / 1000, 1)} – {fmt(f.hi / 1000, 1)}",
                   f"{fmt(c.actual / 1000, 1)} MWh" if c else "bekleniyor",
                   (f"{'+' if c.err >= 0 else ''}{fmt(c.err * 100, 0)}%") if c else "—",
                   f"{fmt(c.weather_pred / 1000, 1)} MWh" if c and c.weather_pred else "—", f.digest]
            _set_row(t, i, row, left_cols=2, colors={5: (G if c.inside else RED)} if c else {})
        _fit_height(t, len(fs))
        self.fp.lay.addWidget(t)

    def render_temporal(self):
        _clear_layout(self.tp.lay)
        for res in mc.temporal(self.project, self.dd):
            label = mc.UTIL_LABEL[res.utility]
            if not res.ok:
                self.tp.lay.addWidget(muted(f"{label}: {res.note}"))
                continue
            a, b, c = res.coef
            self.tp.lay.addWidget(muted(f"{label}: aylık = {fmt(a)} + {fmt(b, 1)}·HDD" + (f" + {fmt(c, 1)}·CDD" if c else "") +
                                        f" {UNIT} (eğitim R² {fmt(res.r2, 2)})"))
            t = _table(["Küme", "Yıllar", "Ölçülen", "Tahmin", "CV(RMSE)", "NMBE", "Ölçüt"], left_cols=2)
            t.setRowCount(len(res.scores))
            for i, s in enumerate(res.scores):
                ok = s.passed
                _set_row(t, i, [s.name, ", ".join(map(str, s.years)), f"{fmt(s.actual / 1000)} MWh", f"{fmt(s.predicted / 1000)} MWh",
                                _pct(s.stats.cv_rmse), f"{'+' if s.stats.nmbe >= 0 else ''}{fmt(s.stats.nmbe * 100, 1)}%",
                                "✓ sağladı" if ok else "✗ aşıldı"], left_cols=2, colors={6: G if ok else (AMBER if s.name == "Eğitim" else RED)})
            _fit_height(t, len(res.scores))
            self.tp.lay.addWidget(t)
            self.tp.lay.addWidget(muted(res.note))

    def render_portfolio(self):
        _clear_layout(self.pp.lay)
        res = mc.portfolio_loo(list(self.all_projects().values()))
        self.pp.lay.addWidget(muted(res.note))
        if not res.ok:
            return
        rows = sorted(res.rows, key=lambda r: -abs(r.err_portfolio))
        t = _table(["Bina", "Kullanım", "Ölçülen EUI", "Portföy tahmini", "Hata", "Genel kıyas", "Hata"], left_cols=2)
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            col = lambda e: G if abs(e) <= 0.25 else (AMBER if abs(e) <= 0.5 else RED)
            _set_row(t, i, [r.name, r.use_type, fmt(r.eui), fmt(r.pred_portfolio), f"{'+' if r.err_portfolio >= 0 else ''}{fmt(r.err_portfolio * 100)}%",
                            fmt(r.pred_benchmark), f"{'+' if r.err_benchmark >= 0 else ''}{fmt(r.err_benchmark * 100)}%"],
                     left_cols=2, colors={4: col(r.err_portfolio), 6: col(r.err_benchmark)})
        _fit_height(t, len(rows))
        self.pp.lay.addWidget(t)
        self.pp.lay.addWidget(muted("EUI kWh/m²·yıl. Elektriği ya da gazı eksik binaların EUI'si eksik veriyle hesaplanır; "
                                    "o binalarda hata büyük çıkar ve kalite uyarısı görünür."))
