"""Fizik modeli ve çok amaçlı optimizasyon sekmeleri (Projeler altında).

PhysicsPage: bina kabuğu girdisi (EN ISO 6946 U-değeri, ısı kayıp katsayısı, derece-gün ısıtma ihtiyacı), ölçümle kalibrasyon,
ters model (faturadan etkin ısı kaybı) ve binaya özgü otomatik önlem paketleri (birleşik etki fizikten).
OptimizationPage: katalog önerilerinden Pareto cephesi (NPV, enerji, karbon, su) ve kullanıcı ağırlıklı seçim."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QHeaderView, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..engine import envelope as ev
from ..engine import water as wt
from ..engine.opportunities import unit_prices
from ..engine.optimizer import pareto_packages, weighted_best
from ..models import UtilityType
from .forms import field, tune_spin
from .pages import _clear_layout, _fit_height, _page, _set_row, _table
from .widgets import AMBER, G, RED, TEXT, Panel, fmt, header, muted

KIND_BY_LABEL = {v: k for k, v in ev.KINDS.items()}


def _spin(lo, hi, dec, step, val=0.0, suffix=""):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(val)
    s.setSpecialValueText("—")              # en düşük değer = girilmedi
    if suffix:
        s.setSuffix(suffix)
    return tune_spin(s)


def _body(panel: Panel) -> Panel:
    """Panel başlığını koruyup yeniden çizilen içeriği ayrı bir yerleşimde tutar (panel.lay -> içerik)."""
    inner = QVBoxLayout()
    inner.setSpacing(6)
    panel.layout().addLayout(inner)
    panel.lay = inner
    return panel


def parse_layers(text: str) -> list[list[float]]:
    """"0,20:0,50; 0,02:0,87" -> [[0.20, 0.50], [0.02, 0.87]] (kalınlık m : λ W/mK)."""
    out = []
    for part in (text or "").replace(",", ".").split(";"):
        part = part.strip()
        if not part:
            continue
        d, lam = part.split(":")
        out.append([float(d), float(lam)])
    return out


def format_layers(layers) -> str:
    return "; ".join(f"{d:g}:{lam:g}" for d, lam in layers or []).replace(".", ",")


class PhysicsPage:
    COLS = ["Ad", "Tür", "Alan (m²)", "U (W/m²K)", "Katmanlar (kalınlık m : λ W/mK; ...)"]

    def __init__(self, project, store, dd: dict | None = None):
        self.project, self.store, self.dd = project, store, dd or {}
        self.env = store.load_envelope(project.building_id) if store is not None else {}
        self.widget, lay = _page()
        lay.addWidget(header("Projeler", "Fizik modeli: bina kabuğu ve dönüşüm paketleri",
                             "6 kısa soruyu cevaplayın; duvar, çatı ve pencere alanları bina bilgisinden, ısı kaybı faturadan otomatik bulunur. "
                             "Önlemlerin birleşik etkisi fizikten hesaplanır, tasarruf ölçülen doğalgaza uygulanır. "
                             "Proje/etüt verisi varsa 'Gelişmiş girdiler'den ayrıntı girilebilir. Bu TS 825 / EN ISO 52016-1 hesabı değildir."))
        quick = Panel("Hızlı kurulum", "Bilmediğiniz soruya 'Bilmiyorum' deyin: o bileşen faturadan tahmin edilir")
        qg = QGridLayout()
        qg.setHorizontalSpacing(14)
        qg.setVerticalSpacing(10)
        self.q = {}
        prev = self.env.get("quick") or {}
        for i, (key, (label, options)) in enumerate(ev.QUESTIONS.items()):
            cb = QComboBox()
            cb.addItems(options)
            cb.setCurrentText(prev.get(key) or ("Orta" if key == "glazing" else "Bilmiyorum"))
            cb.setMinimumHeight(40)
            self.q[key] = cb
            qg.addWidget(field(label, cb), i // 3, i % 3)
        quick.lay.addLayout(qg)
        qbar = QHBoxLayout()
        self.adv_btn = QPushButton("Gelişmiş girdiler ▾")
        self.adv_btn.setObjectName("export")
        self.adv_btn.setCursor(Qt.PointingHandCursor)
        qbar.addWidget(self.adv_btn)
        qbar.addStretch()
        go = QPushButton("Otomatik oluştur ve hesapla")
        go.setObjectName("primary")
        go.setCursor(Qt.PointingHandCursor)
        go.clicked.connect(self.quick_save)
        qbar.addWidget(go)
        quick.lay.addLayout(qbar)
        lay.addWidget(quick)
        form = Panel("Gelişmiş girdiler", "Saha etüdü ya da proje belgelerinden (isteğe bağlı; kaydedilince hızlı kurulumun yerine geçer)")
        self.form = form
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(10)
        e = self.env
        self.vol = _spin(0, 10_000_000, 0, 100, e.get("volume_m3") or 0, " m³")
        self.ach = _spin(-0.01, 20, 2, 0.05, e.get("ach") if e.get("ach") is not None else -0.01, " 1/h")
        self.eta = _spin(0, 1.2, 2, 0.01, e.get("eta") or 0)
        self.tb = _spin(0, 0.5, 3, 0.01, e.get("thermal_bridge_du") or 0, " W/m²K")
        self.eta_meas = _spin(0, 1.2, 3, 0.005, e.get("eta_measured") or 0)
        g.addWidget(field("Isıtılan hacim", self.vol), 0, 0)
        g.addWidget(field("Hava değişim sayısı", self.ach, "Ölçüm (blower door) ya da tahmin; EN 16798 debisinden türetme henüz yok."), 0, 1)
        g.addWidget(field("Isıtma sistemi mevsimsel verimi", self.eta, "0-1 (yoğuşmalı kazanda alt ısıl değere göre 1'i aşabilir)."), 0, 2)
        g.addWidget(field("Isı köprüsü eki ΔU", self.tb, "Opak alana toptan ek; bilinmiyorsa boş."), 0, 3)
        g.addWidget(field("Ölçülen kazan (yanma) verimi", self.eta_meas,
                          "Baca gazı analizinden, 0-1. Girilirse 'Yoğuşmalı kazan' önerisinin tasarrufu literatür yerine bu ölçümden hesaplanır."), 4, 1)
        tg = e.get("targets") or {}
        self.t_wall = _spin(0, 5, 2, 0.05, tg.get("wall") or 0, " W/m²K")
        self.t_roof = _spin(0, 5, 2, 0.05, tg.get("roof") or 0, " W/m²K")
        self.t_floor = _spin(0, 5, 2, 0.05, tg.get("floor") or 0, " W/m²K")
        self.t_win = _spin(0, 7, 2, 0.05, tg.get("window") or 0, " W/m²K")
        hint = "Hedef U: TS 825:2024 bölge sınır değeri ya da proje hedefi (sınır değerler doğrulanmadığından varsayılan yok)."
        g.addWidget(field("Hedef U · duvar", self.t_wall, hint), 1, 0)
        g.addWidget(field("Hedef U · çatı", self.t_roof), 1, 1)
        g.addWidget(field("Hedef U · döşeme", self.t_floor), 1, 2)
        g.addWidget(field("Hedef U · pencere", self.t_win), 1, 3)
        self.lam = _spin(0, 1, 3, 0.001, e.get("insulation_lambda") or 0, " W/mK")
        self.eta_new = _spin(0, 1.2, 2, 0.01, e.get("eta_new") or 0)
        self.ach_new = _spin(0, 20, 2, 0.05, e.get("ach_new") or 0, " 1/h")
        g.addWidget(field("Yalıtım malzemesi λ", self.lam, "Üretici beyanı (TS EN 13163/13162 vb. etiket)."), 2, 0)
        g.addWidget(field("Yeni sistem verimi", self.eta_new), 2, 1)
        g.addWidget(field("Sızdırmazlık sonrası n", self.ach_new), 2, 2)
        cs = e.get("costs") or {}
        self.c_wall = _spin(0, 1e6, 0, 50, cs.get("wall") or 0, " ₺/m²")
        self.c_roof = _spin(0, 1e6, 0, 50, cs.get("roof") or 0, " ₺/m²")
        self.c_floor = _spin(0, 1e6, 0, 50, cs.get("floor") or 0, " ₺/m²")
        self.c_win = _spin(0, 1e6, 0, 50, cs.get("window") or 0, " ₺/m²")
        self.c_boiler = _spin(0, 1e9, 0, 1000, cs.get("boiler") or 0, " ₺")
        self.c_air = _spin(0, 1e9, 0, 1000, cs.get("airtight") or 0, " ₺")
        g.addWidget(field("Bedel · duvar yalıtımı", self.c_wall, "Teklif/keşif bedeli; boşsa finans hesaplanmaz."), 3, 0)
        g.addWidget(field("Bedel · çatı yalıtımı", self.c_roof), 3, 1)
        g.addWidget(field("Bedel · döşeme yalıtımı", self.c_floor), 3, 2)
        g.addWidget(field("Bedel · pencere", self.c_win), 3, 3)
        g.addWidget(field("Bedel · kazan", self.c_boiler), 2, 3)
        g.addWidget(field("Bedel · sızdırmazlık", self.c_air), 4, 0)
        form.lay.addLayout(g)

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels([c.upper() for c in self.COLS])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(220)
        for el in e.get("elements") or []:
            self._add_row(el)
        form.lay.addWidget(muted("Tür: " + ", ".join(ev.KINDS.values()) + ". U girilirse katmanlar yok sayılır. Toprak temaslı döşeme için U doğrudan girilmeli."))
        form.lay.addWidget(self.table)
        bar = QHBoxLayout()
        add = QPushButton("+ Eleman ekle")
        add.setObjectName("export")
        add.clicked.connect(lambda: self._add_row({"name": "Dış duvar", "kind": "wall", "area": 0}))
        rm = QPushButton("Seçili elemanı sil")
        rm.setObjectName("export")
        rm.clicked.connect(self._remove_row)
        save = QPushButton("Kaydet ve hesapla")
        save.setObjectName("primary")
        save.setCursor(Qt.PointingHandCursor)
        save.clicked.connect(self.save)
        bar.addWidget(add)
        bar.addWidget(rm)
        bar.addStretch()
        bar.addWidget(save)
        form.lay.addLayout(bar)
        self.msg = muted("")
        form.lay.addWidget(self.msg)
        lay.addWidget(form)
        form.setVisible(bool(self.env.get("elements")) and not self.env.get("quick"))
        self.adv_btn.clicked.connect(lambda: form.setVisible(not form.isVisible()))
        self.out = _body(Panel("Sonuçlar", "Model, ölçümle karşılaştırma ve otomatik dönüşüm paketleri"))
        lay.addWidget(self.out)
        lay.addStretch()
        self.render()

    # ---- tablo
    def _add_row(self, el: dict):
        r = self.table.rowCount()
        self.table.insertRow(r)
        vals = [el.get("name", ""), ev.KINDS.get(el.get("kind", "wall"), "Dış duvar"),
                fmt(float(el.get("area") or 0), 1) if el.get("area") else "",
                f"{float(el['u']):g}".replace(".", ",") if el.get("u") is not None else "", format_layers(el.get("layers"))]
        for c, v in enumerate(vals):
            self.table.setItem(r, c, QTableWidgetItem(v))

    def _remove_row(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)

    def read_env(self) -> tuple[dict, list[str]]:
        errs, els = [], []
        num = lambda s: float(s.replace(".", "").replace(",", ".")) if "," in s else float(s)
        for r in range(self.table.rowCount()):
            txt = [(self.table.item(r, c).text().strip() if self.table.item(r, c) else "") for c in range(len(self.COLS))]
            if not any(txt):
                continue
            el = {"name": txt[0] or f"Eleman {r + 1}", "kind": KIND_BY_LABEL.get(txt[1], txt[1] if txt[1] in ev.KINDS else "wall")}
            try:
                el["area"] = num(txt[2]) if txt[2] else 0.0
                if txt[3]:
                    el["u"] = float(txt[3].replace(",", "."))
                elif txt[4]:
                    el["layers"] = parse_layers(txt[4])
            except ValueError:
                errs.append(f"Satır {r + 1}: sayı okunamadı")
            els.append(el)
        v = lambda s: s.value() if s.value() > s.minimum() else None
        env = {"elements": els, "volume_m3": v(self.vol), "ach": v(self.ach), "eta": v(self.eta), "eta_measured": v(self.eta_meas),
               "thermal_bridge_du": v(self.tb) or 0.0, "insulation_lambda": v(self.lam), "eta_new": v(self.eta_new), "ach_new": v(self.ach_new),
               "targets": {k: s.value() for k, s in (("wall", self.t_wall), ("roof", self.t_roof), ("floor", self.t_floor), ("window", self.t_win)) if s.value() > 0},
               "costs": {k: s.value() for k, s in (("wall", self.c_wall), ("roof", self.c_roof), ("floor", self.c_floor), ("window", self.c_win),
                                                    ("boiler", self.c_boiler), ("airtight", self.c_air)) if s.value() > 0}}
        return env, errs

    def quick_save(self):
        env = {"quick": {k: cb.currentText() for k, cb in self.q.items()}}
        if self.env.get("eta_measured"):
            env["eta_measured"] = self.env["eta_measured"]   # ölçüm, hızlı kurulumda kaybolmasın
        if self.env.get("water"):
            env["water"] = self.env["water"]
        self.env = env
        if self.store is not None and self.project.building_id is not None:
            self.store.save_envelope(self.project.building_id, env)
        self.msg.setText("")
        self.render()

    def save(self):
        env, errs = self.read_env()
        if errs:
            self.msg.setText(" · ".join(errs))
            return
        if self.env.get("water"):
            env["water"] = self.env["water"]            # su sekmesinin girdileri aynı kayıtta tutulur
        self.env = env
        if self.store is not None and self.project.building_id is not None:
            self.store.save_envelope(self.project.building_id, env)
        self.msg.setText("Kaydedildi.")
        self.render()

    def set_dd(self, dd: dict):
        self.dd = dd or {}
        self.render()

    # ---- sonuç
    def _gas(self) -> dict:
        return {(r.year, r.month): r.consumption for r in self.project.readings if r.utility == UtilityType.GAS and r.consumption > 0}

    def effective_env(self, slope: float | None) -> tuple[dict, "ev.QuickResult | None"]:
        """Hızlı kurulum cevapları varsa kabuğu bina bilgisinden üretir ve faturayla kalibre eder; yoksa kayıtlı kabuk."""
        quick = self.env.get("quick")
        if not quick:
            return self.env, None
        b = self.project.building
        eta = ev.SYSTEM_ETA.get(quick.get("system") or "", ev.SYSTEM_ETA["Standart kazan"])
        h_eff = ev.effective_hlc_from_slope(slope, eta) if slope else None
        try:
            qr = ev.quick_envelope(b.floor_area_m2, b.floors, quick, h_eff, b.use_type)
        except ev.EnvelopeError:
            return {}, None
        return qr.env, qr

    def render(self):
        _clear_layout(self.out.lay)
        slope = None
        if self.dd:
            from ..engine.weather_norm import fit_models
            m = fit_models(self.project, self.dd).get(UtilityType.GAS)
            slope = m[1] if m else None
        env, qr = self.effective_env(slope)
        if not env:
            self.out.lay.addWidget(muted("Başlamak için yukarıdaki soruları cevaplayıp 'Otomatik oluştur ve hesapla'ya basın."))
            return
        if qr is not None:
            self.out.lay.addWidget(muted(f"Hızlı kurulum: {qr.note} Tahmini olanlar: {', '.join(qr.estimated)}. "
                                         "Tipik değerler ve kaynakları Raporlar > Kaynaklar ve Yöntem'de."))
        rep = ev.building_report(env, self._gas(), self.dd, slope)
        if rep.missing and rep.loss is None:
            self.out.lay.addWidget(muted("Eksik girdiler: " + "; ".join(rep.missing)))
            if slope:
                self.out.lay.addWidget(muted(f"Ters model (kabuk verisi olmadan): faturadan doğalgaz–HDD eğimi {fmt(slope, 1)} kWh/HDD. "
                                             "Sistem verimini girince etkin ısı kayıp katsayısı hesaplanır."))
            return
        hl = rep.loss
        t = _table(["Bileşen", "Pay", "H (W/K)"])
        rows = [(k, v) for k, v in hl.share().items()]
        t.setRowCount(len(rows))
        for i, (k, v) in enumerate(rows):
            _set_row(t, i, [k, f"%{fmt(v * 100)}", fmt(v * hl.h_total, 0)], mono_from=1)
        _fit_height(t, len(rows))
        self.out.lay.addWidget(muted(f"Toplam ısı kayıp katsayısı H = {fmt(hl.h_total, 0)} W/K (iletim {fmt(hl.h_tr, 0)}, havalandırma {fmt(hl.h_ve, 0)})."))
        self.out.lay.addWidget(t)
        if not rep.ok:
            self.out.lay.addWidget(muted(rep.note or "; ".join(rep.missing)))
            return
        lines = [f"Normal yıl HDD (15 °C taban): {fmt(rep.hdd_year, 0)} K·gün → model yıllık ısıtma yakıtı {fmt(rep.model_kwh_year / 1000, 1)} MWh."]
        cal = rep.calibration
        if cal and cal.ok:
            lines.append(f"Ölçülen doğalgaz / model = {fmt(cal.ratio, 2)} ({cal.n} ısıtma ayı). Ham model: {cal.stats.as_text()}; "
                         f"oranla ölçeklenmiş: CV(RMSE) %{fmt(cal.scaled.cv_rmse * 100, 1)}. {cal.note}")
        elif cal:
            lines.append(cal.note)
        if rep.inverse_hlc:
            lines.append(f"Ters model (faturadan): etkin H ≈ {fmt(rep.inverse_hlc, 0)} W/K; kabuk hesabı {fmt(hl.h_total, 0)} W/K.")
        for s in lines:
            self.out.lay.addWidget(muted(s))
        if not rep.packages:
            self.out.lay.addWidget(muted(rep.note))
            return
        price = unit_prices(self.project.readings, self.project.year).get(UtilityType.GAS, 0.0) if self.project.readings else 0.0
        ef = self.project.assumptions.emission_factor_kg_per_kwh[UtilityType.GAS]
        pk = sorted(rep.packages, key=lambda p: -p.reduction)
        t2 = _table(["Paket", "Azalma", "Tek tek toplam", "MWh/yıl", "₺/yıl", "tCO2e/yıl", "CAPEX (₺)", "Geri ödeme"])
        t2.setRowCount(len(pk))
        for i, p in enumerate(pk):
            kwh = ev.calibrated_saving_kwh(rep, p)
            pay = (p.capex / (kwh * price)) if (p.capex and kwh > 0 and price > 0) else None
            _set_row(t2, i, [" + ".join(p.labels), f"%{fmt(p.reduction * 100, 1)}",
                             f"%{fmt(p.sum_of_singles * 100, 1)}" if p.sum_of_singles is not None else "—",
                             fmt(kwh / 1000, 1), fmt(kwh * price, 0) if price else "—", fmt(kwh * ef / 1000, 1),
                             fmt(p.capex, 0) if p.capex is not None else "teklif girin",
                             f"{pay:.1f} yıl".replace(".", ",") if pay else "—"], colors={1: G}, mono_from=1)
        _fit_height(t2, min(len(pk), 16))
        self.out.lay.addWidget(muted("Birleşik paketlerde 'Tek tek toplamı' sütunu, etkileri basitçe toplamanın ne kadar abartacağını gösterir. "
                                     "Tasarruf, ölçülen yıllık doğalgaza modelin GÖRELİ azalması uygulanarak bulunur."))
        self.out.lay.addWidget(t2)


class OptimizationPage:
    """Katalog önerilerinden çok amaçlı (NPV, enerji, karbon, su) Pareto cephesi."""

    def __init__(self, project):
        self.project = project
        self.widget, lay = _page()
        lay.addWidget(header("Projeler", "Çok amaçlı optimizasyon",
                             "Bütün öneri kombinasyonları değerlendirilir; hiçbir amaçta daha kötü olmadan başka bir amaçta daha iyi olan bir alternatifi "
                             "bulunmayan paketler (Pareto cephesi) listelenir. Ağırlıklar sizin tercihinizdir; başlangıçta eşittir."))
        p = Panel("Ağırlıklar", "Cephe içinde her amaç 0-1'e ölçeklenir")
        row = QHBoxLayout()
        self.w = {}
        for key, label in (("npv", "Finans (NPV)"), ("energy", "Enerji"), ("carbon", "Karbon"), ("water", "Su")):
            s = _spin(0, 10, 1, 0.5, 1.0)
            s.setSpecialValueText("")
            s.valueChanged.connect(self.render)
            self.w[key] = s
            row.addWidget(field(label, s))
        p.lay.addLayout(row)
        p.lay.addWidget(muted("Su önlemi henüz katalogda olmadığı için su amacı şimdilik sıfırdır (TS EN 16941 açığı)."))
        lay.addWidget(p)
        self.out = _body(Panel("Pareto cephesi", "NPV'ye göre sıralı; yeşil satır ağırlıklara göre önerilen paket"))
        lay.addWidget(self.out)
        lay.addStretch()
        self.points = []
        try:
            k = project.kpis()
            prices = unit_prices(project.readings, project.year)
            self.points = pareto_packages(project.opportunities, project.building, k, prices, project.assumptions)
        except (ValueError, ZeroDivisionError):
            self.points = []
        self.render()

    def render(self):
        _clear_layout(self.out.lay)
        front = sorted([p for p in self.points if p.pareto], key=lambda p: -p.npv)
        if not front:
            self.out.lay.addWidget(muted("Hesaplanacak öneri ya da tam yıl verisi yok."))
            return
        best = weighted_best(self.points, {k: s.value() for k, s in self.w.items()})
        names = {o.code: o.name for o in self.project.opportunities}
        self.out.lay.addWidget(muted(f"{len(self.points)} paket değerlendirildi; {len(front)} tanesi cephede. "
                                     f"Ağırlıklara göre önerilen: {', '.join(names.get(c, c) for c in best.codes)}."))
        t = _table(["Paket", "CAPEX (bin ₺)", "NPV (bin ₺)", "Enerji (MWh/yıl)", "Karbon (t/yıl)"])
        show = front[:25]
        t.setRowCount(len(show))
        for i, p in enumerate(show):
            _set_row(t, i, [", ".join(names.get(c, c) for c in p.codes), fmt(p.capex / 1000), fmt(p.npv / 1000),
                            fmt(p.energy_saved_kwh / 1000, 1), fmt(p.carbon_saved_kg / 1000, 1)],
                     colors={0: G if p is best else (AMBER if p.npv < 0 else TEXT), 2: RED if p.npv < 0 else G}, mono_from=1)
        _fit_height(t, len(show))
        self.out.lay.addWidget(t)


class WaterPage:
    """Yağmur suyu ve gri su: verim, asgari depo, şebeke suyu tasarrufu ve imar yönetmeliği zorunluluk kontrolü."""

    KINDS = ["Diğer", "Konaklama", "AVM", "Kamu", "Sağlık", "Eğitim"]

    def __init__(self, project, store):
        self.project, self.store = project, store
        stored = store.load_envelope(project.building_id) if store is not None else {}
        w = stored.get("water") or wt.quick_defaults(project.building)
        self.widget, lay = _page()
        lay.addWidget(header("Projeler", "Su geri kazanımı: yağmur suyu ve gri su",
                             "ÇŞİDB Yağmur Suyu ve Gri Su Sistemleri Kılavuzu (TS EN 16941-1/-2): yıllık verim = çatı alanı × yağış × akış katsayısı × verim; "
                             "depo ≥ verimin %6'sı. Zorunluluk Planlı Alanlar İmar Yönetmeliği 57/A(5)'e göre kontrol edilir (yalnız yeni yapılarda aranır). "
                             "Alanlar ve kişi sayısı bina bilgisinden, katsayılar kılavuz örneğinden ön doldurulur; yalnız YILLIK YAĞIŞI girmeniz yeterli."))
        form = Panel("Girdiler")
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(10)
        self.roof = _spin(0, 1e7, 0, 50, w.get("roof_m2") or 0, " m²")
        self.parcel = _spin(0, 1e8, 0, 100, w.get("parcel_m2") or 0, " m²")
        self.precip = _spin(0, 5000, 1, 10, w.get("precip_mm") or 0, " mm/yıl")
        self.runoff = _spin(0, 1, 2, 0.05, w.get("runoff") or 0)
        self.eff = _spin(0, 1, 2, 0.05, w.get("efficiency") or 0)
        self.nonpot = _spin(0, 1e8, 0, 50, w.get("nonpotable_m3_year") or 0, " m³/yıl")
        g.addWidget(field("Çatı izdüşüm alanı", self.roof), 0, 0)
        g.addWidget(field("Parsel alanı", self.parcel), 0, 1)
        g.addWidget(field("Yıllık yağış", self.precip, "MGM il ortalaması (kılavuz örneği Ankara 392,4 mm)."), 0, 2)
        g.addWidget(field("Akış katsayısı e", self.runoff, "TS EN 16941-1 Çizelge 2 (kılavuz örneği eğimli pürüzlü çatı 0,8)."), 1, 0)
        g.addWidget(field("Hidrolik arıtma verimi η", self.eff, "Kılavuz örneği 0,9."), 1, 1)
        g.addWidget(field("Yıllık içilemez su ihtiyacı", self.nonpot, "Klozet + bahçe sulama; yağmur suyu bununla sınırlıdır."), 1, 2)
        self.kind = QComboBox()
        self.kind.addItems(self.KINDS)
        self.kind.setCurrentText(w.get("kind_label") or "Diğer")
        self.public = QCheckBox("Kamu yapısı")
        self.public.setChecked(bool(w.get("public")))
        self.beds = _spin(0, 100000, 0, 10, w.get("beds") or 0)
        self.carea = _spin(0, 1e7, 0, 100, w.get("construction_m2") or project.building.floor_area_m2 or 0, " m²")
        g.addWidget(field("Yapı türü (gri su eşiği)", self.kind), 2, 0)
        g.addWidget(field("Yatak sayısı (konaklama)", self.beds), 2, 1)
        g.addWidget(field("İnşaat alanı", self.carea), 2, 2)
        g.addWidget(self.public, 3, 0)
        self.persons = _spin(0, 1e6, 0, 10, w.get("persons") or project.building.occupants or 0, " kişi")
        self.toilet = _spin(0, 500, 1, 1, w.get("toilet_l_day") or 0, " L/kişi·gün")
        self.grey = _spin(0, 500, 1, 1, w.get("grey_l_day") or 0, " L/kişi·gün")
        self.days = _spin(0, 366, 0, 1, w.get("days_year") or 0, " gün/yıl")
        g.addWidget(field("Kullanıcı sayısı", self.persons), 4, 0)
        g.addWidget(field("Klozet suyu ihtiyacı", self.toilet, "Ölçüm ya da armatür verisi."), 4, 1)
        g.addWidget(field("Gri su üretimi (duş, lavabo)", self.grey), 4, 2)
        g.addWidget(field("Yılda kullanım günü", self.days), 5, 0)
        form.lay.addLayout(g)
        bar = QHBoxLayout()
        bar.addStretch()
        save = QPushButton("Kaydet ve hesapla")
        save.setObjectName("primary")
        save.setCursor(Qt.PointingHandCursor)
        save.clicked.connect(self.save)
        bar.addWidget(save)
        form.lay.addLayout(bar)
        lay.addWidget(form)
        self.out = _body(Panel("Sonuç"))
        lay.addWidget(self.out)
        lay.addStretch()
        self.render()

    def read(self) -> dict:
        v = lambda s: s.value() if s.value() > s.minimum() else None
        kind = self.kind.currentText()
        return {"roof_m2": v(self.roof), "parcel_m2": v(self.parcel), "precip_mm": v(self.precip), "runoff": v(self.runoff),
                "efficiency": v(self.eff), "nonpotable_m3_year": v(self.nonpot), "kind": kind.lower(), "kind_label": kind,
                "public": self.public.isChecked(), "beds": int(self.beds.value()), "construction_m2": v(self.carea),
                "persons": v(self.persons), "toilet_l_day": v(self.toilet), "grey_l_day": v(self.grey), "days_year": v(self.days)}

    def save(self):
        if self.store is not None and self.project.building_id is not None:
            env = self.store.load_envelope(self.project.building_id)
            env["water"] = self.read()
            self.store.save_envelope(self.project.building_id, env)
        self.render()

    def _measured(self) -> float | None:
        try:
            return self.project.kpis().water_m3 or None
        except (ValueError, ZeroDivisionError):
            return None

    def render(self):
        _clear_layout(self.out.lay)
        rep = wt.assess(self.read(), self._measured())
        if not rep.ok:
            self.out.lay.addWidget(muted("Eksik girdiler: " + "; ".join(rep.missing)))
            return
        lines = [f"Yıllık yağmur suyu verimi: {fmt(rep.rain_yield_m3, 1)} m³ · asgari depo: {fmt(rep.rain_tank_min_m3, 1)} m³"]
        if rep.grey_tank_min_m3 is not None:
            lines.append(f"Gri su asgari depo (günlük klozet ihtiyacının yarısı): {fmt(rep.grey_tank_min_m3, 2)} m³")
        if rep.rain_saving_m3 is not None or rep.grey_saving_m3 is not None:
            price = 0.0
            try:
                k = self.project.kpis()
                price = k.water_cost / k.water_m3 if k.water_m3 else 0.0
            except (ValueError, ZeroDivisionError):
                pass
            tot = rep.total_saving_m3
            lines.append(f"Şebeke suyu tasarrufu (üst sınır): {fmt(tot, 0)} m³/yıl"
                         + (f" ≈ {fmt(tot * price, 0)} ₺/yıl" if price else "")
                         + (f" (ölçülen tüketimin %{fmt(100 * tot / rep.measured_water_m3, 0)}'i)" if rep.measured_water_m3 else ""))
        for s in lines + rep.reasons:
            self.out.lay.addWidget(muted(s))
        self.out.lay.addWidget(muted(f"Zorunluluk: yağmur suyu {'EVET' if rep.rain_required else 'hayır'} · gri su {'EVET' if rep.grey_required else 'hayır'}. "
                                     "Aylık depo simülasyonu yapılmaz (yıllık denge); mevsimsel taşma hesaba katılmaz."))
