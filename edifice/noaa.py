"""İkinci hava kaynağı: NOAA GHCN-Daily istasyon ölçümleri (AWS açık veri, noaa-ghcn-pds).

Open-Meteo (yeniden analiz, ücretsiz planı ticari olmayan kullanım için) yerine ya da o erişilemezse kullanılır.
GHCN-D, ABD NOAA/NCEI'nin yayımladığı kamuya açık istasyon verisidir; atıf: Menne vd. (2012), GHCN-Daily.
Yalnız geçmiş gözlem vardır (tahmin yoktur), istasyon binadan uzakta olabilir, bazı günler eksik olabilir.
Eksik günlü aylar, ayın en az MIN_COVERAGE kadarı ölçülmüşse ölçülen günlerin ortalamasıyla ay uzunluğuna ölçeklenir (TAHMİN)."""
from __future__ import annotations

import csv
import gzip
import io
import math
from calendar import monthrange
from datetime import date

from . import weather

BUCKET = "https://noaa-ghcn-pds.s3.amazonaws.com"
STATIONS_URL = f"{BUCKET}/ghcnd-stations.txt"
MAX_KM = 150.0         # bundan uzak istasyon kullanılmaz (varsayım)
CANDIDATES = 3         # en yakın kaç istasyon denenir
MIN_COVERAGE = 0.8     # bir ayın en az bu kadarı ölçülmüş olmalı (varsayım)
STATIONS_MAX_AGE_DAYS = 180


def csv_url(station_id: str) -> str:
    return f"{BUCKET}/csv.gz/by_station/{station_id}.csv.gz"


def parse_stations(text: str) -> list[tuple[str, float, float, str]]:
    """ghcnd-stations.txt sabit genişlikli satırları -> (kimlik, enlem, boylam, ad)."""
    out = []
    for line in text.splitlines():
        try:
            out.append((line[0:11].strip(), float(line[12:20]), float(line[21:30]), line[41:71].strip()))
        except (ValueError, IndexError):
            continue
    return out


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(min(1.0, a)))


def nearest(stations, lat: float, lon: float, k: int = CANDIDATES, max_km: float = MAX_KM) -> list[tuple[float, str, str]]:
    """En yakın k istasyon: [(km, kimlik, ad)]."""
    d = sorted((distance_km(lat, lon, s[1], s[2]), s[0], s[3]) for s in stations)
    return [x for x in d if x[0] <= max_km][:k]


def parse_station_csv(data: bytes) -> list[tuple[date, float]]:
    """Günlük ortalama sıcaklık (°C): TAVG, yoksa (TMAX+TMIN)/2. Kalite bayraklı değerler atlanır. gzip ya da düz CSV."""
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError):
            return []
    vals: dict[date, dict[str, float]] = {}
    for r in csv.reader(io.StringIO(data.decode("utf-8", "replace"))):
        if len(r) < 6 or r[2] not in ("TAVG", "TMAX", "TMIN") or r[5].strip():
            continue
        try:
            d = date(int(r[1][:4]), int(r[1][4:6]), int(r[1][6:8]))
            vals.setdefault(d, {})[r[2]] = int(r[3]) / 10.0
        except ValueError:
            continue
    out = []
    for d in sorted(vals):
        v = vals[d]
        if "TAVG" in v:
            out.append((d, v["TAVG"]))
        elif "TMAX" in v and "TMIN" in v:
            out.append((d, (v["TMAX"] + v["TMIN"]) / 2))
    return out


def monthly_degree_days(daily: list[tuple[date, float]]) -> dict[tuple[int, int], tuple[float, float, int]]:
    """weather.monthly_degree_days gibi; yeterince ölçülmüş aylar ay uzunluğuna ölçeklenir ve tam sayılır."""
    raw = weather.monthly_degree_days(daily)
    out = {}
    for (y, m), (h, c, n) in raw.items():
        full = monthrange(y, m)[1]
        if n < full and n >= MIN_COVERAGE * full:
            out[(y, m)] = (h * full / n, c * full / n, full)
        else:
            out[(y, m)] = (h, c, n)
    return out


def coverage(dd: dict, start: date, end: date) -> float:
    """İstenen aralıktaki tam ayların ne kadarı tamam (0-1)."""
    y, m, tot, ok = start.year, start.month, 0, 0
    while (y, m) <= (end.year, end.month):
        if date(y, m, monthrange(y, m)[1]) <= end:
            tot += 1
            ok += weather.complete(dd, y, m)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return ok / tot if tot else 0.0


def describe(station_id: str, name: str, km: float) -> str:
    return f"NOAA GHCN-D istasyonu {name.title()} ({station_id}, {km:.0f} km)"
