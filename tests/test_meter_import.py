"""Kurum sayaç tabloları içe aktarma: yapay dosyalarla (gerçek kurum verisi testlere KONMAZ)."""
from __future__ import annotations

import pytest
from openpyxl import Workbook

from edifice.invoice import GAS_KWH_PER_SM3
from edifice.meter_import import Assignment, build_plan, clean_name, guess_use_type, parse_files
from edifice.models import UtilityType

AYLAR = ["OCAK", "ŞUBAT", "MART", "NİSAN", "MAYIS", "HAZİRAN", "TEMMUZ", "AĞUSTOS", "EYLÜL", "EKİM", "KASIM", "ARALIK"]


def _matrix(path, year=2023):
    wb = Workbook()
    ws = wb.active
    ws.title = "Sayfa1"
    ws["B1"] = f"{year} DOĞALGAZ SAYAÇLARI"
    ws.append([])
    ws.cell(2, 1, "NO")
    ws.cell(2, 2, "SAYAÇ")
    for j, a in enumerate(AYLAR):
        ws.cell(2, 4 + j, a)
    gas_a = [1000, 900, 700, 400, 100, 0, 0, 0, 50, 300, 600, 950]
    rows = [("A BLOK", gas_a, [9.0 * v for v in gas_a]), ("B LAB", [200] * 12, None)]
    r = 3
    for name, m3, tl in rows:
        ws.cell(r, 2, name)
        ws.cell(r, 3, "TUTAR (TL)")
        if tl:
            for j, v in enumerate(tl):
                ws.cell(r, 4 + j, v)
        ws.cell(r + 1, 3, "TÜKETİM M³")
        for j, v in enumerate(m3):
            ws.cell(r + 1, 4 + j, v)
        r += 2
    ws.cell(r, 2, "GENEL TOPLAM")
    ws.cell(r, 4, 99999)
    wb.save(path)
    return gas_a


def _daily(path, year, title, util_word="DOĞALGAZ", spike=None, maintenance_month=None):
    wb = Workbook()
    ws = wb.active
    ws.title = "KAZAN"
    ws["A1"] = f"KAZAN DAİRESİ {year} YILI {util_word} TÜKETİMİ"
    ws.cell(2, 2, year - 1)                   # bazı dosyalarda ay satırında yanlış yıl yazar
    for j, a in enumerate(AYLAR):
        ws.cell(2, 3 + j, a)
    ws["P1"] = f"KAZAN DAİRESİ {year} YILI FUEL OİL TÜKETİMİ"
    for j, a in enumerate(AYLAR):
        ws.cell(2, 18 + j, a)
    for d in range(1, 32):
        ws.cell(2 + d, 1, d)
        ws.cell(2 + d, 2, "Günlük m³")
        ws.cell(2 + d, 16, d)
        for j in range(12):
            if d > [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][j]:
                continue
            if maintenance_month == j + 1:
                ws.cell(2 + d, 3 + j, "Bakım")
            else:
                ws.cell(2 + d, 3 + j, 100)
    if spike:
        ws.cell(2 + spike[1], 3 + spike[0] - 1, 50_000)
    wb.save(path)


def test_matrix_amount_and_cost_rows(tmp_path):
    p = tmp_path / "2023 doğalgaz.xlsx"
    gas_a = _matrix(p)
    res = parse_files([str(p)])
    names = {s.name: s for s in res.series}
    assert set(names) == {"A BLOK", "B LAB"}           # toplam satırı alınmaz
    a = names["A BLOK"]
    assert a.utility == UtilityType.GAS
    assert a.consumption[(2023, 1)] == pytest.approx(1000 * GAS_KWH_PER_SM3)
    assert a.cost[(2023, 1)] == pytest.approx(9000)
    assert sum(1 for v in a.consumption.values() if v > 0) == 9
    assert not names["B LAB"].cost and any("tutar yok" in w for w in names["B LAB"].warnings)


def test_unit_price_check_flags_wrong_month(tmp_path):
    p = tmp_path / "2023 doğalgaz.xlsx"
    _matrix(p)
    from openpyxl import load_workbook
    wb = load_workbook(p)
    wb.active.cell(4, 6, 50)                     # A BLOK mart m³ yanlış: 700 yerine 50 (tutar aynı kaldı)
    wb.save(p)
    a = next(s for s in parse_files([str(p)]).series if s.name == "A BLOK")
    assert any("3/2023" in w and "birim fiyat" in w for w in a.warnings)


def test_daily_sheet_totals_maintenance_outlier_and_other_fuel(tmp_path):
    p = tmp_path / "2025 ENDEKS.xlsx"
    _daily(p, 2025, "x", spike=(3, 10), maintenance_month=7)
    res = parse_files([str(p)])
    assert len(res.series) == 1                   # fuel oil bloğu okunmaz
    s = res.series[0]
    assert s.kind == "gün × ay" and s.utility == UtilityType.GAS
    assert s.name == "KAZAN DAİRESİ DOĞALGAZ"
    assert s.consumption[(2025, 1)] == pytest.approx(31 * 100 * GAS_KWH_PER_SM3)
    assert s.days[(2025, 7)] == (0, 31)
    assert any("bakım" in w for w in s.warnings)
    assert any("10.03.2025" in w for w in s.warnings)                  # aykırı gün
    assert any("2024" in w and "2025 kullanıldı" in w for w in s.warnings)
    assert any("fuel" in w.lower() for w in res.warnings)


def test_daily_unread_months_are_not_zero_and_water_only_year_is_not_base(tmp_path):
    p = tmp_path / "2026.xlsx"
    _daily(p, 2026, "x", util_word="SU")
    from openpyxl import load_workbook
    wb = load_workbook(p)
    ws = wb.active
    for d in range(1, 32):
        ws.cell(2 + d, 3 + 10).value = None     # kasım ve aralık henüz okunmadı
        ws.cell(2 + d, 3 + 11).value = None
    wb.save(p)
    s = parse_files([str(p)]).series[0]
    assert s.utility == UtilityType.WATER and (2026, 11) not in s.consumption and (2026, 10) in s.consumption
    from edifice.engine.kpi import latest_full_year
    from edifice.models import UtilityReading
    rd = [UtilityReading(UtilityType.GAS, 2025, m, 100.0, 1.0) for m in range(1, 13)]
    rd += [UtilityReading(UtilityType.WATER, 2026, m, 5.0, 1.0) for m in range(1, 13)]
    assert latest_full_year(rd) == 2025


def test_two_years_merge_into_one_series(tmp_path):
    a, b = tmp_path / "2024.xlsx", tmp_path / "2025.xlsx"
    _daily(a, 2024, "x")
    _daily(b, 2025, "x")
    res = parse_files([str(a), str(b)])
    assert len(res.series) == 1
    assert {k[0] for k in res.series[0].consumption} == {2024, 2025}


def test_period_rows_with_type_labels(tmp_path):
    p = tmp_path / "analiz.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["TESİS", "YIL", "AY", "TÜR", "MİKTAR (kWh)", "TÜR", "MİKTAR (M3)", "TÜR", "MİKTAR (kg)"])
    for m, a in enumerate(AYLAR[:6], start=1):
        ws.append(["Merkez", 2024, a, "ELEKTRİK", 1000 * m, "DOĞALGAZ", 10 * m, "Fuel Oil", 5, None, "Doğalgaz", 8250])
    ws.cell(1, 11, "Katsayılar")                 # yan tablo: başlığı miktar değil, okunmamalı
    wb.save(p)
    res = parse_files([str(p)])
    by = {s.utility: s for s in res.series}
    assert by[UtilityType.ELECTRICITY].consumption[(2024, 3)] == 3000
    assert by[UtilityType.GAS].consumption[(2024, 2)] == pytest.approx(20 * GAS_KWH_PER_SM3)
    assert any("Fuel Oil" in w for s in res.series for w in s.warnings)


def _period_file(path, header_period, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(["NO", "ABONE ADI", f"{header_period} İLK OKUMA", "SON OKUMA", "TÜKETİM", "TUTAR"])
    for i, (n, a, b, c) in enumerate(rows, start=1):
        ws.append([i, n, a, b, c, c * 50])
    wb.save(path)


def test_reading_periods_split_by_days_and_chain_check(tmp_path):
    p1, p2 = tmp_path / "su 01.03.2026-01.05.2026.xlsx", tmp_path / "su 01.05.2026-01.08.2026.xlsx"
    _period_file(p1, "01.03.2026-01.05.2026", [("DÜKKAN 1", 100, 161, 61), ("DÜKKAN 2", 0, 0, 0)])
    _period_file(p2, "01.05.2026-01.008.2026", [("DÜKKAN 1", 170, 262, 92), ("DÜKKAN 2", 0, 9, 9)])   # başlıkta yazım hatası
    res = parse_files([str(p1), str(p2)])
    k = next(s for s in res.series if s.name == "DÜKKAN 1")
    assert k.utility == UtilityType.WATER
    assert sum(k.consumption.values()) == pytest.approx(61 + 92)
    assert k.consumption[(2026, 3)] == pytest.approx(31)                 # 31 gün × 1 m³/gün
    assert k.consumption[(2026, 6)] == pytest.approx(30)
    assert any("zinciri kopuk" in w for w in k.warnings)                 # 161 ≠ 170
    assert any(s.name == "DÜKKAN 2" for s in res.series)                   # ilk dönem 0 olsa da ikinci dönem var


def test_unrecognised_and_empty(tmp_path):
    p = tmp_path / "x.xlsx"
    wb = Workbook()
    wb.active.append(["rastgele", "metin"])
    wb.create_sheet("Boş")
    wb.save(p)
    res = parse_files([str(p)])
    assert not res.series and any("tanınmadı" in w for w in res.warnings) and any("boş" in w for w in res.warnings)
    assert parse_files([str(tmp_path / "yok.xlsx")]).warnings


def test_clean_name_and_use_guess():
    assert clean_name("MERKEZ  2024 YILI SU  TÜKETİMİ( KUYU 2 )") == "MERKEZ SU (KUYU 2)"
    assert guess_use_type("ÖĞRENCİ YURDU A") == "Konut"
    assert guess_use_type("MİSAFİR KONUKEVİ") == "Otel"
    assert guess_use_type("ELEKTRİK MÜH.") == "Okul"


def test_build_plan_groups_requires_area_and_sums_meters(tmp_path):
    p = tmp_path / "2023 doğalgaz.xlsx"
    _matrix(p)
    series = parse_files([str(p)]).series
    tariffs = {UtilityType.GAS: 1.3}
    same = [Assignment(True, "Kampüs Binası", s.utility, None, "Okul", 1000, 2) for s in series]
    plan = build_plan(series, same, tariffs, 41.0, 29.0, "İl")
    assert not plan.errors and len(plan.new) == 1
    b, rows = plan.new[0]
    assert b.lat == 41.0 and b.floor_area_m2 == 1000
    jan = next(r for r in rows if (r.year, r.month) == (2023, 1))
    assert jan.consumption == pytest.approx((1000 + 200) * GAS_KWH_PER_SM3)   # iki sayaç toplandı
    assert jan.cost == pytest.approx(9000 + 200 * GAS_KWH_PER_SM3 * 1.3)      # B LAB tutarı tarifeden
    assert plan.conflicts and plan.cost_estimated == 12
    no_area = [Assignment(True, s.name, s.utility, None, "Okul", 0, 1) for s in series]
    assert len(build_plan(series, no_area, tariffs).errors) == 2
    to_existing = [Assignment(True, "", s.utility, 7) for s in series]
    plan = build_plan(series, to_existing, tariffs)
    assert not plan.errors and list(plan.updates) == [7] and not plan.new
    none = [Assignment(False, s.name, s.utility) for s in series]
    plan = build_plan(series, none, tariffs)
    assert not plan.new and not plan.updates


def test_dialog_and_main_window_flow(tmp_path, monkeypatch):
    """Pencere: alan girilmeden kabul etmez; alan girilince yeni binalar kaydedilir, mevcut binaya bağlanan satır birleşir."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QDialog
    from edifice.db import Store
    from edifice.ui import meter_dialog
    from edifice.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    p = tmp_path / "2023 doğalgaz.xlsx"
    _matrix(p)
    store = Store(":memory:")
    demo = store.seed_demo()
    w = MainWindow(store.load_project(demo), store)
    res = parse_files([str(p)])
    dlg = meter_dialog.MeterImportDialog(w, res, store.list_buildings(), {UtilityType.GAS: 1.3})
    dlg.try_accept()
    assert dlg.plan is None and "alan" in dlg.msg.text()
    dlg.widgets[0]["area"].setValue(2500)
    dlg.widgets[1]["target"].setCurrentIndex(1)                  # B LAB -> demo binaya
    dlg.latlon.setText("41.0, 29.0")
    dlg.try_accept()
    assert dlg.plan is not None and len(dlg.plan.new) == 1 and list(dlg.plan.updates) == [demo]

    class Fake(meter_dialog.MeterImportDialog):
        def exec(self):
            self.widgets[0]["area"].setValue(2500)
            self.widgets[1]["target"].setCurrentIndex(1)
            self.try_accept()
            return QDialog.Accepted
    monkeypatch.setattr(meter_dialog, "MeterImportDialog", Fake)
    before = store.count()
    w.import_meter_tables([str(p)])
    assert store.count() == before + 1
    names = dict((n, i) for i, n in store.list_buildings())
    newp = store.load_project(names["A Blok"])
    assert newp.building.floor_area_m2 == 2500 and newp.building.use_type == "Karma"
    assert w.project.building.name == "A Blok"
    demo_p = store.load_project(demo)
    assert any(r.year == 2023 and r.utility == UtilityType.GAS for r in demo_p.readings)

    # eşleştirmeler hatırlandı: aynı dosya tekrar gelince iki satır da doğru binaya önerilir
    assert {b for b in store.load_aliases().values()} == {names["A Blok"], demo}
    seen = {}

    class Again(meter_dialog.MeterImportDialog):
        def exec(self):
            seen.update({s.name: w_["target"].currentData() for s, w_ in zip(self.series, self.widgets)})
            return QDialog.Rejected
    monkeypatch.setattr(meter_dialog, "MeterImportDialog", Again)
    w.import_meter_tables([str(p)])
    assert sorted(seen.values()) == sorted([names["A Blok"], demo])
    store.delete_building(names["A Blok"])                        # silinen binanın eşleştirmesi de gider
    assert set(store.load_aliases().values()) == {demo}


def test_name_key_and_suggestions():
    from edifice.meter_import import name_key, suggest_building
    assert name_key("12.LAB BİNASI 2023") == name_key("12. lab binası")
    bl = [(1, "12. Lab"), (2, "Misafirhane A Blok"), (3, "Misafirhane B Blok"), (4, "Merkez"), (5, "MERKEZ")]
    assert suggest_building("12.LAB BİNASI", bl, {}) == (1, "aynı ad")
    assert suggest_building("MİSAFİRHANE A BLOK", bl, {})[0] == 2
    assert suggest_building("Merkez", bl, {}) == (None, "")             # iki aday: öneri yok
    assert suggest_building("8. ATÖLYE", bl, {name_key("8. Atölye"): 3}) == (3, "hatırlanan eşleştirme")
    assert suggest_building("8. ATÖLYE", bl, {name_key("8. Atölye"): 99}) == (None, "")   # silinmiş bina


def test_partial_year_filled_or_rejected(tmp_path):
    p = tmp_path / "x 01.03.2026-01.05.2026.xlsx"
    _period_file(p, "01.03.2026-01.05.2026", [("DÜKKAN 1", 100, 161, 61)])
    series = parse_files([str(p)]).series
    a = [Assignment(True, "Dükkan", UtilityType.WATER, None, "Ticari / AVM", 120, 1)]
    plan = build_plan(series, a, {UtilityType.WATER: 38.0})
    assert not plan.errors and plan.filled
    rows = plan.new[0][1]
    assert {r.month for r in rows if r.year == 2026} == set(range(1, 13))
    assert sum(r.consumption for r in rows) == pytest.approx(61)
    from edifice.service import Project
    from edifice.models import Assumptions
    assert Project(plan.new[0][0], rows, [], [], Assumptions()).kpis().water_m3 == pytest.approx(61)
    plan = build_plan(series, a, {}, fill_missing=False)
    assert plan.errors and "12 ay" in plan.errors[0]
