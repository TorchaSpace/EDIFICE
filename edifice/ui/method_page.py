"""Kaynaklar ve Yöntem: uygulamadaki her varsayımın dayandığı kanıt ve doğrulama düzeyi."""
from __future__ import annotations

from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from .. import provenance
from ..calc_registry import CALCULATIONS, MISSING, NA, PARTIAL, STANDARDS, TOOLS, USED
from ..evidence import LEVELS, OFFICIAL_THRESHOLDS, SOURCES, parameter_rows
from ..service import Project
from .pages import _clear_layout, _page
from .widgets import AMBER, G, INDIGO, MUTED, RED, SUB, TEXT, Panel, badge, header, muted

LEVEL_COLOR = {"birincil": G, "özet": "#5BE3B4", "ikincil": AMBER, "varsayım": RED}
LEVEL_HELP = {
    "birincil": "Kaynağın kendisi (tablo, rapor ya da resmi sayfa) okundu; rakamlar oradan alındı.",
    "özet": "Makalenin özeti ya da yayıncı sayfası okundu; tam metin okunmadı.",
    "ikincil": "Rakam başka bir kaynağın aktarımından alındı; asıl kaynakla doğrulanmalı.",
    "varsayım": "Doğrulanabilir kaynak bulunamadı; gerçek değerle Ayarlar'dan değiştirilmeli.",
}


def _row(title: str, value: str, level: str, note: str, srcs: list[str]) -> QFrame:
    box = QFrame()
    box.setObjectName("inner")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(16, 12, 16, 12)
    lay.setSpacing(4)
    top = QHBoxLayout()
    t = QLabel(title)
    t.setStyleSheet("font-size: 13px; font-weight: 700; background: transparent;")
    v = QLabel(value)
    v.setStyleSheet(f"color: {G}; font-size: 12px; font-family: 'DM Mono','SF Mono',Menlo,monospace; background: transparent;")
    top.addWidget(t)
    top.addStretch()
    top.addWidget(v)
    top.addWidget(badge(LEVELS[level], LEVEL_COLOR[level]))
    lay.addLayout(top)
    n = QLabel(note)
    n.setWordWrap(True)
    n.setStyleSheet(f"color: {SUB}; font-size: 12px; background: transparent;")
    lay.addWidget(n)
    if srcs:
        s = QLabel("Kaynak: " + ", ".join(srcs))
        s.setStyleSheet(f"color: {MUTED}; font-size: 11px; background: transparent;")
        lay.addWidget(s)
    return box


STATUS_COLOR = {USED: G, PARTIAL: AMBER, MISSING: RED, NA: MUTED}
PROV_COLOR = {provenance.MEASURED: G, provenance.ESTIMATED: AMBER, provenance.MISSING: RED}


def _status_row(title: str, status: str, color: str, lines: list[str]) -> QFrame:
    box = QFrame()
    box.setObjectName("inner")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(16, 12, 16, 12)
    lay.setSpacing(4)
    top = QHBoxLayout()
    t = QLabel(title)
    t.setWordWrap(True)
    t.setStyleSheet("font-size: 13px; font-weight: 700; background: transparent;")
    top.addWidget(t, 1)
    top.addWidget(badge(status, color))
    lay.addLayout(top)
    for i, text in enumerate(x for x in lines if x and x != "-"):
        n = QLabel(text)
        n.setWordWrap(True)
        n.setStyleSheet(f"color: {SUB if i == 0 else MUTED}; font-size: {12 if i == 0 else 11}px; background: transparent;")
        lay.addWidget(n)
    return box


class MethodPage:
    def __init__(self, project: Project, store=None):
        self.project, self.store = project, store
        self.widget, lay = _page()
        a = project.assumptions
        lay.addWidget(header("Metodoloji", "Kaynaklar ve yöntem",
                             "Her varsayımın hangi çalışmaya dayandığını ve kaynağın ne kadar doğrulandığını şeffaf biçimde gösterir. "
                             "Doğrulanamayan her şey açıkça \"Varsayım\" diye işaretlenir."))

        self.prov = Panel("Veri kökeni · bu bina", "Hesaba giren her verinin ölçülen, tahmini ya da eksik olduğu")
        inner = QVBoxLayout()
        inner.setSpacing(6)
        self.prov.layout().addLayout(inner)
        self.prov.lay = inner
        lay.addWidget(self.prov)
        self.set_weather(None)

        st = Panel("Standart ve mevzuat kapsamı", "Proje hedefindeki standartların uygulamadaki durumu (ayrıntı: docs/STANDART_ANALIZI.md)")
        for name, status, where, gap, note in STANDARDS:
            st.lay.addWidget(_status_row(name, status, STATUS_COLOR[status], [where, "Eksik / sonraki adım: " + gap, "Doğrulama: " + note]))
        lay.addWidget(st)
        tl = Panel("Yazılım ve veri altyapısı", "Değerlendirilen araçlar ve karar")
        for name, status, note in TOOLS:
            tl.lay.addWidget(_status_row(name, status, STATUS_COLOR[status], [note]))
        lay.addWidget(tl)
        cp = Panel("Hesap izlenebilirliği", "Her hesabın formülü, dayandığı standart/yöntem ve veri kaynağı")
        for _, title, formula, std, data, mod in CALCULATIONS:
            cp.lay.addWidget(_status_row(title, mod, INDIGO, [formula, "Standart / yöntem: " + std, "Veri: " + data]))
        lay.addWidget(cp)

        rows = parameter_rows(a)
        opps = project.opportunities
        counts = Counter([r[4] for r in rows] + [o.evidence_level for o in opps])
        sc = Panel("Güven ölçeği", f"{sum(counts.values())} varsayımın dağılımı")
        for lvl in ("birincil", "özet", "ikincil", "varsayım"):
            line = QHBoxLayout()
            line.addWidget(badge(LEVELS[lvl], LEVEL_COLOR[lvl]))
            cnt = QLabel(f"{counts.get(lvl, 0)} varsayım")
            cnt.setStyleSheet(f"color: {TEXT}; font-size: 13px; font-weight: 600; background: transparent;")
            line.addWidget(cnt)
            line.addWidget(muted(LEVEL_HELP[lvl]), 1)
            sc.lay.addLayout(line)
        lay.addWidget(sc)

        pp = Panel("Hesap parametreleri", "Değerler Ayarlar ekranından değiştirilebilir; kaynak ve düzey burada görünür")
        group = None
        for g, name, value, srcs, level, note in rows:
            if g != group:
                gl = QLabel(g.upper())
                gl.setObjectName("eyebrow")
                pp.lay.addSpacing(6)
                pp.lay.addWidget(gl)
                group = g
            pp.lay.addWidget(_row(name, value, level, note, srcs))
        lay.addWidget(pp)

        ot = Panel("Resmî eşikler (Türkiye)", "Binalarda Enerji Performansı Yönetmeliği ve ÇŞİDB belgesinden, doğrudan okunarak alındı")
        for title, text, src in OFFICIAL_THRESHOLDS:
            ot.lay.addWidget(_row(title, "", "birincil", text, [src]))
        lay.addWidget(ot)

        op = Panel("Dönüşüm önerileri: tasarruf aralıkları", "Etkilenen kalemde bina düzeyinde tasarruf: düşük · tipik · yüksek")
        for o in opps:
            val = f"%{o.saving_for('low') * 100:.1f} · %{o.saving_pct * 100:.1f} · %{o.saving_for('high') * 100:.1f}".replace(".", ",")
            op.lay.addWidget(_row(o.name, val, o.evidence_level, o.basis or "Kullanıcı tanımlı.", list(o.evidence)))
        lay.addWidget(op)

        sp = Panel("Kaynakça", "Metinde kısaltmayla anılan çalışmalar")
        for key, s in SOURCES.items():
            box = QFrame()
            box.setObjectName("inner")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            top = QHBoxLayout()
            k = QLabel(key)
            k.setStyleSheet(f"color: {G}; font-size: 11px; font-family: 'DM Mono','SF Mono',Menlo,monospace; background: transparent;")
            top.addWidget(k)
            top.addStretch()
            top.addWidget(badge(LEVELS[s["level"]], LEVEL_COLOR[s["level"]]))
            bl.addLayout(top)
            c = QLabel(s["cite"])
            c.setWordWrap(True)
            c.setStyleSheet("font-size: 13px; font-weight: 600; background: transparent;")
            bl.addWidget(c)
            n = QLabel(s["note"])
            n.setWordWrap(True)
            n.setStyleSheet(f"color: {SUB}; font-size: 12px; background: transparent;")
            bl.addWidget(n)
            shown = s["url"] if len(s["url"]) <= 90 else s["url"][:87] + "…"     # uzun bağlantı sayfayı yatayda taşırmasın
            link = QLabel(f'<a style="color:{INDIGO}" href="{s["url"]}">{shown}</a>')
            link.setToolTip(s["url"])
            link.setOpenExternalLinks(True)
            link.setTextInteractionFlags(Qt.TextBrowserInteraction)
            link.setStyleSheet("font-size: 11px; background: transparent;")
            bl.addWidget(link)
            sp.lay.addWidget(box)
        lay.addWidget(sp)

        lp = Panel("Sınırlamalar", "Sonuçlar nasıl okunmalı")
        for text in (
            "Kıyas değerleri ABD ulusal medyanıdır (ENERGY STAR/CBECS). Türkiye iklimi ve işletme alışkanlıkları farklıdır; BEP-TR referans değerleri girildikçe sonuçlar iyileşir.",
            "Enerji sınıfı (A-G) ve benzer binalara göre yüzdelik göstergedir; resmi Enerji Kimlik Belgesi değildir. Sınır değerleri resmi tablodan doğrulanamadı.",
            "Tasarruf aralıkları yayımlanmış çalışmalardan türetilmiştir ve bina özelinde etüt/ölçümün yerini tutmaz. Tahmin ile ölçüm arasında ortalama +%34 (SS %55) fark "
            "gözlenmiştir (van Dronkelaar ve ark. 2016); bu yüzden finans ekranında düşük-yüksek aralığı ve duyarlılık tablosu gösterilir.",
            "Yatırım maliyetleri (₺/m²) doğrulanmış bir kaynağa dayanmaz; teklif ya da keşif bedeliyle değiştirilmelidir.",
            "Resmî Enerji Kimlik Belgesi teoriktir (standart iklim, belirli enerji hizmetleri); bu uygulama ETKB'nin önerdiği ikinci yöntemi, yani fatura/sayaç verisine dayalı ölçülmüş kıyaslamayı kullanır. İkisi birebir aynı sayıyı vermez.",
            "Hava normalizasyonu ve M&V (IPMVP Option C) derece-gün regresyonuyla yapılır; ASHRAE Guideline 14 eşikleri ve belirsizlik formülü standarttan doğrulanmamıştır.",
            "Fizik modeli bir derece-gün yaklaşımıdır (EN ISO 6946 U-değeri + kararlı hal ısı kaybı); TS 825:2024 ya da EN ISO 52016-1 hesabı değildir ve resmî belge yerine geçmez.",
        ):
            l = QLabel("•  " + text)
            l.setWordWrap(True)
            l.setStyleSheet(f"color: {SUB}; font-size: 13px; background: transparent;")
            lp.lay.addWidget(l)
        lay.addWidget(lp)
        lay.addStretch()

    def set_weather(self, has_weather):
        _clear_layout(self.prov.lay)
        env = self.store.load_envelope(self.project.building_id) if self.store is not None else None
        try:
            items = provenance.classify(self.project, envelope=env, has_weather=has_weather)
        except Exception as ex:                      # veri kökeni gösterimi sayfayı asla düşürmemeli
            self.prov.lay.addWidget(muted(f"Veri kökeni hesaplanamadı: {ex}"))
            return
        cnt = provenance.summary(items)
        self.prov.lay.addWidget(muted(" · ".join(f"{k}: {v}" for k, v in cnt.items())))
        for it in items:
            self.prov.lay.addWidget(_status_row(f"{it.group} · {it.name}", it.status, PROV_COLOR[it.status], [it.detail]))
