from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QSizePolicy, QSlider, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..engine.rating import CLASS_COLORS, CLASSES, z_of
from ..engine.relevance import LABELS as FIT_LABELS
from ..models import UtilityType
from ..service import Project
from .charts import AreaChart, BarChart, CashFlowChart, ClassScale, PercentileBar
from .forms import SmoothSelectTable
from .widgets import (SmoothScrollArea, AMBER, G, GRADE_COLORS, INDIGO, MUTED, RED, SUB, Card, Gauge, Panel, ScoreBar, badge, fmt,
                      fmt_years, header, muted, qfont, score_color, section)

UTILITY_NAMES = {UtilityType.ELECTRICITY: "Elektrik", UtilityType.GAS: "Doğalgaz", UtilityType.WATER: "Su"}
MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


def _pct(part: float, whole: float, default: float = 0.0) -> float:
    """100·part/whole; payda sıfırsa (ör. hiç elektrik/doğalgaz verisi olmayan bina) çökmek yerine default."""
    return 100.0 * part / whole if whole else default


def _page() -> tuple[QScrollArea, QVBoxLayout]:
    inner = QWidget()
    inner.setObjectName("page")
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(32, 26, 32, 36)
    lay.setSpacing(18)
    area = SmoothScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(inner)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return area, lay


def area_chart(categories, groups, scale=1.0, decimals=0, colors=None, unit="", min_h=170):
    return AreaChart(categories, groups, scale=scale, decimals=decimals, colors=colors, unit=unit, min_h=min_h)


def bar_chart(categories, groups, scale=1.0, decimals=0, colors=None, unit="", min_h=170):
    return BarChart(categories, groups, scale=scale, decimals=decimals, colors=colors, unit=unit, min_h=min_h)


def _table(headers: list[str], left_cols: int = 1) -> QTableWidget:
    t = SmoothSelectTable(0, len(headers))
    t.setHorizontalHeaderLabels([h.upper() for h in headers])
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setShowGrid(False)
    t.setFocusPolicy(Qt.NoFocus)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(46)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    t.horizontalHeader().setHighlightSections(False)
    for c in range(len(headers)):
        t.horizontalHeaderItem(c).setTextAlignment((Qt.AlignLeft if c < left_cols else Qt.AlignRight) | Qt.AlignVCenter)
    return t


def _set_row(t, r, values, left_cols=1, colors=None, mono_from=2):
    for c, v in enumerate(values):
        it = QTableWidgetItem(v)
        it.setTextAlignment((Qt.AlignLeft if c < left_cols else Qt.AlignRight) | Qt.AlignVCenter)
        if c >= mono_from:
            it.setFont(qfont(13, mono=True))
        if c == 0:
            f = qfont(13, 700)
            it.setFont(f)
        if colors and c in colors:
            it.setForeground(QColor(colors[c]))
            f = it.font()
            f.setBold(True)
            it.setFont(f)
        t.setItem(r, c, it)


def _fit_height(t: QTableWidget, rows: int):
    t.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    t.setFixedHeight(48 + 46 * rows)


def _years(project, now: list, prev: list) -> dict:
    """Önceki yıl verisi yoksa tek seri döndürür (sıfır çizgisi göstermez)."""
    groups = {str(project.year): now}
    if project.previous_year() is not None:
        groups[str(project.year - 1)] = prev
    return groups


EVIDENCE_LABEL = {"birincil": "Kaynak okundu", "özet": "Özet okundu", "ikincil": "İkincil", "varsayım": "Varsayım"}
EVIDENCE_COLOR = {"birincil": G, "özet": "#5BE3B4", "ikincil": AMBER, "varsayım": RED}
FIT_COLORS = {"high": G, "medium": GRADE_COLORS["B"], "low": AMBER, "none": RED, "unknown": SUB}


def _trend_text(pct: float) -> tuple[str, bool]:
    arrow = "↓" if pct < 0 else "↑"
    return f"{arrow} {fmt(abs(pct), 1)}%", pct <= 0  # azalma = iyi


def _clear_layout(lay):
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.setParent(None)                   # deleteLater beklerken hayalet çizilmesin
            w.deleteLater()
        elif it.layout():
            _clear_layout(it.layout())


class OverviewPage:
    def __init__(self, project: Project, store=None, on_open=None):
        self.on_open = on_open or (lambda _b: None)
        self.widget, lay = _page()
        b, k, h = project.building, project.kpis(), project.health()
        self.use_type = b.use_type
        yoy = project.yoy()
        lay.addWidget(header("Genel bakış", b.name,
                             f"{b.address} · {b.use_type} · {fmt(b.floor_area_m2)} m² · {b.floors} kat · "
                             f"{b.year_built} · {b.occupants} kişi · Baz yıl {project.year}"))

        row = QGridLayout()
        row.setSpacing(16)
        specs = [
            ("Toplam enerji", k.total_energy_kwh / 1000, lambda v: f"{fmt(v)} MWh", f"EUI {fmt(k.eui_kwh_m2, 1)}", "energy", G),
            ("Karbon", k.carbon_kg / 1000, lambda v: f"{fmt(v, 1)} tCO₂", f"{fmt(k.carbon_kg_m2, 1)} kg/m²", "carbon", G),
            ("Elektrik", k.electricity_kwh / 1000, lambda v: f"{fmt(v)} MWh", f"%{fmt(_pct(k.electricity_kwh, k.total_energy_kwh))} pay", "electricity", AMBER),
            ("Doğalgaz", k.gas_kwh / 1000, lambda v: f"{fmt(v)} MWh", f"%{fmt(_pct(k.gas_kwh, k.total_energy_kwh))} pay", "gas", INDIGO),
            ("Su", k.water_m3, lambda v: f"{fmt(v)} m³", f"{fmt(k.water_m3_m2, 2)} m³/m²", "water", INDIGO),
            ("Yıllık maliyet", k.total_cost / 1e6, lambda v: f"{fmt(v, 2)} M ₺", "enerji + su", "cost", AMBER),
            ("Sağlık skoru", h.total, lambda v: f"{fmt(v)}/100", f"not {h.grade}", "health", score_color(h.total)),
            ("Enerji sınıfı", 0, lambda v: project.rating()["class"] + (" *" if project.rating()["partial"] else ""),
             "eksik veri: elektrik yok" if project.rating()["partial"] else "tahmini (BEP-TR ölçeği)", "rating", AMBER),
        ]
        for idx, (title, val, f, sub, key, accent) in enumerate(specs):
            c = Card(title, sub=sub, accent=accent)
            c.set_number(val, f, sub)
            if key in yoy:
                txt, good = _trend_text(yoy[key])
                c.set_trend(txt, good)
            row.addWidget(c, idx // 4, idx % 4)
        lay.addLayout(row)

        # ---- veri güvenilirliği
        from ..quality import assess
        q = assess(project)
        self.quality = q
        qcol = {"Yüksek": G, "Orta": AMBER, "Düşük": RED}[q.level]
        qp = Panel(eyebrow="Veri güvenilirliği", title=f"Girdi verisi: {q.level} ({q.score:.0f}/100)",
                   subtitle=f"Son iki yılın aylık verisinin %{q.completeness * 100:.0f}'i dolu. Bu skor hesapların değil, girilen verinin güvenilirliğini ölçer.")
        qrow = QHBoxLayout()
        qrow.setSpacing(20)
        from .widgets import Ring
        ring = Ring(q.score, qcol, "Veri skoru", q.level)
        ring.setFixedWidth(170)
        qrow.addWidget(ring)
        qcol_l = QVBoxLayout()
        qcol_l.setSpacing(6)
        if not q.issues:
            qcol_l.addWidget(muted("Tutarsızlık ya da eksik bulunmadı."))
        for it in q.issues[:6]:
            line = QHBoxLayout()
            line.addWidget(badge(it.severity.capitalize(), {"kritik": RED, "uyarı": AMBER, "bilgi": SUB}[it.severity]))
            msg = QLabel(f"<b>{it.area}</b> · {it.message}")
            msg.setWordWrap(True)
            msg.setStyleSheet(f"color: {SUB}; font-size: 12px; background: transparent;")
            line.addWidget(msg, 1)
            qcol_l.addLayout(line)
        if len(q.issues) > 6:
            qcol_l.addWidget(muted(f"… ve {len(q.issues) - 6} madde daha"))
        qcol_l.addStretch()
        qrow.addLayout(qcol_l, 1)
        qp.lay.addLayout(qrow)
        lay.addWidget(qp)

        # ---- hava düzeltmeli tüketim (veri gelince set_weather doldurur)
        self.weather_panel = Panel(eyebrow="Hava normalizasyonu", title="Hava düzeltmeli tüketim",
                                   subtitle="İklim farkını ayıklayınca gerçek değişim: sıcak bir kış tüketimi “kendiliğinden” düşürür.")
        self.weather_body = QVBoxLayout()
        self.weather_body.setSpacing(8)
        self.weather_panel.lay.addLayout(self.weather_body)
        self.weather_body.addWidget(muted("Hava verisi yükleniyor…"))
        lay.addWidget(self.weather_panel)

        # ---- portföy düzeyi (Figma ana ekranı): harita + portföy skoru
        if store is not None:
            from .portfolio import LocationMap, summarize
            prows = [(bid, summarize(store.load_project(bid))) for bid, _ in store.list_buildings()]
            pts = [(bid, r["project"].building.name, r["project"].building.lat, r["project"].building.lon, r["health"])
                   for bid, r in prows if r["project"].building.lat is not None]
            pm = QHBoxLayout()
            pm.setSpacing(18)
            mp = Panel(eyebrow="Proje konumları", title="Portföy haritası")
            mp.setMinimumHeight(420)
            if pts:
                mp.lay.addWidget(LocationMap(pts, getattr(self, "on_open", lambda _b: None)), 1)
            else:
                mp.lay.addWidget(muted("Konumu girilmiş bina yok. Bina düzenleme ekranında ülke, il ve ilçeyi girin."))
                mp.lay.addStretch()
            pm.addWidget(mp, 1)
            sp = Panel(eyebrow="Bina sağlığı", title="Portföy skoru")
            sp.setFixedWidth(340)
            avg = sum(r["health"] for _, r in prows) / len(prows) if prows else 0
            big = QLabel(f"{avg:.1f}")
            big.setStyleSheet(f"color: {score_color(avg)}; font-size: 34px; font-weight: 500; font-family: 'DM Mono','SF Mono',Menlo,monospace; background: transparent;")
            sub = QLabel(f"ortalama / 100 · {len(prows)} bina")
            sub.setStyleSheet(f"color: {MUTED}; font-size: 11px; background: transparent;")
            sp.lay.addWidget(big)
            sp.lay.addWidget(sub)
            sp.lay.addSpacing(8)
            for bid, r in sorted(prows, key=lambda x: -x[1]["health"])[:7]:
                top = QHBoxLayout()
                nm = QLabel(f"{r['project'].building.name} <span style='color:{MUTED}; font-size:10px'>{r['project'].building.use_type}</span>")
                nm.setStyleSheet("font-size: 12px; font-weight: 600; background: transparent;")
                top.addWidget(nm, 1)
                sp.lay.addLayout(top)
                sp.lay.addWidget(ScoreBar(r["health"]))
            sp.lay.addStretch()
            pm.addWidget(sp)
            lay.addLayout(pm)
            self._portfolio_panel = mp

        mid = QHBoxLayout()
        mid.setSpacing(18)
        score = Panel(eyebrow="Building Health", title="Bina skoru")
        score.setFixedWidth(340)
        score.lay.addWidget(Gauge(h.total, h.grade))
        lo, hi, eqw = project.health_range()
        rng = QLabel(f"Ağırlık duyarlılığı: {lo:.0f}–{hi:.0f}  ·  eşit ağırlıkla {eqw:.0f}")
        rng.setAlignment(Qt.AlignCenter)
        rng.setToolTip("Bileşen ağırlıkları ±%50 oynatıldığında skorun %5-%95 aralığı (OECD/JRC bileşik gösterge önerisi).")
        rng.setStyleSheet(f"color: {SUB}; font-size: 12px; background: transparent;")
        score.lay.addWidget(rng)
        score.lay.addSpacing(6)
        for name, (pts, weight) in h.components.items():
            r = QVBoxLayout()
            r.setSpacing(2)
            top = QHBoxLayout()
            nm = QLabel(f"{name} <span style='color:{MUTED}; font-size:11px'>%{weight * 100:.0f}</span>")
            nm.setStyleSheet("font-size: 13px; font-weight: 600;")
            top.addWidget(nm)
            r.addLayout(top)
            r.addWidget(ScoreBar(pts))
            score.lay.addLayout(r)
        mid.addWidget(score)

        project.previous_year()
        cost_now, cost_prev = project.monthly_cost(project.year), project.monthly_cost(project.year - 1)
        chart_panel = Panel(eyebrow="Aylık maliyet", title=f"Enerji maliyeti · {project.year}",
                            subtitle=f"{fmt(sum(cost_now) / 1e6, 2)} M ₺ yıllık · bin ₺ cinsinden aylık")
        chart_panel.lay.addWidget(area_chart(MONTHS, _years(project, cost_now, cost_prev),
                                             scale=1000, unit="bin ₺", min_h=300), 1)
        mid.addWidget(chart_panel, 1)
        lay.addLayout(mid)

        rating = project.rating()
        after_codes = project.applicable_codes()
        after = project.rating_after(after_codes) if after_codes else None
        rp = Panel(eyebrow="Enerji performansı", title="Enerji sınıfı ve benzer binalarla kıyas",
                   subtitle=(rating["partial"] + " " if rating["partial"] else "") +
                   "Sınıf aralıkları resmî BEP-TR ölçeğidir (Ep: referans bina = 100); girdi olarak EUI, kullanım tipinin kıyas değerine (varsayılan ENERGY STAR ABD medyanı) oranlanır. Resmî Enerji Kimlik Belgesi değildir.")
        rrow = QHBoxLayout()
        rrow.setSpacing(28)
        left = QVBoxLayout()
        left.addWidget(ClassScale(rating["class"], after))
        order = CLASSES.index(rating["class"])
        pills = QHBoxLayout()
        pills.setSpacing(8)
        for label, need in (("Yeni bina eşiği ≥ C", "C"), ("Düşük karbonlu belge (enerji) ≥ C", "C"), ("NSEB eşiği ≥ B", "B")):
            ok = order <= CLASSES.index(need)
            pills.addWidget(badge(("✓ " if ok else "✗ ") + label, G if ok else RED))
        pills.addStretch()
        left.addLayout(pills)
        if after and after != rating["class"]:
            note = QLabel(f"Tüm uygun öneriler uygulanırsa <b style='color:{CLASS_COLORS[after]}'>{rating['class']} → {after}</b>")
            note.setStyleSheet(f"color: {SUB}; font-size: 13px; background: transparent;")
            left.addWidget(note)
        left.addStretch()
        rrow.addLayout(left, 5)
        right = QVBoxLayout()
        pct = rating["percentile"]
        worse = pct >= 50
        big = QLabel(f"%{fmt(pct if worse else 100 - pct)}")
        big.setStyleSheet(f"color: {RED if pct >= 65 else AMBER if pct >= 35 else G}; font-size: 38px; font-weight: 500; "
                          "font-family: 'DM Mono','SF Mono',Menlo,monospace; background: transparent;")
        cap = QLabel(f"benzer {project.building.use_type.lower()} binasından <b>{'daha fazla' if worse else 'daha az'}</b> enerji tüketiyor "
                     f"(EUI {fmt(rating['eui'], 0)} · kıyas {fmt(rating['benchmark'], 0)} kWh/m²·yıl)")
        cap.setWordWrap(True)
        cap.setStyleSheet(f"color: {SUB}; font-size: 13px; background: transparent;")
        right.addWidget(big)
        right.addWidget(cap)
        right.addWidget(PercentileBar(z_of(rating["eui"], rating["benchmark"]), pct))
        right.addStretch()
        rrow.addLayout(right, 4)
        rp.lay.addLayout(rrow)
        rp.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        lay.addWidget(rp)

        bottom = QHBoxLayout()
        bottom.setSpacing(18)
        recs = Panel(eyebrow="EDIFI'CE öneri motoru", title="Öne çıkan fırsatlar")
        recs.setFixedWidth(340)
        for r in [r for r in project.opportunity_results() if r.fit != "none"][:3]:
            pb = r.payback_years
            col = G if pb <= 5 else AMBER if pb <= 15 else RED
            qc = QColor(col)
            card = QWidget()
            card.setObjectName("rec")
            card.setStyleSheet(f"QWidget#rec {{ background: rgba({qc.red()},{qc.green()},{qc.blue()},0.04);"
                               f"border: 1px solid rgba({qc.red()},{qc.green()},{qc.blue()},0.13); border-radius: 12px; }}")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 12)
            cl.setSpacing(4)
            top = QHBoxLayout()
            top.addWidget(badge("Hızlı kazanç" if pb <= 5 else "Orta vade" if pb <= 15 else "Uzun vade", col))
            top.addStretch()
            sv = QLabel(f"{fmt(r.annual_saving / 1000)} bin ₺/yıl")
            sv.setStyleSheet(f"color: {G}; font-family: 'DM Mono','SF Mono',Menlo; font-size: 13px; background: transparent;")
            top.addWidget(sv)
            cl.addLayout(top)
            t = QLabel(r.opportunity.name)
            t.setWordWrap(True)
            t.setStyleSheet("font-size: 13px; font-weight: 700; background: transparent;")
            d = QLabel(f"CAPEX {fmt(r.capex / 1e6, 2)} M ₺ · geri ödeme {fmt_years(pb)}")
            d.setWordWrap(True)
            d.setStyleSheet(f"color: {SUB}; font-size: 12px; background: transparent;")
            cl.addWidget(t)
            cl.addWidget(d)
            recs.lay.addWidget(card)
        recs.lay.addStretch()
        bottom.addWidget(recs)

        en = Panel(eyebrow="Tüketim", title="Enerji tüketimi", subtitle="MWh · elektrik + doğalgaz")
        e_now = [a + b for a, b in zip(project.monthly(project.year, UtilityType.ELECTRICITY), project.monthly(project.year, UtilityType.GAS))]
        e_prev = [a + b for a, b in zip(project.monthly(project.year - 1, UtilityType.ELECTRICITY), project.monthly(project.year - 1, UtilityType.GAS))]
        en.lay.addWidget(area_chart(MONTHS, _years(project, e_now, e_prev), scale=1000, unit="MWh", min_h=210), 1)
        bottom.addWidget(en, 1)

        co = Panel(eyebrow="Karbon", title="Karbon salımı", subtitle="tCO₂ · aylık")
        c_now, c_prev = project.monthly_carbon(project.year), project.monthly_carbon(project.year - 1)
        co.lay.addWidget(area_chart(MONTHS, _years(project, c_now, c_prev), scale=1000,
                                    decimals=0, colors=["green", "indigo"], unit="tCO₂", min_h=210), 1)
        bottom.addWidget(co, 1)
        lay.addLayout(bottom)

        from .projects_page import STATUSES, TimelineChart
        tl = Panel(eyebrow="Proje zaman çizelgesi", title="Planlanan dönüşüm projeleri",
                   subtitle="Projeler > Proje takibi'nde durumunu ve yılını seçtiğiniz öneriler.")
        rows = []
        if store is not None and project.building_id is not None:
            names = {r.opportunity.code: r.opportunity.name for r in project.opportunity_results()}
            rows = sorted(((names[c], s_, y) for c, (s_, y) in store.load_projects(project.building_id).items()
                           if c in names and s_ != STATUSES[0]), key=lambda r: (r[2], r[0]))
        self.timeline = TimelineChart(rows)
        tl.lay.addWidget(self.timeline)
        lay.addWidget(tl)

        if store is not None:       # Figma: "Recent Projects" — tüm binalardaki takip edilen projeler
            from .projects_page import STATUS_COLORS
            allrows = []
            for bid, bname in store.list_buildings():
                pr = store.load_project(bid)
                names = {o.code: o.name for o in pr.opportunities}
                for code, (st_, yr) in store.load_projects(bid).items():
                    if st_ != STATUSES[0] and code in names:
                        allrows.append((bname, names[code], st_, yr))
            allrows.sort(key=lambda r: (r[3], r[0]))
            rp = Panel(eyebrow="Projeler", title="Son projeler", subtitle="Tüm binalarda Proje takibi'nde planlanan, uygulanan ve biten projeler.")
            if allrows:
                t = _table(["Bina", "Proje", "Durum", "Yıl"], left_cols=2)
                t.setRowCount(len(allrows))
                for i, (b_, n_, st_, yr) in enumerate(allrows):
                    _set_row(t, i, [b_, n_, st_, str(yr)], left_cols=2, colors={2: STATUS_COLORS[st_]}, mono_from=3)
                _fit_height(t, len(allrows))
                rp.lay.addWidget(t)
            else:
                rp.lay.addWidget(muted("Henüz proje yok. Projeler > Proje takibi'nden bir öneriyi planlayın."))
            lay.addWidget(rp)


def _overview_set_weather(self, wn, status, source: str = ""):
    fill_weather_panel(self.weather_body, wn, status, source, getattr(self, "use_type", ""))


OverviewPage.set_weather = _overview_set_weather


def fill_weather_panel(body, wn, status: str, source: str = "", use_type: str = ""):
    """Hava düzeltmeli tüketim panelini doldurur. wn: WeatherNorm | None; status: ok | konum | ağ."""
    _clear_layout(body)
    if wn is None:
        msg = {"konum": "Bina konumu girilmemiş: bina düzenleme ekranında ülke, il ve ilçeyi girin; hava verisi o konumdan indirilir.",
               "ağ": "Hava verisi indirilemedi (internet gerekir). Bağlanınca bu panel kendiliğinden dolar."}.get(status, "Hava düzeltmesi için yeterli veri yok.")
        body.addWidget(muted(msg))
        return
    conf_col = {"Yüksek": G, "Orta": AMBER, "Düşük": RED, "Yok": SUB}[wn.confidence]
    top = QHBoxLayout()
    top.addWidget(badge(f"Güven: {wn.confidence}", conf_col))
    top.addWidget(muted(f"Normal yıl = son {wn.normal_years} yılın ortalaması · ısıtma/soğutma taban 15/22 °C (varsayım)"
                        + (f" · Hava: {source}" if source else "")))
    top.addStretch()
    body.addLayout(top)
    from ..engine.error_bands import annual_band
    t = _table(["Enerji türü", f"{wn.year} ham (MWh)", f"{wn.year} düzeltilmiş", "Ham değişim", "Düzeltilmiş değişim", "Belirsizlik", "Model"], left_cols=1)
    rows = []
    util_of = {"Elektrik": UtilityType.ELECTRICITY, "Doğalgaz": UtilityType.GAS}
    for name, u in wn.by_utility.items():
        raw, norm = u.raw.get(wn.year, 0), u.normalized.get(wn.year, 0)
        if raw <= 0:
            continue
        rch = nch = "-"
        if wn.prev is not None and u.raw.get(wn.prev):
            rch = f"{(raw / u.raw[wn.prev] - 1) * 100:+.1f}%".replace(".", ",")
            nch = f"{(norm / u.normalized[wn.prev] - 1) * 100:+.1f}%".replace(".", ",")
        band = annual_band(util_of[name], use_type) if name in util_of and u.ok else None
        rows.append((name, fmt(raw / 1000), fmt(norm / 1000) if u.ok else "-", rch, nch if u.ok else "-",
                     f"±%{band * 100:.0f}".replace(".", ",") if band else "-", (f"R² {u.r2:.2f}" if u.n else "") + (" · " + u.note if u.note else "")))
    if wn.norm_total and wn.raw_total:
        rch = nch = "-"
        if wn.raw_change_pct is not None:
            rch, nch = f"{wn.raw_change_pct:+.1f}%".replace(".", ","), f"{wn.norm_change_pct:+.1f}%".replace(".", ",")
        rows.append(("Toplam", fmt(wn.raw_total / 1000), fmt(wn.norm_total / 1000), rch, nch, "", ""))
    t.setRowCount(len(rows))
    for i, r in enumerate(rows):
        _set_row(t, i, list(r), left_cols=1, colors={4: G} if r[4].startswith("-") and r[4] != "-" else None, mono_from=1)
    t.setColumnWidth(6, 300)
    _fit_height(t, max(len(rows), 1))
    body.addWidget(t)
    body.addWidget(muted("Belirsizlik: hava düzeltmeli yıllık toplamın %80 aralığı (BDG2 gerçek binalarında görülmemiş yıl sınaması, kullanımı değişmeyen binalar). "
                         "Binada hava dışı kalıcı değişim varsa bant ±%21-22'ye çıkar (Raporlar > Model doğrulama)."))
    if wn.raw_change_pct is not None and wn.norm_change_pct is not None:
        gap = wn.norm_change_pct - wn.raw_change_pct
        if abs(gap) >= 1.0:
            body.addWidget(muted(f"İklim etkisi: ham değişimin yaklaşık {abs(gap):.1f} puanı havadan geliyor ({'sıcak/ılıman' if gap > 0 else 'soğuk/sert'} bir yıl); "
                                 f"gerçek verimlilik değişimi düzeltilmiş sütundadır."))


class ConsumptionPage:
    def __init__(self, project: Project):
        self.widget, lay = _page()
        lay.addWidget(header("Tüketim takibi", "Elektrik, doğalgaz ve su",
                             "Fatura verisinden aylık tüketim; bir önceki yıl ile karşılaştırılır."))
        scale = {UtilityType.ELECTRICITY: (1000, "MWh"), UtilityType.GAS: (1000, "MWh"), UtilityType.WATER: (1, "m³")}
        for u in UtilityType:
            sc, unit = scale[u]
            now, prev = project.monthly(project.year, u), project.monthly(project.year - 1, u)
            panel = Panel(eyebrow=UTILITY_NAMES[u], title=f"{fmt(sum(now) / sc, 0)} {unit}",
                          subtitle=f"{project.year} yıllık toplam · aylık dağılım")
            panel.lay.addWidget(area_chart(MONTHS, _years(project, now, prev),
                                           scale=sc, unit=unit, min_h=170,
                                           colors=["green", "indigo"] if u != UtilityType.WATER else ["indigo", "amber"]), 1)
            lay.addWidget(panel, 1)


class OpportunitiesPage:
    def __init__(self, project: Project):
        self.widget, lay = _page()
        lay.addWidget(header("Dönüşüm önerileri", "Fırsatlar",
                             "Geri ödeme süresine göre sıralı. Tasarruf oranları yayımlanmış çalışmalardan türetilmiş aralıklardır (Kaynaklar ve Yöntem'e bakın); "
                             "yatırım maliyetleri varsayımdır, teklif ya da keşifle değiştirin."))
        res = project.opportunity_results()
        quick = [r for r in res if r.payback_years <= 5]
        grid = QHBoxLayout()
        grid.setSpacing(16)
        c1 = Card("Öneri sayısı", accent=G)
        c1.set_number(len(res), lambda v: f"{v:.0f}", f"{len(quick)} tanesi 5 yıl altında geri ödüyor")
        c2 = Card("Hızlı kazanç · yıllık tasarruf", accent=G)
        c2.set_number(sum(r.annual_saving for r in quick) / 1e6, lambda v: f"{fmt(v, 2)} M ₺", "geri ödemesi ≤ 5 yıl")
        c3 = Card("Hızlı kazanç · CAPEX", accent=AMBER)
        c3.set_number(sum(r.capex for r in quick) / 1e6, lambda v: f"{fmt(v, 2)} M ₺", "gerekli yatırım")
        for c in (c1, c2, c3):
            grid.addWidget(c)
        lay.addLayout(grid)

        t = _table(["Öneri", "Uygunluk", "Enerji kWh/yıl", "Tasarruf ₺/yıl", "Aralık (₺/yıl)", "CAPEX ₺", "Geri ödeme", "Kanıt"], left_cols=2)
        t.setRowCount(len(res))
        ranges = project.opportunity_ranges()
        for i, r in enumerate(res):
            pb = r.payback_years
            col = G if pb <= 5 else AMBER if pb <= 15 else RED
            lo, hi = ranges[r.opportunity.code]
            lvl = r.opportunity.evidence_level
            _set_row(t, i, [r.opportunity.name, FIT_LABELS[r.fit], fmt(r.saved_kwh), fmt(r.annual_saving),
                            f"{fmt(lo / 1000)}–{fmt(hi / 1000)} bin", fmt(r.capex), fmt_years(pb), EVIDENCE_LABEL[lvl]],
                     left_cols=2, colors={1: FIT_COLORS[r.fit], 6: col, 7: EVIDENCE_COLOR[lvl]}, mono_from=2)
            t.item(i, 1).setFont(qfont(13, 700))
            t.item(i, 7).setFont(qfont(12, 700))
            t.item(i, 7).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            for c in range(8):
                t.item(i, c).setToolTip((r.reason + "\n\n" if r.reason else "") + (r.opportunity.basis or ""))
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        _fit_height(t, len(res))
        panel = Panel()
        panel.lay.addWidget(t)
        lay.addWidget(panel)

        cp = Panel(eyebrow="Karşılaştırma", title="Tasarruf ve yatırım", subtitle="milyon ₺")
        cp.lay.addWidget(bar_chart([r.opportunity.name for r in res],
                                   {"Yıllık tasarruf": [r.annual_saving for r in res], "CAPEX": [r.capex for r in res]},
                                   scale=1e6, decimals=1, colors=["green", "amber"], unit="M ₺", min_h=240), 1)
        lay.addWidget(cp, 1)


class ScenarioPage:
    def __init__(self, project: Project, store=None):
        self.project, self.store = project, store
        self.widget, lay = _page()
        lay.addWidget(header("Senaryo", "Mevcut vs Hedef", "Uygulanacak önerileri seçin; hedef durum anında hesaplanır."))
        total_capex = sum(o.capex_per_m2 for o in project.opportunities) * project.building.floor_area_m2
        self.slider_max = int(-(-total_capex // 50_000) * 50_000) or 50_000
        sim = Panel("Bütçe simülatörü", "Bütçeyi kaydırın: o bütçeyle en yüksek net bugünkü değeri (NPV) veren öneri paketi otomatik seçilir.")
        srow = QHBoxLayout()
        srow.setSpacing(18)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, self.slider_max // 50_000)
        self.slider.setCursor(Qt.PointingHandCursor)
        self.slider.setMinimumHeight(34)
        self.budget_lbl = QLabel("0 ₺")
        self.budget_lbl.setMinimumWidth(150)
        self.budget_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.budget_lbl.setStyleSheet("font-size: 26px; font-weight: 500; font-family: 'DM Mono','SF Mono',Menlo,monospace; background: transparent;")
        srow.addWidget(self.slider, 1)
        srow.addWidget(self.budget_lbl)
        sim.lay.addSpacing(6)
        sim.lay.addLayout(srow)
        self.sim_note = QLabel("")
        self.sim_note.setWordWrap(True)
        self.sim_note.setStyleSheet(f"color: {SUB}; font-size: 13px; background: transparent;")
        sim.lay.addWidget(self.sim_note)
        lay.addWidget(sim)
        self.slider.valueChanged.connect(self._slider_moved)

        body = QHBoxLayout()
        body.setSpacing(18)

        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(section("Önerileri seç"))
        self.checks: dict[str, QPushButton] = {}
        res = {r.opportunity.code: r for r in project.opportunity_results()}
        for o in project.opportunities:
            r = res[o.code]
            btn = QPushButton(f"{o.name}\n%{o.saving_pct * 100:.0f} {UTILITY_NAMES[o.affects].lower()} · "
                              f"{fmt(r.capex / 1e6, 2)} M ₺ · {fmt_years(r.payback_years)}")
            btn.setObjectName("toggle")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(64)
            btn.setToolTip(r.reason or "")
            if r.fit == "none":
                btn.setText(btn.text() + "  ·  uygun değil")
            btn.toggled.connect(self._toggled)
            self.checks[o.code] = btn
            left.addWidget(btn)
        left.addStretch()
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(340)
        body.addWidget(lw)

        right = QVBoxLayout()
        right.setSpacing(14)
        grid = QGridLayout()
        grid.setSpacing(14)
        self.c_capex = Card("Toplam CAPEX", accent=AMBER)
        self.c_save = Card("Yıllık tasarruf", accent=G)
        self.c_pay = Card("Geri ödeme süresi", accent=INDIGO)
        self.c_co2 = Card("Karbon azalımı", accent=G)
        for i, c in enumerate((self.c_capex, self.c_save, self.c_pay, self.c_co2)):
            grid.addWidget(c, 0, i)
        right.addLayout(grid)
        self.table = _table(["Gösterge", "Mevcut", "Hedef", "Değişim"])
        _fit_height(self.table, 5)
        tp = Panel()
        tp.lay.addWidget(self.table)
        right.addWidget(tp)
        body.addLayout(right, 1)
        lay.addLayout(body)

        a = project.assumptions
        self.fin_panel = Panel(eyebrow="Finansal analiz", title=f"{a.horizon_years} yıllık nakit akışı",
                               subtitle=f"Reel (enflasyondan arındırılmış) değerler · iskonto %{fmt(a.discount_rate * 100, 1)} · enerji fiyat artışı %{fmt(a.energy_escalation * 100, 1)} · "
                                        f"tasarruf kaybı %{fmt(a.savings_degradation * 100, 1)}/yıl")
        frow = QHBoxLayout()
        frow.setSpacing(14)
        self.f_npv = Card("Net bugünkü değer (NPV)", accent=G)
        self.f_irr = Card("İç verim oranı (IRR)", accent=INDIGO)
        self.f_dpb = Card("İndirgenmiş geri ödeme", accent=AMBER)
        self.f_net = Card("Toplam net kazanç", accent=G)
        for c in (self.f_npv, self.f_irr, self.f_dpb, self.f_net):
            frow.addWidget(c)
        self.fin_panel.lay.addSpacing(6)
        self.fin_panel.lay.addLayout(frow)
        self.cash_chart = CashFlowChart(list(range(a.horizon_years + 1)), [0.0] * (a.horizon_years + 1), None, min_h=250)
        self.fin_panel.lay.addWidget(self.cash_chart, 1)
        legend = QLabel(f"<span style='color:{G}'>━ Beklenen</span> &nbsp;&nbsp; <span style='color:{AMBER}'>┅ Düşük tasarruf (literatür alt sınırı)</span> "
                        f"&nbsp;&nbsp; <span style='color:#5BE3B4'>┅ Yüksek tasarruf (üst sınır)</span>")
        legend.setStyleSheet(f"color: {SUB}; font-size: 12px; background: transparent;")
        self.fin_panel.lay.addWidget(legend)
        self.fin_panel.lay.addSpacing(8)
        self.fin_panel.lay.addWidget(section("Duyarlılık analizi"))
        self.fin_panel.lay.addWidget(muted("Varsayımlar değişirse sonuç nasıl etkilenir? (AB 244/2012 metodolojisi duyarlılık analizi ister.)"))
        self.sens_table = _table(["Senaryo", "NPV (M ₺)", "IRR", "Geri ödeme"])
        _fit_height(self.sens_table, 8)
        self.fin_panel.lay.addWidget(self.sens_table)
        self.fin_panel.lay.addSpacing(8)
        self.fin_panel.lay.addWidget(section("Belirsizlik analizi (Monte Carlo)"))
        self.fin_panel.lay.addWidget(muted("Tüm belirsiz girdiler (her önlemin tasarruf aralığı, yatırım bedeli, iskonto, fiyat artışı, tasarruf kaybı) "
                                           "binlerce kez birlikte örneklenir. Dağılım biçimleri varsayımdır; amaç sonucun ne kadar kesin olduğunu göstermek."))
        self.mc_summary = QLabel("")
        self.mc_summary.setWordWrap(True)
        self.mc_summary.setTextFormat(Qt.RichText)
        self.mc_summary.setStyleSheet("background: transparent; font-size: 13px;")
        self.fin_panel.lay.addWidget(self.mc_summary)
        self.mc_table = _table(["Girdi (en etkiliden)", "Kötü durumda NPV (M ₺)", "İyi durumda NPV (M ₺)", "Etki"])
        _fit_height(self.mc_table, 8)
        self.fin_panel.lay.addWidget(self.mc_table)
        lay.addWidget(self.fin_panel)

        self.chart_panel = Panel(eyebrow="Karşılaştırma", title="Mevcut vs Hedef", subtitle="mevcut durum = 100")
        self.chart = BarChart(["Elektrik", "Doğalgaz", "Enerji", "Karbon", "Maliyet"],
                              {"Mevcut": [100] * 5, "Hedef": [100] * 5}, min_h=230,
                              colors=["slate", "green"], unit="%", fixed_max=100)
        self.chart_panel.lay.addWidget(self.chart, 1)
        lay.addWidget(self.chart_panel)
        if store is not None and project.building_id is not None:
            for code in store.load_scenario(project.building_id):
                if code in self.checks:
                    self.checks[code].blockSignals(True)
                    self.checks[code].setChecked(True)
                    self.checks[code].blockSignals(False)
        self.refresh()

    def selected_codes(self) -> list[str]:
        return [c for c, cb in self.checks.items() if cb.isChecked()]

    def _slider_moved(self, v: int):
        budget = v * 50_000
        self.budget_lbl.setText(f"{fmt(budget / 1e6, 2)} M ₺")
        codes, fin = self.project.best_package(budget)
        for code, btn in self.checks.items():
            btn.blockSignals(True)
            btn.setChecked(code in codes)
            btn.blockSignals(False)
        if codes:
            names = ", ".join(o.name for o in self.project.opportunities if o.code in codes)
            self.sim_note.setText(f"En iyi paket: {names}  ·  CAPEX {fmt(fin.capex / 1e6, 2)} M ₺  ·  NPV {fmt(fin.npv / 1e6, 2)} M ₺")
        else:
            self.sim_note.setText("Bu bütçeyle net bugünkü değeri pozitif bir paket yok; bütçeyi artırın." if budget else "Bütçeyi kaydırın.")
        self._toggled()

    def _toggled(self, *_):
        if self.store is not None and self.project.building_id is not None:
            self.store.save_scenario(self.project.building_id, self.selected_codes())
        self.refresh()

    def refresh(self, *_):
        s = self.project.scenario(self.selected_codes())
        c, t = s.current, s.target
        rows = [
            ("Elektrik (MWh)", c.electricity_kwh / 1000, t.electricity_kwh / 1000, 0),
            ("Doğalgaz (MWh)", c.gas_kwh / 1000, t.gas_kwh / 1000, 0),
            ("EUI (kWh/m²·yıl)", c.eui_kwh_m2, t.eui_kwh_m2, 1),
            ("Karbon (tCO₂)", c.carbon_kg / 1000, t.carbon_kg / 1000, 1),
            ("Yıllık maliyet (M ₺)", c.total_cost / 1e6, t.total_cost / 1e6, 2),
        ]
        self.table.setRowCount(len(rows))
        for i, (name, cur, tgt, d) in enumerate(rows):
            pct = (tgt / cur - 1) * 100 if cur else 0
            _set_row(self.table, i, [name, fmt(cur, d), fmt(tgt, d), f"{pct:+.1f}%".replace(".", ",")],
                     colors={3: G if pct < -0.05 else MUTED}, mono_from=1)

        self.chart.update_data(
            {"Mevcut": [100] * 5,
             "Hedef": [_pct(t.electricity_kwh, c.electricity_kwh, 100.0), _pct(t.gas_kwh, c.gas_kwh, 100.0),
                       _pct(t.total_energy_kwh, c.total_energy_kwh, 100.0), _pct(t.carbon_kg, c.carbon_kg, 100.0),
                       _pct(t.total_cost, c.total_cost, 100.0)]})

        codes = self.selected_codes()
        fin = self.project.finance(codes)
        pb = fin.simple_payback if fin.simple_payback != float("inf") else None
        f_low, f_high = self.project.finance(codes, "low"), self.project.finance(codes, "high")
        self.cash_chart.update_data(fin.cumulative, pb, [(f_low.cumulative, AMBER), (f_high.cumulative, "#5BE3B4")] if codes else [])
        sens = self.project.sensitivity(codes) if codes else []
        self.sens_table.setRowCount(len(sens))
        for i, (label, f) in enumerate(sens):
            _set_row(self.sens_table, i, [label, fmt(f.npv / 1e6, 2), f"%{fmt(f.irr * 100, 1)}" if f.irr is not None else "-",
                                          fmt_years(f.simple_payback)],
                     colors={1: G if f.npv >= 0 else RED}, mono_from=1)
        self._render_mc(codes)
        self.f_npv.set_number(fin.npv / 1e6, lambda v: f"{fmt(v, 2)} M ₺", f"aralık: {fmt(f_low.npv / 1e6, 2)} – {fmt(f_high.npv / 1e6, 2)} M ₺" if codes else "bugünkü değerle", live=True,
                              color=None if fin.npv >= 0 else RED)
        if fin.irr is None:
            self.f_irr.set("-", "tanımsız")
        else:
            self.f_irr.set_number(fin.irr * 100, lambda v: f"%{fmt(v, 1)}", f"iskonto %{fmt(self.project.assumptions.discount_rate * 100, 0)} üstünde" if fin.irr > self.project.assumptions.discount_rate else "iskontonun altında", live=True)
        if fin.discounted_payback is None:
            self.f_dpb.set("-", "analiz süresinde dönmüyor")
        else:
            self.f_dpb.set_number(fin.discounted_payback, lambda v: f"{fmt(v, 1)} yıl", "iskontolu", live=True)
        self.f_net.set_number(fin.total_net / 1e6, lambda v: f"{fmt(v, 2)} M ₺", f"{self.project.assumptions.horizon_years} yıl sonunda", live=True,
                              color=None if fin.total_net >= 0 else RED)
        rc = self.project.replacement_cost()
        capex_sub = f"yeniden inşa bedelinin %{fmt(100 * s.capex / rc, 1)}'i" if rc and s.capex else "toplam yatırım"
        self.c_capex.set_number(s.capex / 1e6, lambda v: f"{fmt(v, 2)} M ₺", capex_sub, live=True)
        self.c_save.set_number(s.annual_saving / 1e6, lambda v: f"{fmt(v, 2)} M ₺", "her yıl", live=True)
        pb = s.payback_years if s.payback_years != float("inf") else 0.0
        self.c_pay.set_number(pb, lambda v: f"{fmt(v, 1)} yıl" if v > 0.05 else "-", "basit geri ödeme", live=True)
        self.c_co2.set_number(s.carbon_reduction_pct * 100, lambda v: f"%{fmt(v, 1)}",
                              f"enerji %{fmt(s.energy_reduction_pct * 100, 1)} azalır", live=True)


def _render_mc(self, codes):
    """Monte Carlo özeti ve tornado tablosu (engine/montecarlo.py)."""
    from ..engine.montecarlo import simulate
    r = simulate(self.project, codes) if codes else None
    if r is None:
        self.mc_summary.setText(f"<span style='color:{SUB}'>Öneri seçilince hesaplanır.</span>")
        self.mc_table.setRowCount(0)
        return
    col = G if r.prob_positive >= 0.7 else (AMBER if r.prob_positive >= 0.4 else RED)
    yrs = lambda v: "dönmüyor" if v == float("inf") else f"{fmt(v, 1)} yıl"
    self.mc_summary.setText(
        f"<span style='color:{col}; font-size: 22px; font-weight: 700'>%{fmt(r.prob_positive * 100, 0)}</span>"
        f"<span style='color:{SUB}'> &nbsp;kârlı olma olasılığı (NPV &gt; 0), {str(r.n)} senaryo</span><br>"
        f"<span style='color:{SUB}'>NPV: P10 {fmt(r.npv_p10 / 1e6, 2)} · P50 {fmt(r.npv_p50 / 1e6, 2)} · P90 {fmt(r.npv_p90 / 1e6, 2)} M ₺ "
        f"&nbsp;|&nbsp; Geri ödeme: P10 {yrs(r.payback_p10)} · P50 {yrs(r.payback_p50)} · P90 {yrs(r.payback_p90)} "
        f"&nbsp;|&nbsp; Analiz süresinde geri dönme olasılığı %{fmt(r.prob_payback_within * 100, 0)}</span>")
    top = r.tornado[:7]
    big = max((t.swing for t in top), default=0) or 1
    self.mc_table.setRowCount(len(top))
    for i, t in enumerate(top):
        bar = "█" * max(1, round(12 * t.swing / big))
        _set_row(self.mc_table, i, [t.name, fmt(t.npv_low / 1e6, 2), fmt(t.npv_high / 1e6, 2), bar],
                 colors={1: G if t.npv_low >= 0 else RED, 2: G if t.npv_high >= 0 else RED, 3: INDIGO}, mono_from=1)


ScenarioPage._render_mc = _render_mc
