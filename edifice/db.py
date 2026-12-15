"""SQLite kayıt katmanı: bina, tüketim ve ekipman. Ham veri burada, hesaplananlar motorda."""
from __future__ import annotations

import json
from datetime import datetime
import os
import sqlite3
from pathlib import Path

from .models import Assumptions, Building, Equipment, Opportunity, UtilityReading, UtilityType
from .service import Project
from . import mock_data

SCHEMA = """
CREATE TABLE IF NOT EXISTS buildings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, address TEXT, use_type TEXT,
  floor_area_m2 REAL, year_built INTEGER, floors INTEGER, occupants INTEGER,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS readings (
  building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
  utility TEXT NOT NULL, year INTEGER NOT NULL, month INTEGER NOT NULL,
  consumption REAL NOT NULL, cost REAL NOT NULL,
  PRIMARY KEY (building_id, utility, year, month));
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS opportunities (
  code TEXT PRIMARY KEY, name TEXT, category TEXT, affects TEXT, saving_pct REAL, capex_per_m2 REAL,
  description TEXT, position INTEGER);
CREATE TABLE IF NOT EXISTS projects (
  building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
  code TEXT NOT NULL, status TEXT NOT NULL, year INTEGER NOT NULL, PRIMARY KEY (building_id, code));
CREATE TABLE IF NOT EXISTS forecasts (building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
  utility TEXT NOT NULL, year INTEGER NOT NULL, month INTEGER NOT NULL, predicted REAL, lo REAL, hi REAL, created TEXT, model TEXT,
  digest TEXT, PRIMARY KEY (building_id, utility, year, month));
CREATE TABLE IF NOT EXISTS name_aliases (alias TEXT PRIMARY KEY, building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
  label TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS weather (lat REAL NOT NULL, lon REAL NOT NULL, year INTEGER NOT NULL, month INTEGER NOT NULL,
  hdd REAL, cdd REAL, days INTEGER, PRIMARY KEY (lat, lon, year, month));
CREATE TABLE IF NOT EXISTS solar (lat REAL NOT NULL, lon REAL NOT NULL, angle REAL NOT NULL, aspect REAL NOT NULL, month INTEGER NOT NULL,
  kwh_per_kwp REAL, PRIMARY KEY (lat, lon, angle, aspect, month));
CREATE TABLE IF NOT EXISTS weather_daily (lat REAL NOT NULL, lon REAL NOT NULL, day TEXT NOT NULL, tmean REAL, tmin REAL, tmax REAL,
  PRIMARY KEY (lat, lon, day));
CREATE TABLE IF NOT EXISTS climate_live (lat REAL NOT NULL, lon REAL NOT NULL, payload TEXT NOT NULL, fetched_at TEXT NOT NULL, PRIMARY KEY (lat, lon));
CREATE TABLE IF NOT EXISTS crrem_pathways (metric TEXT NOT NULL, country TEXT NOT NULL, ptype TEXT NOT NULL, year INTEGER NOT NULL, value REAL,
  PRIMARY KEY (metric, country, ptype, year));
CREATE TABLE IF NOT EXISTS crrem_grid (country TEXT NOT NULL, year INTEGER NOT NULL, ef REAL, PRIMARY KEY (country, year));
CREATE TABLE IF NOT EXISTS ai_unknown (id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT NOT NULL UNIQUE, asked_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS ai_examples (id INTEGER PRIMARY KEY AUTOINCREMENT, intent TEXT NOT NULL, text TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS scenarios (
  building_id INTEGER PRIMARY KEY REFERENCES buildings(id) ON DELETE CASCADE, codes TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS partners (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, country TEXT, category TEXT, rating REAL, contact TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS certificates (
  id INTEGER PRIMARY KEY AUTOINCREMENT, building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
  scheme TEXT NOT NULL, level TEXT, issued TEXT, expires TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS finance_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT, building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, name TEXT, amount REAL, rate_pct REAL, term_years REAL, status TEXT);
CREATE TABLE IF NOT EXISTS report_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, building_id INTEGER, kind TEXT NOT NULL, path TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS interval_data (
  building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE, ts TEXT NOT NULL, kw REAL NOT NULL,
  PRIMARY KEY (building_id, ts));
CREATE TABLE IF NOT EXISTS incentive_terms (
  program TEXT PRIMARY KEY, grant_pct REAL NOT NULL DEFAULT 0, cap REAL, verified INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS equipment (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
  category TEXT, name TEXT, year_installed INTEGER, condition INTEGER, notes TEXT);
CREATE TABLE IF NOT EXISTS envelope (
  building_id INTEGER PRIMARY KEY REFERENCES buildings(id) ON DELETE CASCADE, data TEXT NOT NULL);
"""


def default_path() -> str:
    env = os.environ.get("EDIFICE_DB")
    if env:
        return env
    d = Path.home() / ".edifice"
    d.mkdir(exist_ok=True)
    return str(d / "edifice.db")


def assumptions_to_json(a: Assumptions) -> str:
    return json.dumps({
        "emission": {k.value: v for k, v in a.emission_factor_kg_per_kwh.items()},
        "benchmark_eui": a.benchmark_eui_kwh_m2, "benchmark_carbon": a.benchmark_carbon_kg_m2,
        "eui_by_use": a.benchmark_eui_by_use,
        "benchmark_water": a.benchmark_water_m3_m2, "target_eui": a.target_eui_kwh_m2,
        "equipment_life": a.equipment_life_years, "weights": a.health_weights,
        "tariffs": {k.value: v for k, v in a.default_tariffs.items()},
        "finance": {"discount": a.discount_rate, "escalation": a.energy_escalation, "horizon": a.horizon_years,
                    "degradation": a.savings_degradation}}, ensure_ascii=False)


def assumptions_from_json(text: str) -> Assumptions:
    d, a = json.loads(text), Assumptions()
    a.emission_factor_kg_per_kwh = {UtilityType(k): v for k, v in d["emission"].items()}
    a.benchmark_eui_kwh_m2, a.benchmark_carbon_kg_m2 = d["benchmark_eui"], d.get("benchmark_carbon")
    if d.get("eui_by_use"):
        a.benchmark_eui_by_use = d["eui_by_use"]
    a.benchmark_water_m3_m2, a.target_eui_kwh_m2 = d["benchmark_water"], d["target_eui"]
    a.equipment_life_years, a.health_weights = d["equipment_life"], d["weights"]
    a.default_tariffs = {UtilityType(k): v for k, v in d["tariffs"].items()}
    f = d.get("finance")
    if f:
        a.discount_rate, a.energy_escalation = f["discount"], f["escalation"]
        a.horizon_years, a.savings_degradation = int(f["horizon"]), f["degradation"]
    return a


class Store:
    def __init__(self, path: str | None = None):
        self.path = str(path or default_path())
        self.conn = sqlite3.connect(self.path)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(buildings)")}
        pcols = {r[1] for r in self.conn.execute("PRAGMA table_info(projects)")}
        if "spent" not in pcols:
            self.conn.execute("ALTER TABLE projects ADD COLUMN spent REAL NOT NULL DEFAULT 0")
        if "month" not in pcols:
            self.conn.execute("ALTER TABLE projects ADD COLUMN month INTEGER NOT NULL DEFAULT 1")
        for c in ("lat", "lon"):
            if c not in cols:
                self.conn.execute(f"ALTER TABLE buildings ADD COLUMN {c} REAL")
        self.conn.execute("UPDATE buildings SET lat=41.0082, lon=28.9784 WHERE name='Demo Ofis Binası' AND lat IS NULL")
        self.conn.commit()
        self._migrate_evidence_defaults()

    EVIDENCE_VERSION = "3"

    def _migrate_evidence_defaults(self):
        """Kanıta dayalı varsayılanlara geçiş: eski (kaynaksız) kayıtlı varsayımlar ve katalog bir kez sıfırlanır."""
        row = self.conn.execute("SELECT value FROM settings WHERE key='evidence_version'").fetchone()
        if row and row[0] == self.EVIDENCE_VERSION:
            self._migrate_gas_ef_gcv()
            return
        with self.conn:
            self.conn.execute("DELETE FROM settings WHERE key='assumptions'")
            self.conn.execute("DELETE FROM opportunities")
            self.conn.execute("INSERT OR REPLACE INTO settings VALUES ('evidence_version', ?)", (self.EVIDENCE_VERSION,))
            self.conn.execute("INSERT OR REPLACE INTO settings VALUES ('gas_ef_gcv', '1')")

    def _migrate_gas_ef_gcv(self):
        """Doğalgaz emisyon faktörü üst ısıl değer bazına (0,202 -> 0,182) bir kez taşınır; kullanıcı başka bir değer girdiyse dokunulmaz."""
        if self.conn.execute("SELECT 1 FROM settings WHERE key='gas_ef_gcv'").fetchone():
            return
        with self.conn:
            row = self.conn.execute("SELECT value FROM settings WHERE key='assumptions'").fetchone()
            if row:
                try:
                    d = json.loads(row[0])
                    if abs(float(d.get("emission", {}).get("gas", 0)) - 0.202) < 1e-9:
                        d["emission"]["gas"] = 0.182
                        self.conn.execute("UPDATE settings SET value=? WHERE key='assumptions'", (json.dumps(d, ensure_ascii=False),))
                except (ValueError, TypeError, AttributeError):
                    pass
            self.conn.execute("INSERT OR REPLACE INTO settings VALUES ('gas_ef_gcv', '1')")

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str):
        with self.conn:
            if value:
                self.conn.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))
            else:
                self.conn.execute("DELETE FROM settings WHERE key=?", (key,))

    # ---- varsayımlar ve öneri kataloğu
    def load_assumptions(self) -> Assumptions:
        row = self.conn.execute("SELECT value FROM settings WHERE key='assumptions'").fetchone()
        return assumptions_from_json(row[0]) if row else Assumptions()

    def save_assumptions(self, a: Assumptions):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO settings VALUES ('assumptions', ?)", (assumptions_to_json(a),))

    def reset_settings(self):
        with self.conn:
            self.conn.execute("DELETE FROM settings WHERE key='assumptions'")
            self.conn.execute("DELETE FROM opportunities")

    def load_opportunities(self) -> list[Opportunity]:
        rows = self.conn.execute(
            "SELECT code,name,category,affects,saving_pct,capex_per_m2,description FROM opportunities ORDER BY position").fetchall()
        defaults = {o.code: o for o in mock_data.opportunities()}
        if not rows:
            return list(defaults.values())
        out = []
        for c, n, cat, aff, sp, cx, desc in rows:
            d = defaults.get(c)
            changed = d is not None and abs(sp - d.saving_pct) > 1e-9
            out.append(Opportunity(c, n, cat, UtilityType(aff), sp, cx, desc,
                                   d.saving_low if d else None, d.saving_high if d else None,
                                   d.evidence if d else (), d.evidence_level if d else "varsayım",
                                   (d.basis if not changed else "Kullanıcı değeri (Ayarlar); literatür aralığı için varsayılana bakın.") if d else ""))
        return out

    def save_opportunities(self, opps: list[Opportunity]):
        with self.conn:
            self.conn.execute("DELETE FROM opportunities")
            self.conn.executemany("INSERT INTO opportunities VALUES (?,?,?,?,?,?,?,?)", [
                (o.code, o.name, o.category, o.affects.value, o.saving_pct, o.capex_per_m2, o.description, i)
                for i, o in enumerate(opps)])

    def update_building(self, bid: int, b: Building, readings: list[UtilityReading], equipment: list[Equipment]):
        with self.conn:
            self.conn.execute(
                "UPDATE buildings SET name=?,address=?,use_type=?,floor_area_m2=?,year_built=?,floors=?,occupants=?,lat=?,lon=? WHERE id=?",
                (b.name, b.address, b.use_type, b.floor_area_m2, b.year_built, b.floors, b.occupants, b.lat, b.lon, bid))
            self.conn.execute("DELETE FROM readings WHERE building_id=?", (bid,))
            self.conn.execute("DELETE FROM equipment WHERE building_id=?", (bid,))
            self.conn.executemany("INSERT INTO readings VALUES (?,?,?,?,?,?)",
                                  [(bid, r.utility.value, r.year, r.month, r.consumption, r.cost) for r in readings])
            self.conn.executemany(
                "INSERT INTO equipment (building_id,category,name,year_installed,condition,notes) VALUES (?,?,?,?,?,?)",
                [(bid, e.category, e.name, e.year_installed, e.condition, e.notes) for e in equipment])

    # ---- hava verisi önbelleği (0,1° ızgarasına yuvarlanmış konum)
    @staticmethod
    def weather_key(lat: float, lon: float) -> tuple[float, float]:
        return round(lat, 1), round(lon, 1)

    def save_weather(self, lat: float, lon: float, dd: dict):
        k = self.weather_key(lat, lon)
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO weather VALUES (?,?,?,?,?,?,?)",
                                  [(k[0], k[1], y, m, h, c, n) for (y, m), (h, c, n) in dd.items()])

    def clear_weather(self, lat: float, lon: float):
        k = self.weather_key(lat, lon)
        with self.conn:
            self.conn.execute("DELETE FROM weather WHERE lat=? AND lon=?", k)

    def load_weather(self, lat: float, lon: float) -> dict:
        k = self.weather_key(lat, lon)
        return {(y, m): (h, c, n) for y, m, h, c, n in self.conn.execute(
            "SELECT year, month, hdd, cdd, days FROM weather WHERE lat=? AND lon=?", k)}

    # ---- CRREM (kullanıcının kendi içe aktardığı resmî dosya; uygulamayla dağıtılmaz)
    def import_crrem(self, data) -> int:
        rows = [(m, c, t, y, v) for m, d in data.pathways.items() for (c, t), ys in d.items() for y, v in ys.items()]
        with self.conn:
            self.conn.execute("DELETE FROM crrem_pathways")
            self.conn.execute("DELETE FROM crrem_grid")
            self.conn.executemany("INSERT INTO crrem_pathways VALUES (?,?,?,?,?)", rows)
            self.conn.executemany("INSERT INTO crrem_grid VALUES (?,?,?)", [(c, y, e) for c, ys in data.grid.items() for y, e in ys.items()])
            self.conn.execute("INSERT OR REPLACE INTO settings VALUES ('crrem_meta', ?)",
                              (json.dumps({"version": data.version, "file": data.source_file, "imported": datetime.now().isoformat(timespec="seconds")}),))
        return len(rows)

    def crrem_meta(self) -> dict | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key='crrem_meta'").fetchone()
        return json.loads(row[0]) if row else None

    def crrem_options(self) -> tuple[list[str], list[str]]:
        c = [r[0] for r in self.conn.execute("SELECT DISTINCT country FROM crrem_pathways ORDER BY country")]
        t = [r[0] for r in self.conn.execute("SELECT DISTINCT ptype FROM crrem_pathways ORDER BY ptype")]
        return c, t

    def crrem_pathway(self, metric: str, country: str, ptype: str) -> dict[int, float]:
        return {y: v for y, v in self.conn.execute(
            "SELECT year, value FROM crrem_pathways WHERE metric=? AND country=? AND ptype=? ORDER BY year", (metric, country, ptype))}

    def crrem_grid(self, country: str) -> dict[int, float]:
        return {y: e for y, e in self.conn.execute("SELECT year, ef FROM crrem_grid WHERE country=? ORDER BY year", (country,))}

    def clear_crrem(self):
        with self.conn:
            for t in ("crrem_pathways", "crrem_grid"):
                self.conn.execute(f"DELETE FROM {t}")
            self.conn.execute("DELETE FROM settings WHERE key='crrem_meta'")

    # ---- anlık iklim (son çekim) ve günlük gözlem birikimi
    def save_climate(self, lat: float, lon: float, parsed: dict):
        k = self.weather_key(lat, lon)
        today = datetime.now().date().isoformat()
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO climate_live VALUES (?,?,?,?)", (k[0], k[1], json.dumps(parsed), datetime.now().isoformat(timespec="seconds")))
            self.conn.executemany("INSERT OR REPLACE INTO weather_daily VALUES (?,?,?,?,?,?)",
                                  [(k[0], k[1], d["date"], d["tmean"], d["tmin"], d["tmax"]) for d in parsed["daily"] if d["date"] < today])

    def load_climate(self, lat: float, lon: float) -> tuple[dict, str] | None:
        k = self.weather_key(lat, lon)
        row = self.conn.execute("SELECT payload, fetched_at FROM climate_live WHERE lat=? AND lon=?", k).fetchone()
        return (json.loads(row[0]), row[1]) if row else None

    def load_weather_daily(self, lat: float, lon: float) -> list[tuple[str, float]]:
        k = self.weather_key(lat, lon)
        return [(d, t) for d, t in self.conn.execute("SELECT day, tmean FROM weather_daily WHERE lat=? AND lon=? ORDER BY day", k)]

    # ---- GES verimi önbelleği (PVGIS, 1 kWp başına aylık kWh)
    def save_solar(self, lat: float, lon: float, angle: float, aspect: float, monthly: list[float]):
        k = self.weather_key(lat, lon)
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO solar VALUES (?,?,?,?,?,?)",
                                  [(k[0], k[1], angle, aspect, m + 1, v) for m, v in enumerate(monthly)])

    def load_solar(self, lat: float, lon: float, angle: float, aspect: float) -> list[float] | None:
        k = self.weather_key(lat, lon)
        rows = self.conn.execute("SELECT kwh_per_kwp FROM solar WHERE lat=? AND lon=? AND angle=? AND aspect=? ORDER BY month",
                                 (k[0], k[1], angle, aspect)).fetchall()
        return [r[0] for r in rows] if len(rows) == 12 else None

    # ---- asistan eğitimi
    def log_unknown(self, question: str):
        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO ai_unknown (question) VALUES (?)", (question.strip(),))

    def list_unknown(self) -> list[tuple[int, str]]:
        return self.conn.execute("SELECT id, question FROM ai_unknown ORDER BY id DESC").fetchall()

    def delete_unknown(self, uid: int):
        with self.conn:
            self.conn.execute("DELETE FROM ai_unknown WHERE id=?", (uid,))

    def add_example(self, intent: str, text: str):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO ai_examples (intent, text) VALUES (?, ?)", (intent, text.strip()))

    def list_examples(self) -> list[tuple[int, str, str]]:
        return self.conn.execute("SELECT id, intent, text FROM ai_examples ORDER BY id DESC").fetchall()

    def delete_example(self, eid: int):
        with self.conn:
            self.conn.execute("DELETE FROM ai_examples WHERE id=?", (eid,))

    def save_project(self, bid: int, code: str, status: str, year: int, month: int = 1):
        with self.conn:
            self.conn.execute("INSERT INTO projects (building_id, code, status, year, month) VALUES (?,?,?,?,?) "
                              "ON CONFLICT(building_id, code) DO UPDATE SET status=excluded.status, year=excluded.year, month=excluded.month",
                              (bid, code, status, year, month))

    def load_project_months(self, bid: int) -> dict[str, int]:
        return {c: m for c, m in self.conn.execute("SELECT code, month FROM projects WHERE building_id=?", (bid,))}

    def load_projects(self, bid: int) -> dict[str, tuple[str, int]]:
        return {c: (s, y) for c, s, y in self.conn.execute(
            "SELECT code,status,year FROM projects WHERE building_id=?", (bid,))}

    # ---- basit kayıt tabloları (Ortaklar, Sertifikalar, Finansman, Rapor geçmişi). Tablo/sütun adları beyaz listeden gelir.
    RECORDS = {"partners": ("name", "country", "category", "rating", "contact", "note"),
               "certificates": ("building_id", "scheme", "level", "issued", "expires", "note"),
               "finance_items": ("building_id", "kind", "name", "amount", "rate_pct", "term_years", "status"),
               "report_log": ("building_id", "kind", "path")}

    def add_record(self, table: str, values: dict) -> int:
        cols = self.RECORDS[table]
        with self.conn:
            cur = self.conn.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [values.get(c) for c in cols])
        return cur.lastrowid

    def list_records(self, table: str, building_id: int | None = None) -> list[dict]:
        cols = ("id",) + self.RECORDS[table] + (("created_at",) if table == "report_log" else ())
        where, args = ("WHERE building_id=?", (building_id,)) if building_id is not None and "building_id" in cols else ("", ())
        rows = self.conn.execute(f"SELECT {','.join(cols)} FROM {table} {where} ORDER BY id DESC", args).fetchall()
        return [dict(zip(cols, r)) for r in rows]

    def delete_record(self, table: str, rid: int):
        if table not in self.RECORDS:
            raise KeyError(table)
        with self.conn:
            self.conn.execute(f"DELETE FROM {table} WHERE id=?", (rid,))

    def save_project_spent(self, bid: int, code: str, spent: float):
        with self.conn:
            cur = self.conn.execute("UPDATE projects SET spent=? WHERE building_id=? AND code=?", (spent, bid, code))
            if not cur.rowcount:      # proje henüz kaydedilmemişse harcama için satır aç (durum: Planlanmadı)
                self.conn.execute("INSERT INTO projects (building_id, code, status, year, month, spent) VALUES (?,?,?,?,1,?)",
                                  (bid, code, "Planlanmadı", 2000, spent))

    def load_project_spent(self, bid: int) -> dict[str, float]:
        return {c: s for c, s in self.conn.execute("SELECT code,spent FROM projects WHERE building_id=?", (bid,))}

    def save_interval(self, bid: int, series) -> int:
        """Aralıklı yükü (kW) bina için yazar; aynı zaman damgaları değişir. Adım süresi `settings`te tutulur."""
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO interval_data VALUES (?,?,?)",
                                  [(bid, dt.isoformat(sep=" "), kw) for dt, kw in series.points])
            self.conn.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (f"interval_step_{bid}", repr(series.step_hours)))
        return len(series.points)

    def load_interval(self, bid: int):
        from datetime import datetime as _dt
        from .engine.loadprofile import Series
        rows = self.conn.execute("SELECT ts,kw FROM interval_data WHERE building_id=? ORDER BY ts", (bid,)).fetchall()
        step = float(self.get_setting(f"interval_step_{bid}", "1.0"))
        return Series([(_dt.fromisoformat(t), k) for t, k in rows], step)

    def clear_interval(self, bid: int):
        with self.conn:
            self.conn.execute("DELETE FROM interval_data WHERE building_id=?", (bid,))

    def save_incentive_terms(self, program: str, grant_pct: float, cap: float | None, verified: bool):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO incentive_terms VALUES (?,?,?,?)", (program, grant_pct, cap, int(verified)))

    def load_incentive_terms(self) -> dict:
        from .engine.incentives import Terms
        return {p: Terms(g, c, bool(v)) for p, g, c, v in self.conn.execute("SELECT program,grant_pct,cap,verified FROM incentive_terms")}

    def save_scenario(self, bid: int, codes: list[str]):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO scenarios VALUES (?, ?)", (bid, json.dumps(codes)))

    def save_envelope(self, bid: int, env: dict):
        """Fizik modeli girdisi (bina kabuğu, hava değişimi, verim, hedefler) JSON olarak."""
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO envelope (building_id, data) VALUES (?, ?)", (bid, json.dumps(env, ensure_ascii=False)))

    def load_envelope(self, bid: int | None) -> dict:
        if bid is None:
            return {}
        row = self.conn.execute("SELECT data FROM envelope WHERE building_id = ?", (bid,)).fetchone()
        try:
            return json.loads(row[0]) if row else {}
        except ValueError:
            return {}

    def load_scenario(self, bid: int) -> list[str]:
        row = self.conn.execute("SELECT codes FROM scenarios WHERE building_id=?", (bid,)).fetchone()
        return json.loads(row[0]) if row else []

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM buildings").fetchone()[0]

    def list_buildings(self) -> list[tuple[int, str]]:
        return self.conn.execute("SELECT id, name FROM buildings ORDER BY id").fetchall()

    def latest_id(self) -> int | None:
        row = self.conn.execute("SELECT MAX(id) FROM buildings").fetchone()
        return row[0]

    def save_building(self, b: Building, readings: list[UtilityReading], equipment: list[Equipment]) -> int:
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO buildings (name,address,use_type,floor_area_m2,year_built,floors,occupants,lat,lon) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (b.name, b.address, b.use_type, b.floor_area_m2, b.year_built, b.floors, b.occupants, b.lat, b.lon))
            bid = cur.lastrowid
            self.conn.executemany(
                "INSERT INTO readings VALUES (?,?,?,?,?,?)",
                [(bid, r.utility.value, r.year, r.month, r.consumption, r.cost) for r in readings])
            self.conn.executemany(
                "INSERT INTO equipment (building_id,category,name,year_installed,condition,notes) VALUES (?,?,?,?,?,?)",
                [(bid, e.category, e.name, e.year_installed, e.condition, e.notes) for e in equipment])
        return bid

    # ---- kilitli tahminler: bir kez yazılır, asla güncellenmez (INSERT OR IGNORE)
    def lock_forecasts(self, bid: int, forecasts) -> int:
        with self.conn:
            cur = self.conn.executemany("INSERT OR IGNORE INTO forecasts VALUES (?,?,?,?,?,?,?,?,?,?)",
                                        [(bid, f.utility.value, f.year, f.month, f.predicted, f.lo, f.hi, f.created, f.model, f.digest)
                                         for f in forecasts])
        return cur.rowcount

    def load_forecasts(self, bid: int):
        from .engine.forecast_track import Forecast
        return [Forecast(UtilityType(u), y, m, p, lo, hi, c, mo, d) for u, y, m, p, lo, hi, c, mo, d in self.conn.execute(
            "SELECT utility, year, month, predicted, lo, hi, created, model, digest FROM forecasts WHERE building_id=? "
            "ORDER BY year, month, utility", (bid,))]

    # ---- sayaç/seri adı -> bina eşleştirmeleri (kurum tablolarında aynı bina farklı adlarla geçer)
    def load_aliases(self) -> dict[str, int]:
        return {a: b for a, b in self.conn.execute("SELECT alias, building_id FROM name_aliases")}

    def list_aliases(self) -> list[tuple[str, str, str]]:
        """[(dosyadaki ad, bina adı, anahtar)]"""
        return [(lbl or a, n, a) for a, lbl, n in self.conn.execute(
            "SELECT a.alias, a.label, b.name FROM name_aliases a JOIN buildings b ON b.id = a.building_id ORDER BY b.name, a.label")]

    def save_aliases(self, pairs: list[tuple[str, str, int]]):
        """pairs: [(anahtar, dosyadaki ad, building_id)]"""
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO name_aliases VALUES (?,?,?)", [(k, bid, lbl) for k, lbl, bid in pairs])

    def delete_alias(self, alias: str | None = None):
        with self.conn:
            if alias is None:
                self.conn.execute("DELETE FROM name_aliases")
            else:
                self.conn.execute("DELETE FROM name_aliases WHERE alias=?", (alias,))

    def delete_building(self, bid: int):
        with self.conn:
            self.conn.execute("DELETE FROM buildings WHERE id = ?", (bid,))

    def load_project(self, bid: int) -> Project:
        row = self.conn.execute(
            "SELECT name,address,use_type,floor_area_m2,year_built,floors,occupants,lat,lon FROM buildings WHERE id=?",
            (bid,)).fetchone()
        if row is None:
            raise KeyError(bid)
        building = Building(*row)
        readings = [UtilityReading(UtilityType(u), y, m, c, k) for u, y, m, c, k in self.conn.execute(
            "SELECT utility,year,month,consumption,cost FROM readings WHERE building_id=? ORDER BY year,month", (bid,))]
        equipment = [Equipment(*r) for r in self.conn.execute(
            "SELECT category,name,year_installed,condition,notes FROM equipment WHERE building_id=?", (bid,))]
        return Project(building, readings, equipment, self._opportunities_for(bid), self.load_assumptions(), building_id=bid)

    def _opportunities_for(self, bid: int) -> list[Opportunity]:
        """Katalog + binaya özgü ölçüme dayalı düzeltmeler (şimdilik: ölçülen kazan verimi -> kazan değişimi tasarrufu)."""
        from dataclasses import replace
        opps = self.load_opportunities()
        em = self.load_envelope(bid).get("eta_measured")
        try:
            em = float(em) if em else None
        except (TypeError, ValueError):
            em = None
        if em and 0.3 < em < 1.2:
            from .engine.envelope import BOILER_ETA_NEW, boiler_saving_measured
            lo, typ, hi = boiler_saving_measured(em)
            opps = [replace(o, saving_pct=typ, saving_low=lo, saving_high=hi, evidence=tuple(o.evidence) + ("MNCEE_BOILER",),
                            evidence_level="ikincil",
                            basis=(f"Bu binada ölçülen kazan yanma verimi %{em * 100:.1f}. Mevsimsel verim yanma veriminden 0-10 puan düşük "
                                   f"varsayıldı; yeni yoğuşmalı kazan %{BOILER_ETA_NEW * 100:.1f} (MnCEE saha ölçümü) → tasarruf "
                                   f"%{lo * 100:.0f}-{hi * 100:.0f} (tipik %{typ * 100:.0f}). Katalog aralığı eski kazanlar (%70-82) içindir."))
                    if o.code == "BOILER" else o for o in opps]
        return opps

    def seed_demo(self) -> int:
        p = Project.mock()
        p.building.name = "Demo Ofis Binası"
        p.building.lat, p.building.lon = 41.0082, 28.9784
        return self.save_building(p.building, p.readings, p.equipment)
