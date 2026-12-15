"""NOAA GHCN-D yedek hava kaynağı: ayrıştırma, istasyon seçimi, eksik gün ölçekleme ve yükleyicinin kaynak sırası.
Tüm veriler yapaydır (istasyon kimlikleri ve adları uydurmadır)."""
import gzip
from datetime import date, timedelta

import pytest

from edifice import noaa, weather
from edifice.db import Store


def _station_line(sid, lat, lon, name):
    return f"{sid:<11} {lat:8.4f} {lon:9.4f} {100.0:6.1f}    {name:<30}"


STATIONS = "\n".join([_station_line("XX000000001", 41.05, 29.02, "ORNEK MERKEZ"),
                      _station_line("XX000000002", 41.60, 29.50, "ORNEK KUZEY"),
                      _station_line("XX000000003", 45.00, 35.00, "COK UZAK"),
                      "bozuk satır"])


def _csv(days, tavg=True, flag_day=None):
    rows = ["ID,DATE,ELEMENT,DATA_VALUE,M_FLAG,Q_FLAG,S_FLAG,OBS_TIME"]
    for d, t in days:
        ds = d.strftime("%Y%m%d")
        q = "X" if d == flag_day else ""
        if tavg:
            rows.append(f"XX000000001,{ds},TAVG,{int(round(t * 10))},,{q},S,")
        else:
            rows.append(f"XX000000001,{ds},TMAX,{int(round((t + 5) * 10))},,{q},S,")
            rows.append(f"XX000000001,{ds},TMIN,{int(round((t - 5) * 10))},,{q},S,")
        rows.append(f"XX000000001,{ds},PRCP,12,,,S,")
    return "\n".join(rows).encode()


def _days(y0, y1, temp=lambda d: 5.0, skip=lambda d: False):
    d, out = date(y0, 1, 1), []
    while d <= date(y1, 12, 31):
        if not skip(d):
            out.append((d, temp(d)))
        d += timedelta(1)
    return out


def test_parse_stations_and_nearest():
    st = noaa.parse_stations(STATIONS)
    assert len(st) == 3 and st[0] == ("XX000000001", 41.05, 29.02, "ORNEK MERKEZ")
    near = noaa.nearest(st, 41.0, 29.0)
    assert [x[1] for x in near] == ["XX000000001", "XX000000002"]           # 150 km dışındaki elenir
    assert near[0][0] == pytest.approx(5.8, abs=0.5)


def test_parse_csv_gzip_fallback_and_quality_flag():
    days = _days(2024, 2024)
    data = gzip.compress(_csv(days, flag_day=date(2024, 1, 10)))
    out = dict(noaa.parse_station_csv(data))
    assert len(out) == 365 and date(2024, 1, 10) not in out and out[date(2024, 1, 1)] == 5.0
    out2 = dict(noaa.parse_station_csv(_csv(days, tavg=False)))
    assert out2[date(2024, 6, 1)] == pytest.approx(5.0)                       # (TMAX+TMIN)/2
    assert noaa.parse_station_csv(b"\x1f\x8bbozuk") == [] and noaa.parse_station_csv(b"") == []


def test_missing_days_scaled_only_when_month_mostly_measured():
    skip = lambda d: (d.month == 1 and d.day <= 3) or (d.month == 2 and d.day <= 20)
    dd = noaa.monthly_degree_days(_days(2024, 2024, skip=skip))
    h, _, n = dd[(2024, 1)]
    assert n == 31 and h == pytest.approx(31 * (weather.HDD_BASE_C - 5.0))     # 28/31 gün: ölçeklendi, tam sayılır
    assert weather.complete(dd, 2024, 1) and not weather.complete(dd, 2024, 2)  # 9/29 gün: ölçeklenmez
    assert noaa.coverage(dd, date(2024, 1, 1), date(2024, 12, 31)) == pytest.approx(11 / 12)


class _FakeLoader:
    """WeatherLoader._get'i URL'e göre sahte cevapla eşzamanlı çağırır."""
    def __init__(self, loader, answers):
        self.urls = []
        def fake_get(url, cb):
            self.urls.append(url)
            cb(next((v for k, v in answers.items() if k in url), b""))
        loader._get = fake_get


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _project(st):
    bid = st.seed_demo()
    return st.load_project(bid)


def test_loader_falls_back_to_noaa_and_respects_preference(tmp_path, monkeypatch):
    _app()
    from edifice.ui.weather_loader import WeatherLoader, source_of
    st = Store(str(tmp_path / "t.db"))
    proj = _project(st)
    st.conn.execute("UPDATE buildings SET lat=41.0, lon=29.0 WHERE id=?", (proj.building_id,))
    st.conn.commit()
    proj = st.load_project(proj.building_id)
    years = sorted({r.year for r in proj.readings})
    start, end = weather.needed_range(min(years), max(years))
    csv = gzip.compress(_csv(_days(start.year, end.year)))
    got = []
    ld = WeatherLoader()
    ld.done.connect(lambda *a: got.append(a))
    fk = _FakeLoader(ld, {"open-meteo": b"", "ghcnd-stations": STATIONS.encode(), "XX000000001": csv})
    ld.load(st, proj)
    assert got and got[-1][2] == "ok" and got[-1][1]
    assert any("open-meteo" in u for u in fk.urls) and any("XX000000001" in u for u in fk.urls)
    assert source_of(st, 41.0, 29.0).startswith("NOAA") and "Ornek Merkez" in source_of(st, 41.0, 29.0)
    assert (tmp_path / "noaa-stations.txt").exists()                         # istasyon listesi önbelleğe alındı
    assert not weather.missing_for(st.load_weather(41.0, 29.0), years)

    # Open-Meteo verisi önbellekteyken "Yalnız NOAA" seçilirse yeniden NOAA'dan indirilir
    st.set_setting("weather_source", "auto")
    from edifice.ui.weather_loader import source_key
    st.set_setting(source_key(st, 41.0, 29.0), "Open-Meteo (yeniden analiz)")
    st.set_setting("weather_source", "noaa")
    fk2 = _FakeLoader(ld, {"XX000000001": csv})
    ld.load(st, proj)
    assert not any("open-meteo" in u for u in fk2.urls) and any("XX000000001" in u for u in fk2.urls)
    assert source_of(st, 41.0, 29.0).startswith("NOAA")


def test_loader_reports_network_when_both_sources_fail(tmp_path, monkeypatch):
    _app()
    from edifice.ui.weather_loader import WeatherLoader
    monkeypatch.setattr(noaa, "STATIONS_MAX_AGE_DAYS", -1)
    st = Store(str(tmp_path / "t.db"))
    proj = _project(st)
    got = []
    ld = WeatherLoader()
    ld.done.connect(lambda *a: got.append(a))
    _FakeLoader(ld, {})
    ld.load(st, proj)
    assert got and got[-1][2] == "ağ"
