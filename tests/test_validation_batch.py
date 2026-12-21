"""Toplu doğrulama hattı: yapay (bilinen gerçekli) binalarda doğru sınıflandırma, hataya dayanıklılık, Excel ve CLI.
Tüm veriler yapaydır; gerçek kurum adı/sayısı kullanılmaz."""
import random
import subprocess
import sys
from pathlib import Path

from openpyxl import load_workbook

from edifice.models import Assumptions, Building, UtilityReading, UtilityType
from edifice.service import Project
from edifice.validation_batch import run, summary_text, write_xlsx

HDD = [450, 380, 300, 150, 50, 0, 0, 0, 20, 140, 280, 420]
YEARS = [2021, 2022, 2023, 2024]


def _proj(name, drift=0.0, noise=0.02, seed=1, area=5000.0, use="Ofis"):
    rnd = random.Random(seed)
    rd, dd = [], {}
    for k, y in enumerate(YEARS):
        for m in range(12):
            h = HDD[m] * (1 + 0.1 * rnd.uniform(-1, 1))
            dd[(y, m + 1)] = (h, 0.0, 30)
            gas = (20000 + 400 * h) * (1 + drift * k) * (1 + noise * rnd.uniform(-1, 1))
            el = 50000 * (1 + noise * rnd.uniform(-1, 1))
            rd += [UtilityReading(UtilityType.GAS, y, m + 1, gas, gas * 1.3),
                   UtilityReading(UtilityType.ELECTRICITY, y, m + 1, el, el * 4)]
    return Project(Building(name, "", use, area, 2000, 3, 50), rd, [], [], Assumptions()), dd


def _set():
    projs, weather = [], {}
    for i, (drift, seed) in enumerate([(0.0, 1), (0.0, 2), (0.0, 3), (0.2, 4)]):
        p, dd = _proj(f"Yapay Bina {i + 1}", drift=drift, seed=seed, area=4000 + 500 * i)
        projs.append(p)
        weather[i] = dd
    nodata, _ = _proj("Yapay Bina 5 (hava yok)", seed=5)
    projs.append(nodata)
    return projs, weather


def test_batch_classifies_known_truth():
    projs, weather = _set()
    rep = run(projs, weather)
    assert len(rep.rows) == 5
    gas = rep.summaries[UtilityType.GAS]
    assert gas.n_tested == 4 and gas.n_passed == 3            # 3 kararlı bina geçer, kayan bina kalır
    drifted = rep.rows[3].test_of(UtilityType.GAS)
    assert not drifted.passed and drifted.stats.nmbe > 0.05
    assert rep.rows[4].test_of(UtilityType.GAS) is None and not rep.rows[4].has_weather
    assert any("hava verisi yok" in n for n in rep.notes)
    assert rep.portfolio.ok and len(rep.portfolio.rows) == 5
    txt = summary_text(rep)
    assert "Doğalgaz: 4 binada" in txt and "%75" in txt


def test_batch_survives_broken_buildings():
    projs, weather = _set()
    empty = Project(Building("Boş", "", "Ofis", 1000, 2000, 1, 10), [], [], [], Assumptions())
    zero_area = Project(Building("Alansız", "", "Ofis", 0.0, 2000, 1, 10), projs[0].readings, [], [], Assumptions())
    rep = run(projs + [empty, zero_area], weather)
    assert len(rep.rows) == 7
    assert rep.rows[5].eui is None and "KPI yok" in rep.rows[5].error
    assert rep.summaries[UtilityType.GAS].n_tested == 4


def test_xlsx_report(tmp_path):
    projs, weather = _set()
    out = write_xlsx(run(projs, weather), str(tmp_path / "r.xlsx"))
    wb = load_workbook(out)
    assert wb.sheetnames == ["Özet", "Bina bazında", "Binalar arası"]
    ws = wb["Bina bazında"]
    assert ws.max_row == 1 + 2 * 5
    results = [ws.cell(r, 11).value for r in range(2, ws.max_row + 1)]
    assert results.count("Kaldı") >= 1 and "Sınanamadı" in results


def test_cli_does_not_modify_source_db(tmp_path):
    from edifice.db import Store
    db = tmp_path / "e.db"
    s = Store(str(db))
    projs, weather = _set()
    for i, p in enumerate(projs[:4]):
        p.building.lat, p.building.lon = 39.0 + i, 32.0
        s.save_building(p.building, p.readings, p.equipment)
        s.save_weather(p.building.lat, p.building.lon, weather[i])
    s.conn.close()
    before = db.read_bytes()
    out = tmp_path / "rapor.xlsx"
    root = Path(__file__).resolve().parent.parent
    r = subprocess.run([sys.executable, str(root / "tools" / "validate_dataset.py"), "--db", str(db), "--out", str(out)],
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
    assert out.exists() and "Doğalgaz: 4 binada" in r.stdout
    assert db.read_bytes() == before
