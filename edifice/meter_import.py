"""Kurum/kampüs sayaç tablolarından toplu içe aktarma (UI'dan bağımsız).

Tek binanın fatura dökümü için `bulk_import` kullanılır. Bu modül, enerji birimlerinin tuttuğu ÇOK SAYAÇLI tabloları okur
ve her sayacı ayrı bir seri olarak döndürür; arayüz bunları yeni ya da mevcut binalara bağlar.

Tanınan biçimler (sayfa sayfa otomatik anlaşılır):
  sayaç × ay   : bir başlık satırında 12 ay adı; altında her sayaç bir satır. Aynı sayacın ikinci satırı (adı boş) tutar
                 ya da miktar olabilir: satırdaki etiket ("Ödenen fiyat", "Tüketilen m³", "kWh") hangisi olduğunu söyler.
  gün × ay     : başlıkta ay adları, ilk sütunda gün numaraları (1-31): günlük endeks/okuma sayfası. Aylık toplam,
                 okunan gün sayısı ve "Bakım" gibi metinli günler ayrıca raporlanır. Aynı başlık satırında birden fazla
                 ay bloğu varsa (ör. doğalgaz ve fuel oil yan yana) her blok ayrı seri olur.
  dönem satırı : Yıl ve Ay sütunlu satırlar; satır içinde "Elektrik | 123", "Doğalgaz | 456" gibi tür etiketi + miktar
                 çiftleri (enerji izleme formları). Varsa "Lokasyon" sütunu seri adını verir.

Doğalgaz m³ verilmişse 10,64 kWh/Sm³ (EPDK referans üst ısıl değeri) ile kWh'ye çevrilir ve uyarı yazılır.
Uygulamada karşılığı olmayan yakıtlar (fuel oil, motorin, benzin) okunmaz; toplamları uyarı olarak söylenir."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from statistics import median

from .bulk_import import MONTHS, norm, parse_number
from .invoice import GAS_KWH_PER_SM3
from .models import UtilityReading, UtilityType

UNIT_LABEL = {UtilityType.ELECTRICITY: "kWh", UtilityType.GAS: "kWh", UtilityType.WATER: "m³"}
COST_LABELS = ("fiyat", "tutar", "bedel", "odenen", "borc", " tl", "₺", "ucret")
AMOUNT_LABELS = ("m3", "m³", "m132", "kwh", "tuketilen", "alinan", "tuketim", "miktar", "endeks")
OTHER_FUELS = ("fuel", "motorin", "benzin", "mazot", "komur", "lpg")
TOTAL_WORDS = ("toplam", "genel top", "total")
DAILY_MIN_DAYS = 25           # bir ayın "tam" sayılması için okunan gün (altı uyarı), varsayım
DAILY_OUTLIER_MAD = 8.0       # günlük değer medyandan bu kadar MAD (×1,4826) uzaksa aykırı, sağduyu eşiği


@dataclass
class MeterSeries:
    name: str
    utility: UtilityType
    source: str                                    # dosya / sayfa
    kind: str                                      # "sayaç × ay" | "gün × ay" | "dönem satırı"
    consumption: dict = field(default_factory=dict)   # (yıl, ay) -> uygulama birimi (kWh ya da m³)
    cost: dict = field(default_factory=dict)          # (yıl, ay) -> ₺ (yalnız dosyada varsa)
    days: dict = field(default_factory=dict)          # gün × ay: (yıl, ay) -> (okunan gün, bakım günü)
    native_unit: str = ""
    warnings: list[str] = field(default_factory=list)
    periods: list = field(default_factory=list)       # okuma dönemi: (başlangıç, bitiş, ilk okuma, son okuma)

    @property
    def key(self) -> str:
        return norm(self.name)

    @property
    def total(self) -> float:
        return sum(self.consumption.values())

    @property
    def period(self):
        ks = sorted(self.consumption)
        return (ks[0], ks[-1]) if ks else None

    def readings(self, tariffs: dict | None = None) -> tuple[list[UtilityReading], int]:
        """-> (kayıtlar, tutarı tarifeden tahmin edilen kayıt sayısı). Dosyada açıkça 0 yazan ay 0 kaydıyla gelir (yazın kapalı
        gaz gibi); boş hücre hiç gelmez. Veri kalitesi 0'lı ayları yine "boş ay" olarak gösterir."""
        out, est = [], 0
        rate = (tariffs or {}).get(self.utility, 0.0)
        for (y, m), v in sorted(self.consumption.items()):
            if v <= 0:
                out.append(UtilityReading(self.utility, y, m, 0.0, 0.0))
                continue
            c = self.cost.get((y, m))
            if c is None or c <= 0:
                c = v * rate
                est += 1
            out.append(UtilityReading(self.utility, y, m, float(v), float(c)))
        return out, est


@dataclass
class MeterImport:
    series: list[MeterSeries] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sheets_read: int = 0


# ---------------------------------------------------------------- yardımcılar

def _month_of(cell) -> int | None:
    if cell is None or isinstance(cell, (int, float)):
        return None
    s = norm(cell).replace(".", " ").strip()
    if not s or len(s) > 12:
        return None
    w = s.split()[0]
    for name, mm in MONTHS.items():
        if len(name) > 3 and (w == name or (len(w) >= 3 and name.startswith(w))):
            return mm
    return None


def _utility_in(text: str) -> UtilityType | None:
    n = norm(text)
    if re.search(r"(?<![a-z])(dogalgaz|dogal gaz|gaz|gas)(?![a-z])", n):
        return UtilityType.GAS
    if re.search(r"(?<![a-z])(elektrik|electric)", n):
        return UtilityType.ELECTRICITY
    if re.search(r"(?<![a-z])(su|water)(?![a-z])", n):
        return UtilityType.WATER
    return None


def _other_fuel(text: str) -> bool:
    """Yalnız kısa etiket hücreleri ("Fuel Oil", "Motorin"); içinde rakam olan birleşik anahtarlar sayılmaz."""
    n = norm(text)
    return len(n) <= 25 and not re.search(r"\d", n) and any(w in n for w in OTHER_FUELS)


def clean_name(text: str) -> str:
    """Seri adından yıl ve "yılı/tüketimi" gibi dolgu sözcükleri atar: farklı yılların sayfaları aynı seride birleşsin."""
    t = re.sub(r"(?<!\d)(20\d\d|19\d\d)(?!\d)", " ", str(text or ""))
    t = re.sub(r"(?i)\b(yılı|yili|yıl|tüketimi|tuketimi|tüketim)\b", " ", t)
    t = re.sub(r"\(\s*", "(", re.sub(r"\s*\)", ")", t))
    return re.sub(r"\s+", " ", t).strip(" -–:")


def _years_in(text: str) -> list[int]:
    return [int(y) for y in re.findall(r"(?<!\d)(20\d\d|19\d\d)(?!\d)", str(text or ""))]


def _label_role(text) -> str | None:
    n = " " + norm(text) + " "
    if any(w in n for w in COST_LABELS):
        return "cost"
    if any(w in n for w in AMOUNT_LABELS):
        return "amount"
    return None


def _unit_in(text) -> str:
    n = norm(text)
    if "kwh" in n:
        return "kWh"
    if any(w in n for w in ("m3", "m³", "m132")):
        return "m³"
    return ""


def _to_app_unit(util: UtilityType, unit: str, value: float) -> float:
    return value * GAS_KWH_PER_SM3 if util == UtilityType.GAS and unit == "m³" else value


def _month_runs(row) -> list[dict]:
    """Başlık satırındaki ardışık ay blokları: [{col_by_month, start, end}]"""
    runs, cur = [], {}
    last = None
    for j, c in enumerate(row):
        m = _month_of(c)
        if m is not None and (not cur or (m not in cur and last is not None and j - last <= 2)):
            cur[m] = j
            last = j
        elif m is not None:
            if len(cur) >= 6:
                runs.append(cur)
            cur, last = {m: j}, j
    if len(cur) >= 6:
        runs.append(cur)
    return [{"cols": r, "start": min(r.values()), "end": max(r.values())} for r in runs]


# ---------------------------------------------------------------- sayfa ayrıştırıcıları

def _is_day_col(rows, hdr: int, col: int) -> bool:
    days = []
    for r in rows[hdr + 1: hdr + 40]:
        v = r[col] if col < len(r) else None
        if isinstance(v, (int, float)) and float(v).is_integer() and 1 <= v <= 31:
            days.append(int(v))
        elif days:
            break
    return len(days) >= 20 and days[:3] == [1, 2, 3]


def _context(rows, hdr: int, start: int, end: int, sheet: str, fname: str) -> tuple[str, list[int]]:
    """Blok başlığı: başlık satırının üstündeki, bloğa yakın sütunlardaki metin + sayfa adı."""
    texts = []
    for r in rows[max(0, hdr - 3): hdr]:
        for j, c in enumerate(r):
            if isinstance(c, str) and c.strip() and start - 14 <= j <= end:
                texts.append(c.strip())
    title = " ".join(texts)
    return title, _years_in(title)


def _parse_daily(rows, hdr, run, sheet, fname, src) -> MeterSeries | None:
    title, years = _context(rows, hdr, run["start"], run["end"], sheet, fname)
    hdr_years = [y for c in rows[hdr][max(0, run["start"] - 3): run["start"]] for y in _years_in(c)]
    util = _utility_in(title) or _utility_in(sheet)
    if title and any(w in norm(title) for w in OTHER_FUELS) and util is None:
        tot = sum(v for r in rows[hdr + 1: hdr + 33] for j in run["cols"].values() if j < len(r)
                  for v in [r[j]] if isinstance(v, (int, float)))
        return MeterSeries(title or sheet, UtilityType.GAS, src, "atlandı", warnings=[
            f"{src}: «{title}» uygulamada karşılığı olmayan bir yakıt; okunmadı (blok toplamı {tot:,.0f}).".replace(",", ".")])
    if util is None:
        return None
    year = (years or _years_in(sheet) or _years_in(fname) or hdr_years or [None])[0]
    s = MeterSeries(clean_name(title) or sheet, util, src, "gün × ay")
    if year is None:
        s.warnings.append(f"{src}: yıl bulunamadı; seri atlandı.")
        return s
    if hdr_years and hdr_years[0] != year:
        s.warnings.append(f"{src}: başlıkta {year} yazıyor ama ay satırında {hdr_years[0]} var; {year} kullanıldı.")
    unit = _unit_in(title) or _unit_in(" ".join(str(r[run['start'] - 1]) for r in rows[hdr + 1: hdr + 3]
                                                if run["start"] >= 1 and len(r) >= run["start"])) or \
        ("m³" if util in (UtilityType.GAS, UtilityType.WATER) else "kWh")
    s.native_unit = unit
    day_col = next((j for j in range(0, run["start"]) if _is_day_col(rows, hdr, j)), None)
    allv = []
    for m, j in run["cols"].items():
        vals, maint = [], 0
        for r in rows[hdr + 1: hdr + 40]:
            d = r[day_col] if day_col is not None and day_col < len(r) else None
            if not (isinstance(d, (int, float)) and 1 <= d <= 31):
                continue
            v = r[j] if j < len(r) else None
            if isinstance(v, (int, float)):
                vals.append((int(d), float(v)))
            elif isinstance(v, str) and "bak" in norm(v):
                maint += 1
        if not vals and not maint:
            continue                              # hiç okunmamış ay (yılın henüz gelmemiş ayları): kayıt yok, 0 değil
        s.days[(year, m)] = (len(vals), maint)
        s.consumption[(year, m)] = _to_app_unit(util, unit, sum(v for _, v in vals))
        allv += [(m, d, v) for d, v in vals]
        if 0 < len(vals) < DAILY_MIN_DAYS and not maint:
            s.warnings.append(f"{s.name} {m}/{year}: yalnız {len(vals)} gün okunmuş; ay toplamı eksik olabilir.")
        if maint:
            s.warnings.append(f"{s.name} {m}/{year}: {maint} gün «bakım» işaretli.")
    pos = [v for _, _, v in allv if v > 0]
    if len(pos) >= 30:
        med = median(pos)
        mad = median(abs(v - med) for v in pos) * 1.4826 or 0.1 * med   # sabit seride MAD 0: %10 bant
        for m, d, v in allv:
            if mad > 0 and abs(v - med) > DAILY_OUTLIER_MAD * mad:
                s.warnings.append(f"{s.name} {d:02d}.{m:02d}.{year}: günlük {v:,.0f} {unit} (medyan {med:,.0f}); olası okuma/yazım hatası.".replace(",", "."))
    if unit == "m³" and util == UtilityType.GAS:
        s.warnings.append(f"{s.name}: m³ değerleri {GAS_KWH_PER_SM3} kWh/Sm³ ile kWh'ye çevrildi (EPDK referansı).")
    return s


def _parse_matrix(rows, hdr, run, sheet, fname, src, util_hint) -> list[MeterSeries]:
    title, years = _context(rows, hdr, run["start"], run["end"], sheet, fname)
    year = (years or _years_in(sheet) or _years_in(fname) or [None])[0]
    util_all = _utility_in(title) or _utility_in(sheet) or _utility_in(fname) or util_hint
    out: list[MeterSeries] = []
    cur: MeterSeries | None = None
    first_month_col = run["start"]
    for i, r in enumerate(rows[hdr + 1:], start=hdr + 2):
        cells = [(j, c) for j, c in enumerate(r[:first_month_col]) if isinstance(c, str) and c.strip()]
        name_cells = [c for _, c in cells if _label_role(c) is None]
        label = next((c for _, c in reversed(cells) if _label_role(c)), "")
        vals = {m: parse_number(r[j]) if j < len(r) else None for m, j in run["cols"].items()}
        has_num = any(v is not None for v in vals.values())
        name = name_cells[0].strip() if name_cells else ""
        if name and any(w in norm(name) for w in TOTAL_WORDS):
            cur = None
            continue
        if name:
            util = _utility_in(name) if _utility_in(name) in (UtilityType.ELECTRICITY,) else util_all
            if util is None:
                if has_num:
                    cur = None
                continue
            cur = MeterSeries(name, util, src, "sayaç × ay")
            cur.native_unit = ""
            out.append(cur)
        if cur is None or not has_num:
            continue
        role = _label_role(label) or ("amount" if not cur.consumption else "cost")
        if role == "amount":
            unit = _unit_in(label) or _unit_in(title) or ("m³" if cur.utility in (UtilityType.GAS, UtilityType.WATER) else "kWh")
            cur.native_unit = unit
            for m, v in vals.items():
                if v is not None and year:
                    if v < 0:
                        cur.warnings.append(f"{cur.name} {m}/{year}: negatif değer atlandı (satır {i}).")
                        continue
                    cur.consumption[(year, m)] = _to_app_unit(cur.utility, unit, v)
        else:
            for m, v in vals.items():
                if v is not None and v > 0 and year:
                    cur.cost[(year, m)] = v
    for s in out:
        if year is None:
            s.warnings.append(f"{src}: yıl bulunamadı (başlıkta, sayfa adında ya da dosya adında 2024 gibi bir yıl olmalı).")
            s.consumption.clear()
            continue
        if s.native_unit == "m³" and s.utility == UtilityType.GAS:
            s.warnings.append(f"{s.name}: m³ değerleri {GAS_KWH_PER_SM3} kWh/Sm³ ile kWh'ye çevrildi.")
        _check_unit_price(s)
    return [s for s in out if s.consumption or s.warnings]


def _check_unit_price(s: MeterSeries):
    """Tutar varsa her ayın birim fiyatını serinin medyanıyla kıyaslar: miktar ya da tutar yanlış yazılmış ayları bulur."""
    pairs = [(k, s.cost[k] / s.consumption[k]) for k in s.consumption if s.consumption[k] > 0 and s.cost.get(k)]
    if len(pairs) < 4:
        if s.consumption and not s.cost:
            s.warnings.append(f"{s.name}: dosyada tutar yok; maliyet varsayılan tarifeden tahmin edilecek.")
        return
    med = median(p for _, p in pairs)
    for (y, m), p in pairs:
        if p > 3 * med or p < med / 3:
            exp = s.cost[(y, m)] / med
            s.warnings.append(f"{s.name} {m}/{y}: birim fiyat ayın medyanının {p / med:.1f} katı; miktar ya da tutar hatalı olabilir "
                              f"(tutara göre beklenen ≈ {exp:,.0f} {UNIT_LABEL[s.utility]}).".replace(",", "."))


def _parse_period_rows(rows, sheet, src) -> list[MeterSeries]:
    hdr = None
    for i, r in enumerate(rows[:15]):
        ns = [norm(c) for c in r]
        if any(n in ("yil", "year") for n in ns) and any(n in ("ay", "month") for n in ns):
            hdr = i
            break
    if hdr is None:
        return []
    H = [norm(c) for c in rows[hdr]]
    yc = H.index("yil") if "yil" in H else H.index("year")
    mc = H.index("ay") if "ay" in H else H.index("month")
    loc = next((j for j, h in enumerate(H) if h in ("lokasyon", "bina", "konum", "location", "tesis") and j < yc + 3), None)
    series: dict[tuple, MeterSeries] = {}
    skipped: dict[str, float] = {}
    for i, r in enumerate(rows[hdr + 1:], start=hdr + 2):
        y = parse_number(r[yc]) if yc < len(r) else None
        m = _month_of(r[mc]) if mc < len(r) else None
        if m is None and mc < len(r) and isinstance(r[mc], (int, float)) and 1 <= r[mc] <= 12:
            m = int(r[mc])
        if not y or not m:
            continue
        place = str(r[loc]).strip() if loc is not None and loc < len(r) and r[loc] else sheet
        for j, c in enumerate(r[:-1]):
            if not isinstance(c, str) or j in (yc, mc, loc):
                continue
            hnext = norm(rows[hdr][j + 1]) if j + 1 < len(rows[hdr]) else ""
            if not (_unit_in(hnext) or any(w in hnext for w in ("miktar", "tuketim", "deger", "kg", "lt"))):
                continue                     # başlığı miktar olmayan yan tablolar (dönüşüm katsayısı vb.) okunmaz
            v = parse_number(r[j + 1])
            if v is None:
                continue
            if _other_fuel(c):
                skipped[c.strip()] = skipped.get(c.strip(), 0) + v
                continue
            u = _utility_in(c)
            if u is None:
                continue
            unit = _unit_in(rows[hdr][j + 1] if j + 1 < len(rows[hdr]) else "") or ("m³" if u != UtilityType.ELECTRICITY else "kWh")
            s = series.setdefault((place, u), MeterSeries(f"{place}", u, src, "dönem satırı", native_unit=unit))
            if (int(y), m) in s.consumption:
                s.warnings.append(f"{s.name} {m}/{int(y)} {u.value}: satır {i}'de ikinci kez geçiyor; ilk değer kullanıldı.")
                continue
            s.consumption[(int(y), m)] = _to_app_unit(u, unit, v)
    out = list(series.values())
    for s in out:
        s.warnings.append(f"{s.name} ({s.utility.value}): dosyada tutar yok; maliyet varsayılan tarifeden tahmin edilecek.")
        if s.utility == UtilityType.GAS and s.native_unit == "m³":
            s.warnings.append(f"{s.name}: doğalgaz m³ → kWh ({GAS_KWH_PER_SM3} kWh/Sm³).")
    if skipped and out:
        out[0].warnings.append("Uygulamada karşılığı olmayan yakıtlar okunmadı: " +
                               ", ".join(f"{k} (toplam {v:,.0f})".replace(",", ".") for k, v in skipped.items()) + ".")
    return out


def _dates_in(text) -> list:
    from datetime import date
    out = []
    for d, m, y in re.findall(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](20\d\d)", str(text or "")):
        try:
            out.append(date(int(y), int(m), int(d)))
        except ValueError:
            pass
    return out


def _split_by_month(start, end, value: float) -> dict:
    """[başlangıç, bitiş) dönemindeki değeri günlere eşit bölüp aylara dağıtır."""
    from datetime import timedelta
    days = (end - start).days
    if days <= 0:
        return {}
    out, d = {}, start
    while d < end:
        out[(d.year, d.month)] = out.get((d.year, d.month), 0.0) + value / days
        d += timedelta(days=1)
    return out


def _parse_reading_periods(rows, sheet, fname, src) -> list[MeterSeries]:
    """Okuma dönemi biçimi: her satır bir sayaç; "ilk okuma", "son okuma", "tüketim" (ve varsa "borç/tutar") sütunları,
    dönem tarihleri başlıkta ya da dosya adında (01.01.2026-31.03.2026). Tüketim günlere eşit bölünerek aylara dağıtılır."""
    for hdr, r in enumerate(rows[:10]):
        H = [norm(c) for c in r]
        first = next((j for j, h in enumerate(H) if "ilk" in h and ("okuma" in h or "endeks" in h)), None)
        last = next((j for j, h in enumerate(H) if "son" in h and ("okuma" in h or "endeks" in h)), None)
        cons = next((j for j, h in enumerate(H) if "tuketim" in h or "fark" in h), None)
        if first is None or last is None or cons is None:
            continue
        cands = [_dates_in(" ".join(str(c) for c in r if c)), _dates_in(fname), _dates_in(sheet)]
        dates = next((d for d in cands if len(d) >= 2), [])
        if len(dates) < 2:
            return [MeterSeries(sheet, UtilityType.WATER, src, "atlandı",
                                warnings=[f"{src}: okuma dönemi tarihleri bulunamadı (başlıkta ya da dosya adında 01.01.2026-31.03.2026 gibi)."])]
        start, end = dates[0], dates[1]
        cost_j = next((j for j, h in enumerate(H) if j != cons and any(w in h for w in ("borc", "tutar", "bedel"))
                       and "toplam" not in h), None)
        name_j = next((j for j, h in enumerate(H) if any(w in h for w in ("isim", "ad", "sayac", "isletme", "abone", "bina"))
                       and j not in (first, last, cons)), None)
        util = _utility_in(fname) or _utility_in(sheet) or _utility_in(" ".join(H))
        guessed = util is None
        util = util or UtilityType.WATER
        out = []
        for i, row in enumerate(rows[hdr + 1:], start=hdr + 2):
            nm = row[name_j] if name_j is not None and name_j < len(row) else None
            v = parse_number(row[cons]) if cons < len(row) else None
            if not nm or v is None or any(w in norm(nm) for w in TOTAL_WORDS):
                continue
            s = MeterSeries(str(nm).strip(), util, src, "okuma dönemi", native_unit=UNIT_LABEL[util])
            a, b = parse_number(row[first]), parse_number(row[last])
            s.periods.append((start, end, a, b))
            if a is not None and b is not None and abs((b - a) - v) > 0.5:
                s.warnings.append(f"{s.name} {start:%d.%m.%Y}–{end:%d.%m.%Y}: son − ilk okuma ({b - a:,.0f}) tüketimle ({v:,.0f}) tutmuyor.".replace(",", "."))
            if v < 0:
                s.warnings.append(f"{s.name}: negatif tüketim atlandı.")
                continue
            s.consumption = _split_by_month(start, end, v)
            c = parse_number(row[cost_j]) if cost_j is not None and cost_j < len(row) else None
            if c:
                s.cost = _split_by_month(start, end, c)
            if guessed:
                s.warnings.append(f"{s.name}: dosyada tür yazmıyor, su varsayıldı (önizlemede değiştirilebilir).")
            out.append(s)
        return out
    return []


def _chain_check(t: MeterSeries):
    """Ardışık okuma dönemlerinde bir dönemin son okuması sonrakinin ilk okumasına eşit olmalı."""
    ps = sorted(t.periods, key=lambda p: p[0])
    for (s0, e0, a0, b0), (s1, e1, a1, b1) in zip(ps, ps[1:]):
        if e0 == s1 and b0 is not None and a1 is not None and abs(b0 - a1) > 0.5:
            n = lambda v: f"{v:,.0f}".replace(",", ".")
            t.warnings.append(f"{t.name}: {e0:%d.%m.%Y} okuma zinciri kopuk (önceki son okuma {n(b0)}, sonraki ilk okuma {n(a1)}); "
                              "sayaç değişmiş ya da okuma hatalı olabilir.")


# ---------------------------------------------------------------- giriş noktası

def parse_workbook(path: str) -> MeterImport:
    res = MeterImport()
    fname = os.path.basename(path)
    try:
        from openpyxl import load_workbook
        wb = load_workbook(path, data_only=True, read_only=True)
    except Exception as e:
        res.warnings.append(f"{fname}: dosya açılamadı ({e}).")
        return res
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        src = f"{fname} / {ws.title}"
        if not rows:
            res.warnings.append(f"{src}: boş sayfa.")
            continue
        width = max(len(r) for r in rows)
        rows = [r + [None] * (width - len(r)) for r in rows]
        found = False
        for hdr, r in enumerate(rows[:12]):
            runs = _month_runs(r)
            if not runs:
                continue
            for run in runs:
                if any(_is_day_col(rows, hdr, j) for j in range(0, run["start"])):
                    s = _parse_daily(rows, hdr, run, ws.title, fname, src)
                    if s is not None:
                        if s.kind == "atlandı":
                            res.warnings += s.warnings
                        else:
                            res.series.append(s)
                else:
                    res.series += _parse_matrix(rows, hdr, run, ws.title, fname, src, None)
            found = True
            break
        if not found:
            ps = _parse_period_rows(rows, ws.title, src) or _parse_reading_periods(rows, ws.title, fname, src)
            skipped = [p for p in ps if p.kind == "atlandı"]
            for p in skipped:
                res.warnings += p.warnings
            res.series += [p for p in ps if p.kind != "atlandı"]
            found = bool(ps) and not skipped
        if found:
            res.sheets_read += 1
        elif any(c not in (None, "") for r in rows for c in r):
            res.warnings.append(f"{src}: biçim tanınmadı (ay başlıkları ya da Yıl/Ay sütunları yok).")
        else:
            res.warnings.append(f"{src}: boş sayfa.")
    return res


def parse_files(paths: list[str]) -> MeterImport:
    """Birden çok dosya; aynı ad ve türdeki seriler (ör. 2024 ve 2025 dosyalarındaki aynı sayaç) birleştirilir."""
    res = MeterImport()
    by: dict[tuple, MeterSeries] = {}
    by_part: dict = {}
    by_cost: dict = {}
    for p in paths:
        r = parse_workbook(p)
        res.warnings += r.warnings
        res.sheets_read += r.sheets_read
        for s in r.series:
            k = (s.key, s.utility)
            if k in by:
                t = by[k]
                dup = set(t.consumption) & set(s.consumption)
                if dup:
                    t.warnings.append(f"{t.name}: {len(dup)} ay iki dosyada da var; sonraki dosyadaki değer kullanıldı.")
                t.consumption.update(s.consumption)
                t.cost.update(s.cost)
                t.days.update(s.days)
                t.warnings += s.warnings
                t.periods += s.periods
                if s.kind == "okuma dönemi":           # dönem sınırındaki ay iki dosyada da kısmen var: topla
                    for kk in dup:
                        t.consumption[kk] = s.consumption[kk] + by_part[(k, kk)]
                        if kk in s.cost:
                            t.cost[kk] = s.cost[kk] + by_cost.get((k, kk), 0.0)
                    t.warnings = [w for w in t.warnings if "iki dosyada da var" not in w]
                t.source += f"; {s.source}"
            else:
                by[k] = s
            for kk, v in s.consumption.items():
                by_part[(k, kk)] = by[k].consumption[kk]
            for kk, v in s.cost.items():
                by_cost[(k, kk)] = by[k].cost[kk]
    for t in by.values():
        if len(t.periods) > 1:
            _chain_check(t)
    empty = [s for s in by.values() if s.total <= 0]
    if empty:
        res.warnings.append(f"{len(empty)} seride hiç tüketim yok ({', '.join(s.name for s in empty[:4])}"
                            f"{' …' if len(empty) > 4 else ''}); listede gösterilmez.")
    res.series = [s for s in by.values() if s.total > 0]

    return res


# ---------------------------------------------------------------- serileri binalara bağlama (arayüzden bağımsız)

USE_HINTS = (("Konut", ("yurt", "yurd", "lojman", "konut", "ev ")), ("Otel", ("konukevi", "konuk evi", "misafirhane", "otel")),
             ("Hastane", ("hastane", "saglik", "medikal")), ("Ticari / AVM", ("avm", "carsi", "market", "kafeterya", "kantin", "cafe")),
             ("Okul", ("bolum", "fakulte", "muh", "lab", "enstitu", "okul", "derslik", "egitim")),
             ("Ofis", ("ofis", "idari", "rektorluk", "mudurluk", "park", "teknokent")))


def guess_use_type(name: str) -> str:
    n = " " + norm(name) + " "
    return next((u for u, words in USE_HINTS if any(w in n for w in words)), "Karma")


@dataclass
class Assignment:
    include: bool
    name: str                       # yeni binanın adı; aynı adlı satırlar tek binada birleşir
    utility: UtilityType
    target: int | None = None       # mevcut bina id'si; None = yeni bina
    use_type: str = "Karma"
    area_m2: float = 0.0
    floors: int = 1


@dataclass
class ImportPlan:
    new: list = field(default_factory=list)        # [(Building, [UtilityReading])]
    updates: dict = field(default_factory=dict)    # bina id -> [UtilityReading]
    errors: list[str] = field(default_factory=list)
    cost_estimated: int = 0
    conflicts: list[str] = field(default_factory=list)
    filled: list[str] = field(default_factory=list)   # tam yıl için 0 ile doldurulan aylar


def _full_year(rows, fill: bool, label: str, plan: ImportPlan):
    """Uygulama yıllık KPI için en az bir tam (12 aylık) yıl ister. Yoksa en dolu yılın eksik ayları 0 ile doldurulur
    (fill=True) ya da hata yazılır."""
    months: dict[int, set] = {}
    for r in rows:
        months.setdefault(r.year, set()).add(r.month)
    if any(len(m) == 12 for m in months.values()):
        return rows
    if not months:
        plan.errors.append(f"«{label}»: kayıt yok.")
        return rows
    year = max(months, key=lambda y: (len(months[y]), y))
    missing = sorted(set(range(1, 13)) - months[year])
    if not fill:
        plan.errors.append(f"«{label}»: hiçbir yılda 12 ay yok (en dolu {year}: {len(months[year])} ay). "
                           "Boş ayları 0 saymayı seçin ya da diğer ayların verisini ekleyin.")
        return rows
    util = next(r.utility for r in rows if r.year == year)
    plan.filled.append(f"«{label}» {year}: {', '.join(map(str, missing))}. ay 0 kabul edildi.")
    return sorted(rows + [UtilityReading(util, year, m, 0.0, 0.0) for m in missing], key=lambda r: (r.year, r.month, r.utility.value))


def build_plan(series: list[MeterSeries], assigns: list[Assignment], tariffs: dict | None = None,
               lat: float | None = None, lon: float | None = None, address: str = "", fill_missing: bool = True) -> ImportPlan:
    """Seçili serileri binalara dönüştürür. Aynı binaya düşen aynı tür ve aydaki seriler TOPLANIR (ör. bir binanın iki gaz sayacı)."""
    from datetime import date
    from .models import Building
    plan = ImportPlan()
    groups: dict = {}
    for s, a in zip(series, assigns):
        if not a.include:
            continue
        if a.target is None and not a.name.strip():
            plan.errors.append(f"«{s.name}»: bina adı boş.")
            continue
        s = MeterSeries(s.name, a.utility, s.source, s.kind, dict(s.consumption), dict(s.cost), native_unit=s.native_unit)
        rs, est = s.readings(tariffs)
        plan.cost_estimated += est
        key = ("id", a.target) if a.target is not None else ("new", norm(a.name))
        g = groups.setdefault(key, {"a": a, "rows": {}, "names": []})
        g["names"].append(s.name)
        for r in rs:
            k = (r.utility, r.year, r.month)
            if k in g["rows"]:
                old = g["rows"][k]
                g["rows"][k] = UtilityReading(r.utility, r.year, r.month, old.consumption + r.consumption, old.cost + r.cost)
                plan.conflicts.append(f"{a.name or a.target}: {r.month}/{r.year} {r.utility.value} birden çok sayaçtan geliyor; toplandı.")
            else:
                g["rows"][k] = r
    for (kind, ident), g in groups.items():
        a, rows = g["a"], sorted(g["rows"].values(), key=lambda r: (r.year, r.month, r.utility.value))
        if kind == "id":
            plan.updates[ident] = rows
            continue
        if a.area_m2 <= 0:
            plan.errors.append(f"«{a.name}»: brüt alan (m²) girilmedi; yoğunluk ve sınıf hesapları alan olmadan yapılamaz.")
            continue
        rows = _full_year(rows, fill_missing, a.name.strip(), plan)
        b = Building(name=a.name.strip(), address=address, use_type=a.use_type, floor_area_m2=float(a.area_m2),
                     year_built=date.today().year - 30, floors=max(int(a.floors or 1), 1), occupants=0, lat=lat, lon=lon)
        plan.new.append((b, rows))
    # aynı mesajı tekrar etme
    plan.conflicts = list(dict.fromkeys(plan.conflicts))
    return plan


# ---- bina adı eşleştirme ---------------------------------------------------------------------------------------
_FILLER = re.compile(r"\b(binasi|bina|binalari)\b")


def name_key(text: str) -> str:
    """Eşleştirme anahtarı: Türkçe karakter/büyük-küçük harf/noktalama ve yıl farkı yok sayılır ("12.LAB BİNASI 2023" = "12. lab binası")."""
    t = norm(clean_name(text))
    t = re.sub(r"[^\w]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _core(text: str) -> str:
    return re.sub(r"\s+", " ", _FILLER.sub(" ", name_key(text))).strip()


def suggest_building(series_name: str, buildings: list[tuple[int, str]], aliases: dict[str, int]) -> tuple[int | None, str]:
    """Seri için bina önerisi: (building_id | None, neden). Önce hatırlanan eşleştirme, sonra ad eşitliği
    (dolgu sözcükleri atılmış: "binası", "blok" …). Belirsizse (birden çok aday) öneri yapılmaz."""
    ids = {bid for bid, _ in buildings}
    k = name_key(series_name)
    if aliases.get(k) in ids:
        return aliases[k], "hatırlanan eşleştirme"
    core = _core(series_name)
    if not core:
        return None, ""
    hits = [bid for bid, bname in buildings if _core(bname) == core]
    if len(hits) == 1:
        return hits[0], "aynı ad"
    return None, ""
