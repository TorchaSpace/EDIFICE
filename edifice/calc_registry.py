"""Hesap izlenebilirliği ve standart kapsamı kaydı.

CALCULATIONS: uygulamadaki her hesabın formülü, dayandığı standart/yöntem, veri kaynağı ve kodu.
STANDARDS:    proje hedefindeki standart ve mevzuat listesinin uygulamadaki durumu (açık analizi).
TOOLS:        değerlendirilen yazılım/veri altyapısı ve karar.

Kural (evidence.py ile aynı): madde numarası ya da sayısal değer ancak kaynağın kendisi okunduysa yazılır; okunmadıysa
"doğrulanmadı" denir. Standart metinlerinin çoğu ücretlidir (TSE/ISO/CEN/ASHRAE) ve bu çalışmada okunmamıştır."""
from __future__ import annotations

USED, PARTIAL, MISSING, NA = "Kullanılıyor", "Kısmi", "Eksik", "Bilinçli olarak yok"
STATUS_ORDER = (USED, PARTIAL, MISSING, NA)

# (anahtar, başlık, formül, standart / yöntem, veri kaynağı, modül)
CALCULATIONS: list[tuple[str, str, str, str, str, str]] = [
    ("eui", "Enerji yoğunluğu (EUI / SNET)", "EUI = (E_elektrik + E_gaz) / A_brüt  [kWh/m²·yıl]",
     "ETKB Binalarda Kıyaslama Rehberi (spesifik nihai enerji, ölçülmüş/operasyonel kıyas)", "Ölçülen: fatura/sayaç; Beyan: brüt alan",
     "engine/kpi.py"),
    ("carbon", "Karbon (Kapsam 1-2)", "CO2e = E_elektrik·EF_el + E_gaz·EF_gaz",
     "ETKB emisyon faktörü formu 2023 (EF_el = 0,469 tCO2e/MWh, dağıtım); IPCC 2006 (EF_gaz = 0,202 kg/kWh)", "Ölçülen tüketim × resmî faktör",
     "engine/kpi.py"),
    ("cost", "Enerji ve su maliyeti", "Maliyet = Σ fatura tutarı (yoksa tüketim × tarife → TAHMİNİ)", "-", "Ölçülen fatura ya da Ayarlar'daki tarife",
     "engine/kpi.py"),
    ("class", "Enerji sınıfı göstergesi (A-G)", "Ep = 100 · EUI / EUI_kıyas ; sınıf = BEP-TR ölçeği (A<40 … G≥175)",
     "ÇŞİDB EKB sınıf tablosu (birincil). Birincil enerji katsayıları ve referans bina YOK → resmî EKB değildir",
     "EUI + kullanım tipi kıyası (ENERGY STAR 2024 medyanı, ABD)", "engine/rating.py"),
    ("percentile", "Benzer binalara göre sıralama", "P = Φ( ln(EUI/EUI_kıyas) / σ ), σ = 0,35 (varsayım)", "Log-normal dağılım varsayımı",
     "Kıyas değeri", "engine/rating.py"),
    ("health", "Building Health Score", "Σ w_i · puan_i (enerji, karbon, su, ekipman); ağırlık duyarlılık aralığı", "Kuruma özgü gösterge (standart değil)",
     "KPI + ekipman yaşı/durumu", "engine/health.py"),
    ("savings", "Öneri tasarrufu (katalog)", "ΔE = E_kalem · s (düşük/tipik/yüksek) ; aynı kalemde birleşim 1 − Π(1 − s_i)",
     "Literatür aralıkları (evidence.py düzeyleri)", "Ölçülen tüketim × katalog oranı", "engine/opportunities.py"),
    ("physics_u", "Kabuk U-değeri", "U = 1 / (R_si + Σ d/λ + R_se) ; R_se = 0,04, R_si = 0,10/0,13/0,17", "EN ISO 6946 ilkesi (standart metni okunmadı; R değerleri yaygın aktarım)",
     "Saha etüdü / proje (katman kalınlığı, λ)", "engine/envelope.py"),
    ("physics_h", "Isı kayıp katsayısı", "H = Σ U·A + ΔU_tb·ΣA + 0,336 · n · V  [W/K]", "Kararlı hal ısı dengesi (fizik); hava ρc = 1,204 kg/m³ × 1005 J/kgK",
     "Kabuk alanları, hava değişimi (kullanıcı)", "engine/envelope.py"),
    ("physics_q", "Aylık ısıtma ihtiyacı ve yakıt", "Q_m = H · HDD_m · 24/1000 ; E = Q / η",
     "Derece-gün yaklaşımı (TS 825 / EN ISO 52016-1 aylık-saatlik yöntemi DEĞİL; kazançlar 15 °C tabanında örtük)",
     "Open-Meteo HDD (yeniden analiz), sistem verimi (kullanıcı)", "engine/envelope.py"),
    ("physics_combo", "Birleşik önlem etkisi", "Tasarruf = E_ölçülen · (1 − E_model,yeni / E_model,mevcut)",
     "Fizik modeli (etkileşim kendiliğinden: yalıtım yükü düşürür, verim kalan yüke uygulanır)", "Kalibre edilmiş model + ölçülen gaz",
     "engine/envelope.py"),
    ("physics_inverse", "Ters model: etkin ısı kayıp katsayısı", "H_etkin = b · η · 1000 / 24 (b: aylık gaz–HDD eğimi)", "PRISM tipi değişken tabanlı derece-gün yaklaşımı (genel yöntem)",
     "Ölçülen gaz + HDD", "engine/envelope.py"),
    ("weather_norm", "Hava normalizasyonu", "E_m = a + b·HDD_m + c·CDD_m (b,c ≥ 0); normal yıl = son 10 yıl", "IPMVP / ISO 50006 baz çizgisi ilkesi (metinler okunmadı)",
     "Ölçülen tüketim + Open-Meteo", "engine/weather_norm.py"),
    ("mv", "Gerçekleşen tasarruf (M&V)", "Tasarruf = Σ(ŷ_baz − y_sonrası) ; ±1,96·RMSE·√m ; CV(RMSE), NMBE (n−p)",
     "IPMVP Option C yaklaşımı; ASHRAE Guideline 14 ölçütleri (%15 / %5, doğrulanmadı)", "Proje öncesi ≥12, sonrası ≥3 ay ölçüm", "engine/mv.py"),
    ("fsu", "Kesirsel tasarruf belirsizliği", "FSU = t·1,26·CV·√((n/m)(1+2/n)) / F", "Reddy & Claridge (2000) / ASHRAE G14 eki — DOĞRULANMADI", "M&V baz modeli",
     "engine/stats.py"),
    ("errors", "Tahmin hatası ölçütleri", "CV(RMSE), NMBE, MAPE, R²", "ASHRAE G14 tanımlarının yaygın aktarımı (doğrulanmadı)", "Model vs ölçüm", "engine/stats.py"),
    ("npv", "NPV, IRR, geri ödeme", "NPV = −C_0 + Σ S·((1+e)(1−d))^(t−1) / (1+r)^t", "AB 244/2012 Ek I (reel iskonto, ≥20 yıl, duyarlılık)", "Tasarruf + Ayarlar",
     "engine/finance.py"),
    ("global_cost", "Küresel maliyet", "C_g = C_I + Σ C_a,i·R_d(i) + Σ yenileme·R_d − V_f·R_d(τ)", "AB 244/2012 Ek I; EN 15459-1 aynı yapıyı tanımlar (metni okunmadı)",
     "Yatırım, yıllık gider, ekipman ömrü", "engine/finance.py"),
    ("optimizer", "Bütçe içi en iyi paket", "max NPV, Σ CAPEX ≤ bütçe (kaba kuvvet ≤14 öneri)", "Kombinatoryal optimizasyon", "Katalog + KPI", "engine/optimizer.py"),
    ("pareto", "Çok amaçlı optimizasyon", "Pareto cephesi: NPV, enerji, karbon, su ↑ ; CAPEX ↓", "Pareto baskınlığı (kaba kuvvet)", "Katalog + KPI", "engine/optimizer.py"),
    ("pv", "GES üretimi ve boyutu", "Aylık kWh/kWp (PVGIS) × kWp ; öz tüketim = min(üretim·0,85, tüketim)", "PVGIS (AB JRC) modeli; eşzamanlılık varsayım",
     "PVGIS API + ölçülen elektrik", "engine/solar_sizing.py"),
    ("quality", "Veri güvenilirliği", "100 − Σ ceza (eksik ay, aykırı, tarifeden türetme, makul aralık)", "Sağduyu eşikleri (standart değil)", "Girdiler", "quality.py"),
    ("provenance", "Ölçülen / tahmini / eksik ayrımı", "Her girdi: fatura → Ölçülen; tarife/beyan/varsayım → Tahmini; yok → Eksik", "-", "Girdiler + evidence.py düzeyleri",
     "provenance.py"),
    ("split", "Eğitim / Doğrulama / Test", "Bina düzeyinde SHA-256 tabanlı deterministik, katmanlı ayrım; test binası eğitimde görülmez", "Gruplu çapraz doğrulama ilkesi",
     "Kurumsal bina veri setleri (ODTÜ, İTÜ)", "dataset_split.py"),
]

# (standart, durum, uygulamada nerede, eksik / sonraki adım, doğrulama notu)
STANDARDS: list[tuple[str, str, str, str, str]] = [
    ("TS 825:2024 (Binalarda ısı yalıtım kuralları)", PARTIAL,
     "Fizik modeli: U-değeri, ısı kayıp katsayısı, derece-gün ısıtma ihtiyacı (engine/envelope.py); hedef U değerleri kullanıcı girer.",
     "İklim bölgesi tablosu, bölgeye göre sınır U değerleri ve standardın aylık net ısıtma/soğutma enerjisi yöntemi uygulanmadı.",
     "Zorunluluk: MHGM 2025/1 Tebliği, RG 20.2.2025/32819, yürürlük 1.4.2025 (ikincil kaynaktan okundu). Standart metni TSE'den ücretli; okunmadı."),
    ("BEP Yönetmeliği ve BEP-TR ulusal hesaplama yöntemi", PARTIAL,
     "A-G ölçeği ve yönetmelik eşikleri (engine/rating.py, evidence.OFFICIAL_THRESHOLDS); EKB hazırlık sayfası (reports_xlsx.py).",
     "BEP-TR yöntemi (birincil enerji katsayıları, referans bina, saatlik hesap) yok → sınıf yalnız göstergedir.",
     "Yönetmelik ve ÇŞİDB sınıf tablosu doğrudan okundu (birincil). BEP-TR yöntem belgesi/katsayıları herkese açık bulunamadı."),
    ("ETKB bina enerji tüketimi kıyaslama verileri", PARTIAL,
     "Rehberdeki ölçülmüş kıyas yöntemi ve göstergeler (SNET, sera gazı/m², su/m²) uygulanıyor.",
     "Türkiye'ye özgü sayısal kıyas değerleri yok; yedek olarak ENERGY STAR (ABD) medyanı kullanılıyor. ETKB'den bina tipine göre veri talep edilmeli.",
     "Rehber okundu (birincil); rehberde sayısal kıyas tablosu yok."),
    ("TS EN ISO 52016-1 (ısıtma/soğutma ihtiyacı, saatlik/aylık)", MISSING,
     "Yerine derece-gün yaklaşımı (engine/envelope.py) var; açıkça '52016-1 değildir' diye etiketli.",
     "Saatlik 5R1C/tam dinamik yöntem ya da EnergyPlus arka ucu. Güneş/iç kazanç, ısıl kütle, soğutma ihtiyacı.", "Standart metni okunmadı."),
    ("EN ISO 52000-1 (EPB çerçevesi, birincil enerji)", PARTIAL,
     "Nihai (teslim edilen) enerji ve yakıt/elektrik ayrımı; teslim = ihtiyaç / verim zinciri (fizik modelinde).",
     "Birincil enerji katsayıları (f_P) ve EPB enerji dengesi yok (BEP-TR katsayıları bekleniyor).", "Standart metni okunmadı."),
    ("EN ISO 6946 (U-değeri)", USED,
     "Katmanlı opak eleman U = 1/(R_si + Σd/λ + R_se), yön bazlı R_si (engine/envelope.py).",
     "Hava boşlukları, homojen olmayan katmanlar, mekanik bağlantı düzeltmeleri; toprak temaslı döşeme (EN ISO 13370) için U doğrudan girilir.",
     "ISO 6946:2017 önizlemesi: U = 1/R_tot, R_se = 0,04, R_si 0,10-0,20 aralığı görüldü; yön bazlı ayrım yaygın aktarım."),
    ("ISO 50006 (EnPI ve enerji baz çizgisi) ve ISO 50015 (M&V)", PARTIAL,
     "Hava duyarlı baz çizgisi (weather_norm.py), EnPI olarak EUI, M&V (mv.py), hata ölçütleri (stats.py).",
     "Doluluk/çalışma saati gibi ek ilgili değişkenler, EnPI oranı izleme ekranı, yazılı M&V planı şablonu.", "Standart metinleri okunmadı."),
    ("IPMVP (özellikle Option C)", USED,
     "Bütün bina sayaç verisiyle baz model + düzeltilmiş tasarruf, %95 belirsizlik (engine/mv.py, Projeler > Proje takibi).",
     "Option A/B (önlem izolasyonu) ve D (kalibre simülasyon: fizik modeli bunun temelidir) henüz yok.", "Protokol metni okunmadı (ikincil)."),
    ("ASHRAE Guideline 14", PARTIAL,
     "CV(RMSE) ve NMBE (n−p), baz model kabul ölçütü, kesirsel tasarruf belirsizliği (stats.py), fizik modeli kalibrasyon istatistiği.",
     "Eşikler (%15 / %5) ve FSU formülü standarttan doğrulanmalı; saatlik veri ölçütleri.",
     "Standart okunmadı; LBNL rehberi kendi önerisini (R²>0,7, CV(RMSE)<%25, NMBE<%0,5) veriyor — farklılık not edildi."),
    ("ASHRAE Standard 140 (simülasyon programı doğrulaması)", MISSING,
     "-", "BESTEST vakaları uygulanmadı. Derece-gün modeli bu standardın kapsamına girmez; dinamik motor (EnergyPlus) eklenirse onun 140 sonuçları referans alınır.",
     "Standart okunmadı."),
    ("TS EN 16941-1 ve 16941-2 (yağmur suyu ve gri su)", MISSING,
     "Su yalnız m³ ve m³/m² KPI olarak izleniyor.",
     "Çatı alanı + yağış (MGM) + talep ile yağmur suyu verimi ve depo boyutu; gri su geri kazanımı; su önlemleri kataloğu.", "Standart metinleri okunmadı."),
    ("Su Verimliliği Yönetmeliği", MISSING,
     "-", "Yönetmelik kapsamı ve binalara getirdiği yükümlülükler incelenmeli; su önlemleri buna göre eklenmeli.", "Metin bu çalışmada okunmadı."),
    ("EN 15459-1 (ekonomik değerlendirme, küresel maliyet)", PARTIAL,
     "Küresel maliyet (yenileme + kalıntı değer, reel iskonto) finance.global_cost; NPV/IRR/duyarlılık.",
     "Bileşen bazlı ömür/bakım tabloları (standart ekleri), enerji fiyat senaryoları.", "Yapı AB 244/2012 Ek I'den (birincil); EN 15459-1 metni okunmadı."),
    ("EN ISO 52120-1 (bina otomasyonu, BACS sınıfları)", MISSING,
     "-", "BACS sınıfı (A-D) girdisi ve sınıf faktörleri; faktörler standarttan doğrulanmadan varsayılan konmayacak.", "Standart okunmadı."),
    ("EN 16798 (iç ortam, havalandırma)", MISSING,
     "Hava değişimi fizik modelinde kullanıcı girdisi.",
     "İç ortam kategorileri, tasarım sıcaklıkları ve kişi/alan bazlı havalandırma debisi ile n değerinin türetilmesi; konfor riski kontrolü.", "Standart okunmadı."),
]

# (araç / veri, durum, değerlendirme)
TOOLS: list[tuple[str, str, str]] = [
    ("EnergyPlus", MISSING, "Ücretsiz, açık kaynak dinamik motor. Önerilen: isteğe bağlı arka uç (kabuk JSON → 'shoebox' IDF → EnergyPlus CLI), hızlı fizik modelini "
     "doğrulamak/kalibre etmek için. Masaüstü kuruluma gömmek boyutu büyütür; AWS üzerinde toplu çalıştırma daha uygun."),
    ("OpenStudio", MISSING, "EnergyPlus üzerine SDK + 'measure' altyapısı. Otomatik dönüşüm önlemlerini simülasyonda uygulamak için sunucu tarafında değerlendirilmeli; şimdilik gerekmez."),
    ("PVGIS", USED, "GES üretimi (solar.py, engine/solar_sizing.py); önbellekli."),
    ("MGM iklim verileri", MISSING, "Şu an Open-Meteo yeniden analizi (istasyon ölçümü değil, ticari kullanım ücretli). MGM istasyon verisi kurumsal talep/ücret gerektirir; "
     "veri gelince weather tablosuna aynı biçimde (aylık HDD/CDD) aktarılır."),
    ("ETKB emisyon faktörleri", USED, "2023 dönemi (26.12.2025 yayım) faktörleri varsayılan; Ayarlar'dan güncellenir."),
    ("Güncel enerji fiyatları", PARTIAL, "Fatura tutarları (ölçülen) ya da Ayarlar'daki tarife (tahmini). EPDK tarife tablolarının otomatik alınması yok."),
    ("SciPy", NA, "Şu an gerekmiyor (regresyon numpy ile). Sınırlı en küçük kareler/kalibrasyon genişlerse eklenebilir."),
    ("Pyomo", NA, "Harici çözücü (CBC/GLPK) kurulumu gerektirir; ≤14 öneride kaba kuvvet kesin çözüm veriyor. Portföy düzeyi bütçe dağıtımı (MILP) gelirse yeniden değerlendirilir."),
    ("pymoo", MISSING, "Katalog 14 öneriyi aşınca NSGA-II ile Pareto cephesi için uygun; şimdilik kaba kuvvet Pareto (optimizer.pareto_packages) yeterli."),
    ("scikit-learn", MISSING, "ODTÜ/İTÜ verisi geldikten sonra (GroupKFold, gradyan artırma) uygun; ayırma altyapısı (dataset_split.py) kütüphanesiz hazır."),
]


def render_markdown() -> str:
    lines = ["# Standart ve altyapı açık analizi", "",
             "Bu belge `edifice/calc_registry.py` kaydından `python tools/make_docs.py` ile üretilir; elle düzenlemeyin.", "",
             "Durumlar: **Kullanılıyor** · **Kısmi** · **Eksik** · **Bilinçli olarak yok**. Standart metinlerinin çoğu ücretlidir ve okunmamıştır; "
             "madde numarası ancak kaynak okunduysa yazılır.", "", "## Standartlar ve mevzuat", "",
             "| Standart | Durum | Uygulamada | Eksik / sonraki adım | Doğrulama |", "|---|---|---|---|---|"]
    for name, st, where, gap, note in STANDARDS:
        lines.append(f"| {name} | {st} | {where} | {gap} | {note} |")
    lines += ["", "## Yazılım ve veri altyapısı", "", "| Araç / veri | Durum | Değerlendirme |", "|---|---|---|"]
    for name, st, note in TOOLS:
        lines.append(f"| {name} | {st} | {note} |")
    lines += ["", "## Hesap izlenebilirliği", "", "| Hesap | Formül | Standart / yöntem | Veri kaynağı | Kod |", "|---|---|---|---|---|"]
    for _, title, formula, std, data, mod in CALCULATIONS:
        lines.append(f"| {title} | `{formula}` | {std} | {data} | `edifice/{mod}` |")
    return "\n".join(lines) + "\n"
