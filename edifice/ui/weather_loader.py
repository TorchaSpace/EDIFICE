from __future__ import annotations

import os
import tempfile
import time

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

from .. import noaa, weather

UA = b"EDIFICE-desktop/1.0 (building dashboard)"
SOURCES = {"auto": "Otomatik (Open-Meteo, erişilemezse NOAA)", "noaa": "Yalnız NOAA istasyon ölçümleri"}


def source_key(store, lat: float, lon: float) -> str:
    k = store.weather_key(lat, lon)
    return f"weather_src:{k[0]:.1f},{k[1]:.1f}"


def source_of(store, lat, lon) -> str:
    """Bu konumun önbellekteki hava verisinin kaynağı (eski kayıtlar Open-Meteo'dur)."""
    if lat is None or lon is None:
        return ""
    return store.get_setting(source_key(store, lat, lon), "") or "Open-Meteo (yeniden analiz)"


def _cache_dir(store) -> str:
    p = getattr(store, "path", None)
    return os.path.dirname(os.path.abspath(p)) if p and p != ":memory:" else tempfile.gettempdir()


class WeatherLoader(QObject):
    """Bina konumunun aylık derece-gününü önbellekten verir; eksikse indirip önbelleğe yazar.
    Sıra: tercih "auto" ise Open-Meteo, o başarısızsa NOAA GHCN-D; "noaa" ise yalnız NOAA. Ağ hatasında eldekini döndürür."""
    done = Signal(object, object, str)      # building_id, derece-gün sözlüğü (ya da None), durum: ok | konum | ağ

    def __init__(self, parent=None):
        super().__init__(parent)
        self._net = QNetworkAccessManager(self)

    def _get(self, url: str, cb):
        req = QNetworkRequest(QUrl(url))
        req.setRawHeader(b"User-Agent", UA)
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        reply = self._net.get(req)

        def finished():
            ok = reply.error() == reply.NetworkError.NoError
            data = bytes(reply.readAll()) if ok else b""
            reply.deleteLater()
            cb(data)
        reply.finished.connect(finished)

    def load(self, store, project):
        b, bid = project.building, project.building_id
        if b.lat is None or b.lon is None:
            self.done.emit(bid, None, "konum")
            return
        pref = store.get_setting("weather_source", "auto")
        have = store.load_weather(b.lat, b.lon)
        if pref == "noaa" and not source_of(store, b.lat, b.lon).startswith("NOAA"):
            have = {}                                   # kaynak değişti: önbellekteki Open-Meteo verisi kullanılmaz
        years = sorted({r.year for r in project.readings})
        if not weather.missing_for(have, years):
            self.done.emit(bid, have, "ok")
            return
        start, end = weather.needed_range(min(years), max(years))
        ctx = (store, b.lat, b.lon, bid, have, start, end)
        if pref == "noaa":
            self._noaa(ctx)
        else:
            self._open_meteo(ctx)

    def _open_meteo(self, ctx):
        store, lat, lon, bid, have, start, end = ctx

        def got(data):
            daily = weather.parse_daily(data) if data else []
            if not daily:
                self._noaa(ctx)                         # yedek kaynak
                return
            fresh = weather.monthly_degree_days(daily)
            if source_of(store, lat, lon).startswith("NOAA"):
                store.clear_weather(lat, lon)
                have.clear()
            store.save_weather(lat, lon, fresh)
            store.set_setting(source_key(store, lat, lon), "Open-Meteo (yeniden analiz)")
            self.done.emit(bid, {**have, **fresh}, "ok")
        self._get(weather.request_url(lat, lon, start, end), got)

    def _noaa(self, ctx):
        store, lat, lon, bid, have, start, end = ctx
        path = os.path.join(_cache_dir(store), "noaa-stations.txt")

        def with_stations(text: str):
            cands = noaa.nearest(noaa.parse_stations(text), lat, lon)
            if not cands:
                self.done.emit(bid, have or None, "ağ")
                return
            self._try_station(ctx, cands, None)

        fresh_enough = os.path.exists(path) and time.time() - os.path.getmtime(path) < noaa.STATIONS_MAX_AGE_DAYS * 86400
        if fresh_enough:
            with open(path, encoding="utf-8", errors="replace") as f:
                with_stations(f.read())
            return

        def got(data):
            if data:
                try:
                    with open(path, "wb") as f:
                        f.write(data)
                except OSError:
                    pass
                with_stations(data.decode("utf-8", "replace"))
            elif os.path.exists(path):
                with open(path, encoding="utf-8", errors="replace") as f:
                    with_stations(f.read())
            else:
                self.done.emit(bid, have or None, "ağ")
        self._get(noaa.STATIONS_URL, got)

    def _try_station(self, ctx, cands, best):
        store, lat, lon, bid, have, start, end = ctx
        if not cands:
            if best is None:
                self.done.emit(bid, have or None, "ağ")
                return
            dd, desc = best[1], best[2]
            store.clear_weather(lat, lon)
            store.save_weather(lat, lon, dd)
            store.set_setting(source_key(store, lat, lon), desc)
            self.done.emit(bid, dd, "ok")
            return
        km, sid, name = cands[0]

        def got(data):
            daily = [(d, t) for d, t in noaa.parse_station_csv(data) if start <= d <= end] if data else []
            nb = best
            if daily:
                dd = noaa.monthly_degree_days(daily)
                cov = noaa.coverage(dd, start, end)
                if nb is None or cov > nb[0]:
                    nb = (cov, dd, noaa.describe(sid, name, km))
            if nb is not None and nb[0] >= 0.9:
                self._try_station(ctx, [], nb)          # yeterince dolu: daha uzaktakilere bakma
            else:
                self._try_station(ctx, cands[1:], nb)
        self._get(noaa.csv_url(sid), got)
