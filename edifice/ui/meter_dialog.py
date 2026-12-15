"""Kurum sayaç tablolarından toplu bina ekleme: dosyaları oku -> serileri gözden geçir -> binalara bağla -> kaydet.

Ayrıştırma ve bina planı `edifice/meter_import.py` içindedir; bu pencere yalnız seçimi toplar."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDoubleSpinBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..meter_import import Assignment, build_plan, guess_use_type, suggest_building
from ..models import UtilityType
from ..validation import USE_TYPES
from .dropdown import PremiumCombo
from .widgets import AMBER, RED, fmt, header, muted

UTIL_NAMES = {UtilityType.ELECTRICITY: "Elektrik", UtilityType.GAS: "Doğalgaz", UtilityType.WATER: "Su"}
NEW = "Yeni bina"
COLS = ["", "Seri (dosyadaki ad)", "Tür", "Dönem", "Toplam", "Ay", "Tutar", "Hedef", "Bina adı", "Kullanım", "Alan m²", "Kat"]


class MeterImportDialog(QDialog):
    """series: MeterImport.series; buildings: [(id, ad)] mevcut binalar."""

    def __init__(self, parent, result, buildings: list[tuple[int, str]], tariffs: dict, aliases: dict | None = None):
        self.aliases = aliases or {}
        super().__init__(parent)
        self.setWindowTitle("Kurum sayaç tablolarından bina ekle")
        self.resize(1320, 820)
        self.series = result.series
        self.buildings = buildings
        self.tariffs = tariffs
        self.plan = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(12)
        lay.addWidget(header("Toplu içe aktarma", f"{len(self.series)} sayaç serisi bulundu",
                             "Eklenecekleri işaretleyin. Aynı «Bina adı» verilen satırlar tek binada birleşir (ör. aynı binanın gaz ve su "
                             "sayacı ya da iki yılın sayfaları). Yeni binalar için brüt alan gerekir; bilmiyorsanız satırı mevcut bir binaya "
                             "bağlayın ya da işareti kaldırın."))
        self.table = QTableWidget(len(self.series), len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(8, QHeaderView.Stretch)
        self.widgets: list[dict] = []
        for i, s in enumerate(self.series):
            self._fill_row(i, s)
        lay.addWidget(self.table, 1)

        opts = QHBoxLayout()
        self.all_box = QCheckBox("Tümünü seç")
        self.all_box.setChecked(True)
        self.all_box.toggled.connect(lambda on: [w["inc"].setChecked(on) for w in self.widgets])
        opts.addWidget(self.all_box)
        self.fill_box = QCheckBox("Tam yıl için boş ayları 0 say")
        self.fill_box.setChecked(True)
        self.fill_box.setToolTip("Uygulama yıllık göstergeler için 12 aylık bir yıl ister. Yazın kapalı gaz gibi boş aylar 0 kabul edilir;\n"
                                 "veri kalitesi bu ayları yine «boş ay» olarak gösterir.")
        opts.addWidget(self.fill_box)
        opts.addSpacing(18)
        opts.addWidget(QLabel("Ortak adres:"))
        self.address = QLineEdit()
        self.address.setPlaceholderText("ör. Mahalle, İlçe / İl")
        opts.addWidget(self.address, 2)
        opts.addWidget(QLabel("Konum (enlem, boylam):"))
        self.latlon = QLineEdit()
        self.latlon.setPlaceholderText("ör. 41.01, 28.98 (hava düzeltmesi için)")
        opts.addWidget(self.latlon, 1)
        lay.addLayout(opts)

        warns = [w for s in self.series for w in s.warnings] + list(result.warnings)
        lay.addWidget(muted(f"Dosyalardan gelen uyarılar ({len(warns)}):"))
        self.warn_box = QPlainTextEdit("\n".join("• " + w for w in warns) or "Uyarı yok.")
        self.warn_box.setReadOnly(True)
        self.warn_box.setMaximumHeight(150)
        lay.addWidget(self.warn_box)

        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet(f"color: {RED}; font-weight: 600; background: transparent;")
        lay.addWidget(self.msg)
        bar = QHBoxLayout()
        bar.addStretch()
        cancel = QPushButton("Vazgeç")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Binaları ekle")
        ok.setObjectName("primary")
        ok.clicked.connect(self.try_accept)
        bar.addWidget(cancel)
        bar.addWidget(ok)
        lay.addLayout(bar)

    def _fill_row(self, i: int, s):
        t = self.table
        inc = QCheckBox()
        inc.setChecked(True)
        cell = QWidget()
        cl = QHBoxLayout(cell)
        cl.setContentsMargins(8, 0, 0, 0)
        cl.addWidget(inc)
        t.setCellWidget(i, 0, cell)
        name_it = QTableWidgetItem(s.name)
        name_it.setFlags(name_it.flags() & ~Qt.ItemIsEditable)
        name_it.setToolTip(f"{s.source}\nBiçim: {s.kind}\n" + "\n".join(s.warnings[:8]))
        t.setItem(i, 1, name_it)
        util = PremiumCombo()
        for u in UtilityType:
            util.addItem(UTIL_NAMES[u], u)
        util.setCurrentIndex(list(UtilityType).index(s.utility))
        t.setCellWidget(i, 2, util)
        (y0, m0), (y1, m1) = s.period
        unit = "m³" if s.utility == UtilityType.WATER else "kWh"
        for c, text in ((3, f"{m0}/{y0} – {m1}/{y1}"), (4, f"{fmt(s.total)} {unit}"),
                        (5, str(sum(1 for v in s.consumption.values() if v > 0))),
                        (6, "var" if s.cost else "yok (tarife)")):
            it = QTableWidgetItem(text)
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            if c == 6 and not s.cost:
                it.setForeground(Qt.GlobalColor.yellow)
            t.setItem(i, c, it)
        target = PremiumCombo()
        target.addItem(NEW, None)
        for bid, bname in self.buildings:
            target.addItem(f"→ {bname}", bid)
        t.setCellWidget(i, 7, target)
        sug, why = suggest_building(s.name, self.buildings, self.aliases)
        if sug is not None:
            target.setCurrentIndex(max(0, target.findData(sug)))
            target.setToolTip(f"Önerildi: {why}. Değiştirebilirsiniz.")
        bname = QLineEdit(s.name.title() if s.name.isupper() else s.name)
        t.setCellWidget(i, 8, bname)
        use = PremiumCombo()
        use.addItems(USE_TYPES)
        use.setCurrentText(guess_use_type(s.name))
        t.setCellWidget(i, 9, use)
        area = QDoubleSpinBox()
        area.setRange(0, 5_000_000)
        area.setDecimals(0)
        area.setSpecialValueText("—")
        t.setCellWidget(i, 10, area)
        floors = QSpinBox()
        floors.setRange(1, 200)
        t.setCellWidget(i, 11, floors)
        w = dict(inc=inc, util=util, target=target, name=bname, use=use, area=area, floors=floors)

        def on_target(_=None, w=w):
            new = w["target"].currentData() is None
            for k in ("name", "use", "area", "floors"):
                w[k].setEnabled(new)
        target.currentIndexChanged.connect(on_target)
        on_target()
        self.widgets.append(w)

    def assignments(self) -> list[Assignment]:
        return [Assignment(include=w["inc"].isChecked(), name=w["name"].text(), utility=UtilityType(w["util"].currentData()),
                           target=w["target"].currentData(), use_type=w["use"].currentText(),
                           area_m2=w["area"].value(), floors=w["floors"].value()) for w in self.widgets]

    def _latlon(self):
        txt = self.latlon.text().replace(";", ",").strip()
        if not txt:
            return None, None
        try:
            a, b = (float(x) for x in txt.split(",")[:2])
        except ValueError:
            raise ValueError("Konum «enlem, boylam» biçiminde olmalı (ör. 41.01, 28.98).")
        if not (-90 <= a <= 90 and -180 <= b <= 180):
            raise ValueError("Konum aralık dışında.")
        return a, b

    def try_accept(self):
        try:
            lat, lon = self._latlon()
        except ValueError as e:
            self.msg.setText(str(e))
            return
        plan = build_plan(self.series, self.assignments(), self.tariffs, lat, lon, self.address.text().strip(),
                          fill_missing=self.fill_box.isChecked())
        if plan.errors:
            shown = plan.errors[:6]
            self.msg.setText("Düzeltilmesi gerekenler:  " + "   •  ".join(shown) + (f"   … ve {len(plan.errors) - 6} tane daha" if len(plan.errors) > 6 else ""))
            return
        if not plan.new and not plan.updates:
            self.msg.setText("Hiçbir satır seçilmedi.")
            return
        if plan.cost_estimated:
            self.msg.setStyleSheet(f"color: {AMBER}; font-weight: 600; background: transparent;")
        self.plan = plan
        self.accept()
