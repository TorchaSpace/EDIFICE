# EDIFI'CE: Proje Notları

Kaynak: `EDIFICE_MVP.pdf` (Teknik ve Ürün Önerileri, Kısa Kapsam Notu). Bu proje TradingBot ile ilgisizdir.

## Hedef (Faz 1 MVP)
Tek bir gerçek pilot binanın verilerini alıp mevcut performansını analiz eden, dönüşüm önerileri çıkaran ve bu önerilerin enerji, karbon, CAPEX, tasarruf ve geri ödeme etkisini gösteren, çalışan bir **Python desktop uygulaması**.

## Teknoloji
- Python + PySide6 (desktop UI)
- pandas / openpyxl (Excel-CSV import)
- SQLite (MVP veri tabanı), ileride PostgreSQL
- Hesaplama motoru UI'dan ayrı, modüler Python servisleri olarak tutulur

## MVP'de olması gerekenler
- Building Overview
- Elektrik / doğalgaz / su takibi
- Enerji ve karbon KPI'ları
- Building Health Score
- Dönüşüm önerileri
- Current vs Target karşılaştırması
- CAPEX, yıllık tasarruf, geri ödeme süresi
- Basit rapor çıktısı

## Sonraki fazlara bırakılanlar (scope'a ekleme)
Gerçek zamanlı IoT, kapsamlı BMS entegrasyonu, Digital Twin/BIM, 3D görselleştirme, AI optimizasyonu, predictive maintenance, gelişmiş ESG ve finansman entegrasyonları.

## Veri akışı
- Bina bilgisi: müşteri / saha ekibi
- Elektrik, doğalgaz, su: fatura, Excel veya CSV
- HVAC, aydınlatma, bina kabuğu: saha etüdü
- Akış: import → doğrulama → veri tabanına yazma → hesap motoru

## Mimari kuralları
- Building, Utility Data, Equipment, KPI, Opportunity ve Scenario yapıları baştan ayrı tutulur.
- Ham veri, hesaplanan veri ve senaryo verisi karıştırılmaz. Böylece API, BMS, IoT, PostgreSQL ve AI katmanları sonra eklenebilir.

## Geliştirme sırası
1. Çalışan arayüz + mock veri
2. Gerçek veri girişi, Excel import, hesap motoru
3. Tek gerçek pilot bina + rapor çıktısı

Her adım çalışır halde teslim edilen küçük milestone'lara bölünür.

## Açık sorular / riskler
- **En kritik eksik:** Health Score, tasarruf oranı, dönüşüm önerisi ve ROI'nin hangi girdilerle, hangi formüllerle hesaplanacağı henüz tanımlı değil. Kod yazmadan önce netleştirilmeli.
- **En büyük risk:** Gereksiz özellik ekleyerek scope'u büyütmek.

## Çalışma kuralları
- Yanıtlar Türkçe.
- Önce hesap mantığını netleştir, sonra UI.

## Durum (Milestone 1 tamam)
Mock veriyle çalışan arayüz + hesap motoru hazır: `main.py`, `edifice/` (models, engine, service, ui), `tests/`. Çalıştırma için README. Sonra eklendi: uygulamadan Bina Ekle (bina bilgisi, 12 aylık tüketim, ekipman; `edifice/ui/building_dialog.py`, doğrulama `edifice/validation.py`) ve SQLite kaydı (`edifice/db.py`, `~/.edifice/edifice.db`). Kullanıcı Excel/CSV import istemedi, veri uygulamadan girilir. Sıradaki: gerçek pilot bina verisi, formüllerin/varsayımların netleşmesi ve düzenlenebilir ayarlar ekranı, PDF rapor.

## Tasarım
UI, kullanıcının Figma Make çıktısına ("Premium SaaS Dashboard Design", koyu tema) göre yapıldı: renkler `#070C12` zemin, `#0DDD96` yeşil, `#6366F1` indigo, `#F59E0B` amber, `#F43F5E` kırmızı; fontlar Manrope + DM Mono (yüklü değilse Menlo/Helvetica'ya düşer). Tasarım tokenları `edifice/ui/widgets.py` içinde, grafikler `edifice/ui/charts.py` içinde (özel çizim, aşağıdan yukarı yükselen animasyon). Figma'daki çoklu bina/portföy sayfaları MVP kapsamı dışında, sadece tek bina ekranları uygulandı.

## Ayarlar ve düzenleme (eklendi)
Hesap varsayımları (emisyon faktörü, tarifeler, kıyas değerleri, Health Score ağırlıkları, ekipman ömrü) ve öneri kataloğu artık SQLite'ta (`settings`, `opportunities`) ve **Ayarlar** ekranından düzenlenir (`edifice/ui/settings_page.py`). Binalar sonradan düzenlenebilir (sidebar bina kartı > "Bu binayı düzenle"). Kalan: öneri kataloğunu ekipmana göre otomatik seçme, PDF rapor, senaryo kaydı, fontları gömme.

## Rapor, uygunluk, senaryo (eklendi)
PDF rapor: `edifice/ui/report_pdf.py` (QPdfWriter, tek sayfa A4; "Rapor" butonu PDF üretir). Ekipmana göre öneri uygunluğu: `edifice/engine/relevance.py` (yüksek/orta/düşük öncelik, uygun değil, veri yok). Senaryo seçimi bina başına SQLite'ta (`scenarios`). Kalan: Manrope/DM Mono fontlarını gömmek (kullanıcı izniyle indirilecek), gerçek pilot bina verisiyle deneme.

## Excel ile bina ekleme (eklendi)
"+ Bina Ekle" önce yöntem seçtirir (`ui/add_choice.py`): formu doldur ya da Excel şablonu. `edifice/excel_io.py`: `build_template(path, example)` talimatlı/doğrulamalı .xlsx üretir (boş ya da örnek dolu), `read_workbook(path, tariffs)` okur ve `validation.build_from_inputs` ile doğrular; hatalar hücre/sayfa adıyla listelenir. Başarılıysa veri Bina Ekle penceresinde "Gözden Geçir" modunda açılır, kullanıcı kontrol edip kaydeder. Şablon yerleşimi sabittir (sayfa adları Bina/Tüketim/Ekipman, hücre konumları excel_io.py üstünde).

## Yatırımcı paketi (eklendi)
Enerji sınıfı + benchmark (`engine/rating.py`, Genel Bakış'ta sınıf skalası ve dağılım eğrisi; tahmini, resmi belge değil), finans motoru (`engine/finance.py`: NPV, IRR, indirgenmiş geri ödeme, 15 yıl reel nakit akışı; varsayımlar Ayarlar'da), bütçe simülatörü (`engine/optimizer.py` + Senaryo ekranında kaydırıcı: bütçeye göre NPV'yi maksimize eden paket otomatik seçilir). PDF'e sınıf rozeti ve NPV/IRR satırı eklendi. Fikir listesinde kalanlar: anomali yakalama, portföy görünümü, hazır demo binalar.

## Kanıta dayalı güçlendirme (eklendi)
Literatür taraması sonucu varsayımlar kaynaklara bağlandı: `edifice/evidence.py` (kaynak kaydı + parametre kaydı + doğrulama düzeyi: birincil/özet/ikincil/varsayım), uygulamada "Kaynaklar ve Yöntem" ekranı, `docs/KAYNAKCA.md` (`python tools/make_docs.py`). Değişenler: öneri tasarrufları aralıklı (düşük/tipik/yüksek, `Opportunity.saving_low/high/basis`), kullanım tipine göre EUI kıyası (ENERGY STAR 2024), emisyon faktörleri (bugün 0,469 / 0,182), ekipman türüne göre hizmet ömrü, Health Score ağırlık duyarlılığı aralığı, finans duyarlılık tablosu ve nakit akışında düşük/yüksek bantları. Kural: yeni bir sayı eklerken evidence.py'ye kaynak ve düzey yaz; doğrulanamıyorsa "varsayım" olarak işaretle. Eski kayıtlı varsayımlar `Store.EVIDENCE_VERSION` ile bir kez sıfırlanır.

## Resmî kaynak doğrulaması (eklendi)
Resmî belgeler doğrudan okundu ve işlendi: ETKB emisyon faktörü formu (elektrik 0,469 tCO2e/MWh dağıtım hattı), BEP Yönetmeliği (mevzuat.gov.tr; yeni bina D ve altı olamaz, NSEB ≥B, düşük karbonlu bina belgesi ≥C), ÇŞİDB sınıf tablosu (Ep: A 0-39 … G 175+, referans bina = 100), AB 244/2012 Annex I (ticari konut dışı için 20 yıl, reel iskonto, duyarlılık analizi), 2026 Yapı Yaklaşık Birim Maliyetleri Tebliği (yeniden inşa bedeli bağlamı). Hâlâ doğrulanamayanlar: BEP-TR referans bina EUI değerleri (yazılım hesaplar, herkese açık değil), birincil enerji katsayıları, yenileme yatırım birim fiyatları, tasarruf aralıklarının birçoğu (ikincil). Detay: docs/KAYNAKCA.md ve uygulamadaki Kaynaklar ve Yöntem ekranı.

BEP-TR kalibrasyon denemesi: Gerçek EKB çıktıları ve BEP-TR referans bina EUI değerleri herkese açık bulunamadı (yazılım hesaplıyor); ETKB Kıyaslama Rehberi yalnız yöntemi ve gösterge setini veriyor. Sınıfı kalibre etmek için bir bina için gerçek EKB (Ep, sınıf, alan, birincil enerji) gerekir.

## Figma'ya yaklaştırma (eklendi)
Kenar menü Figma yapısında (Platform: Genel Bakış, Portföy, Projeler, Finans, Ortaklar; Intelligence: Asistan, Digital Twin, Sürdürülebilirlik, Raporlar, Ayarlar); eski sayfalar alt sekmelerde (`ui/tabs_page.py`, `MainWindow.sub`). Portföy (`ui/portfolio.py`: toplam KPI, OpenStreetMap karolu harita, bina listesi), Finans ve Sürdürülebilirlik portföy düzeyinde gerçek hesap; Asistan kural tabanlı bulgular (+ aylık anomali). Adres: ülke/il/ilçe/açık adres, Photon (OSM) ile otomatik tamamlama (`geocode.py`, `ui/place_input.py`), listeden seçim zorunlu (internet yoksa zorlanmaz); konum `buildings.lat/lon`. Proje takibi (`projects` tablosu, `ui/projects_page.py`) Genel Bakış zaman çizelgesini besler. Ortaklar ve Digital Twin bilinçli olarak "sonraki faz" sayfası (gerçek veri yok). Yazı tipleri gömülü (`assets/fonts`, OFL). Kalan: gerçek EKB ile sınıf kalibrasyonu, kod imzalama, v1.1.0 yayını.

## Yapay zeka asistanı (eklendi)
Asistan > Sohbet tamamen yerel çalışır, dış servise (Claude API dahil) bağlanmaz: `edifice/ai/local.py` niyet sınıflandırıcı (karakter n-gram TF-IDF, `INTENTS` örnek cümleleriyle açılışta eğitilir; alan dışı sorular içerik-kelime örtüşmesiyle elenir), varlık çıkarımı (bütçe, öneri adı, bina adı) ve cevap üreticiden oluşur; veri `edifice/ai/tools.py` Toolbox'ından gelir (gerçek hesap + kaynak kaydı). Üretken dil modeli değildir; bilmediğinde söyler. Geliştirme: yeni soru kalıbı = INTENTS'e örnek cümle eklemek (+ gerekirse `a_<niyet>` cevabı); testler `tests/test_local_ai.py` (her eğitim cümlesi kendi niyetine düşmeli). İsteğe bağlı gelecek: yerel LLM (GGUF) eklemek ayrı karar, boyut ve indirme gerektirir.

Asistan geliştirmesi: anlaşılmayan sorular `ai_unknown` tablosuna düşer; Asistan > Eğitim sekmesinde doğru niyet seçilip "Öğret" denince `ai_examples`'a yazılır ve model yeniden eğitilir (`build_assistant`). Yeni yetenekler: "neden" cevapları, bina/enerji türü/ay karşılaştırması, eylemler (`Memory.actions` -> `MainWindow.run_action`: proje durumu, sayfa aç, senaryo seç, rapor), cevap grafikleri (`Memory.chart` -> `assistant_chat.chart_widget`). Niyet eklemek: `INTENTS` + `a_<niyet>` (+ gerekirse `INTENT_LABELS`).
Kendini eğitme: 👍 soruyu o niyetin örneği yapar, 👎 Eğitim listesine düşürür; anlaşılmayan soruyu kullanıcı yeniden sorup anlaşılırsa ilk soru otomatik öğrenilir (`shares_content` ile aynı konu kontrolü); emin olunmayan sorularda en yakın niyetler düğme olarak sunulur (`Memory.suggest`, `answer_as`). Her öğrenme `accepts()` bozulma korumasından geçer: yeni örnek eklenince tüm yerleşik+öğretilmiş örnekler hâlâ kendi niyetine düşmeli, yoksa reddedilir. Eğitim sekmesinde "Öğrendiklerimi sıfırla" vardır.

## Veri kalitesi ve güvenilirlik (eklendi)
`edifice/quality.py`: her bina için 0-100 "girdi verisi güvenilirliği" (Yüksek/Orta/Düşük) ve nedenleri (eksik aylar, aykırı değer/birim hatası, tarifeden türetilmiş maliyet, makul olmayan EUI/alan/kişi, ekipman yılları, tek yıllık veri). Sağduyu eşikleri dosyanın başında isimli sabitlerdir (resmî standart değil). Yüzeyler: Genel Bakış paneli, Portföy rozeti, Bina Ekle'de düşük kalitede ikinci basışla kayıt, PDF satırı, asistan ("veri kalitesi", özet cevapta uyarı). `edifice/safety.py`: günlük otomatik yedek (en son 7, `~/.edifice/backups`), açılışta bütünlük kontrolü ve yedekten kurtarma, JSON dışa aktarma (Ayarlar), hata günlüğü (`~/.edifice/edifice.log`). Motor sertleştirildi (Health Score bileşenleri 0-100'e kırpılır; gelecekteki kurulum yılı yaş hesabını bozmaz). Testler: tests/test_quality_and_safety.py, test_invariants.py (KPI/finans/optimizasyon/sınıf değişmezleri, optimizer brute-force doğrulaması), test_fuzz_robustness.py (60 bozuk girdi), test_evidence_consistency.py (öneri-kaynak bağı, KAYNAKCA.md güncelliği).

## Hava normalizasyonu (eklendi)
`edifice/weather.py` (Open-Meteo arşiv API'si, günlük ortalama sıcaklık → aylık HDD/CDD; taban 15/22 °C varsayım), `edifice/engine/weather_norm.py` (aylık tüketim = a + b·HDD + c·CDD, b,c ≥ 0; normal yıl = son 10 yıl; R² < 0,3 ise düzeltme yok), `ui/weather_loader.py` (konumdan önbellekli indirme, `weather` tablosu, 0,1° ızgara), Genel Bakış'ta "Hava düzeltmeli tüketim" paneli ve asistan ("hava düzeltmeli tüketim"). Gerekli: bina konumu (adres otomatik tamamlamadan gelir) ve ilk indirmede internet. UYARI: Open-Meteo ücretsiz API'si ticari olmayan kullanım içindir; ticari dağıtımda ücretli plan ya da kendi barındırma gerekir (`weather.BASE_URL`). **İkinci kaynak NOAA GHCN-Daily** (`edifice/noaa.py`, kamuya açık istasyon ölçümü, AWS `noaa-ghcn-pds`): Open-Meteo erişilemezse otomatik yedek; Ayarlar > Hava verisi kaynağı'nda "Yalnız NOAA" seçilirse tek kaynak (ticari kullanım için). En yakın ≤150 km 3 istasyon denenir, en dolu olan alınır; %80'den fazla ölçülmüş aylarda eksik günler ölçeklenir. İstasyon listesi DB klasöründe `noaa-stations.txt` (180 gün). Konumun kaynağı `settings` `weather_src:<lat>,<lon>`; NOAA verisi canlı Open-Meteo gözlemleriyle karıştırılmaz (`merge_recent` atlanır). Anlık hava/tahmin hâlâ Open-Meteo. Testler: tests/test_noaa.py. Testler yapay hava ile bilinen gerçeği geri kazanır (sıcak kış etkisi ayıklanır, gerçek %10 verimlilik kazancı kaybolmaz, zayıf ilişkide düzeltme yapılmaz).

## Toplu içe aktarma (eklendi)
`edifice/bulk_import.py`: fatura dökümü CSV/Excel (geniş ya da uzun biçim; ; , sekme ayırıcı; UTF-8/Windows-1254; 1.234,56 ya da 1,234.56; "Mart 2025", 2025-03, 03/2025, tarih hücreleri) -> `UtilityReading`. Bina menüsünde "Tüketimi içe aktar" önizleme (kayıt sayısı, dönem, uyarılar, veri güvenilirliği önce/sonra) ve onayla birleştirir (aynı tür-yıl-ay değişir); "Örnek CSV indir" biçimi gösterir. Hatalı satırlar atlanıp uyarı olarak listelenir.

## Gerçekleşen tasarruf takibi / M&V (eklendi)
`edifice/engine/mv.py` (IPMVP Option C yaklaşımı): biten projede (Proje takibi'nde "Tamamlandı" + bitiş yılı/ayı) proje öncesi ≥12 ay veriden hava duyarlı baz model (a + b·HDD + c·CDD) kurulur, proje sonrası ≥3 ay için "proje olmasaydı" tüketimi tahmin edilir; fark = ölçülen tasarruf, ±%95 belirsizlik model hatasından (RMSE), katalog beklentisiyle gerçekleşme oranı, baz model kalitesi (CV(RMSE) ≤ %15, NMBE ≤ %5; eşikler varsayım). Yetersiz veri/hava yoksa sonuç üretilmez, nedeni yazılır. Arayüz: Projeler > Proje takibi altında panel; asistan "gerçekleşen tasarruf". `projects` tablosuna `month` sütunu eklendi. Tüketim geçmişi için "Tüketimi içe aktar" ile eski faturalar yüklenir. Testler bilinen %15 tasarrufu hava dalgalansa da geri kazanır. Ayrıca `tests/test_ui_fuzz.py`: sıfır elektrik/gaz/su, ekipmansız, tek yıl vb. bozuk binalarda tüm sayfalar açılır (sıfıra bölme hatası yakalanıp düzeltildi).

## GES, birim fiyat analizi, hedef yolu riski, raporlama paketleri (eklendi)
- **GES** (`solar.py`, `engine/solar_sizing.py`, `ui/solar_page.py`; Finans > Güneş enerjisi): PVGIS (AB JRC) aylık kWh/kWp (30° güney, %14 kayıp, `solar` tablosunda önbellek), aylık dengeli model: eşzamanlılık %85, fazla üretim değersiz, çatı sınırı kat başına alanın %60'ı ve 6 m²/kWp, birim maliyet 25.000 ₺/kWp, HEPSİ varsayım (evidence.py'de işaretli). NPV'yi en yükseğe çıkaran boyut taranır. Asistan: "GES".
- **Birim fiyat analizi** (`engine/pricing.py`, Finans > Birim fiyat analizi): etkin ₺/kWh medyandan %15'ten fazla sapan aylar "incele"; nedeni söylemez (fatura kalemi yok); tutarlar tarifeden türetilmişse analiz yapılmaz. NOT: gerçek tarife optimizasyonu (tarife grubu seçimi, güç/reaktif) saatlik ve demand verisi gerektirir, henüz yok.
- **Hedef yolu riski** (Sürdürülebilirlik): binanın karbon yoğunluğu, KENDİ hedef yolunuzla (yıl+%) ve planlı projelerle kıyaslanıp "yol aşım yılı" verilir; resmî CRREM yolu DEĞİL (CRREM verisi alınmadı), şebeke karbonunun düşeceği varsayılmaz.
- **Raporlama paketleri** (`reports_xlsx.py`, Raporlar > Rapor): ESG veri paketi (Kapsam 1-2, enerji, su, aylık, yöntem/kaynak, veri kalitesi), EKB hazırlık sayfası (uzman için veri, resmî belge değil), portföy özeti. Resmî TSRS/CSRD/GRESB beyanı değildir.

## Canlı iklim (eklendi)
`weather.py` (forecast_url/parse_forecast/describe/merge_recent), `ui/climate_page.py` (ClimateLoader + İklim sekmesi: Genel Bakış > İklim), `engine/outlook.py`. Open-Meteo forecast API: anlık durum + 7 gün geçmiş + 7 gün tahmin; uygulama açıkken 30 dakikada bir ve bina değişince yenilenir; başarılı çekim `climate_live` tablosuna, geçmiş günler `weather_daily` tablosuna birikir (arşiv ≈7 gün geriden geldiği için normalizasyonda `merge_recent` ile son günler tamamlanır). Üst çubukta anlık sıcaklık çipi. Enerji öngörüsü: aylık hava modeli (a + b·HDD + c·CDD) günlüğe indirilip tahmin sıcaklıklarına uygulanır, aynı ayın normal haftasıyla kıyaslanır (yaklaşık; hafta sonu/tatil bilinmez). Asistan: "bugün hava nasıl", "bu hafta tüketim ne olur" (`climate`); "hava düzeltmeli tüketim" ise normalizasyon (`weather`). Aynı Open-Meteo ticari kullanım uyarısı geçerli.

## CRREM yolları (eklendi) — LİSANS UYARISI
`edifice/crrem.py` + `engine/stranding.py` + `ui/crrem_panel.py` (Sürdürülebilirlik): kullanıcı crrem.org'dan resmî «CRREM Global Pathways» Excel'ini kendi indirir, uygulamada içe aktarır (`crrem_pathways`, `crrem_grid` tabloları, yalnız kullanıcının yerel DB'sinde). CRREM kullanım koşulları ticari yazılıma gömmeyi/yeniden dağıtımı License Partner anlaşması olmadan yasaklar ve "CRREM-aligned" etiketini ticari üründe yasaklar: bu yüzden REPODA/UYGULAMADA CRREM VERİSİ YOKTUR ve olmamalıdır (indirilen dosyayı commit etmeyin); ürün metinlerinde "CRREM uyumlu" demeyin. Türkiye CRREM'de yok → vekil ülke kullanıcı seçer, arayüz uyarır. Ayrıştırıcı gerçek V2.01 ile sınandı; V2.04/2.05 biçimi doğrulanamadı. Durum özeti: docs/RESMI_VERI_DURUMU.md.

## v1.2.0 sağlamlaştırma turu (eklendi)
Statik analiz (pyflakes; kullanılmayan importlar temizlendi), eski veritabanı göçü testi (`test_resilience.py`: v1.0 şeması açılır, eksik sütun/tablolar eklenir), ağ yokken yükleyiciler (hava/iklim/GES/adres) takılmadan hata durumuna düşer, sohbet iş parçacığı sayfa yok edilse de bitene kadar canlı tutulur (`_LIVE_WORKERS`), tam tur testi (`test_tour.py`: her sayfa/sekme dolu önbelleklerle açılır, yuva hataları sys.excepthook ile yakalanır), Ayarlar'da "Hakkında ve atıflar" (OSM, Open-Meteo CC BY, PVGIS, CRREM, yazı tipleri), README yeniden yazıldı, 30 binada pencere kurulumu ≈1 sn. Durum raporu PDF'i: `python tools/make_status_pdf.py`.

## Fatura okuma, teşvik bulucu, yük analizi, kayıt sayfaları, CRREM kolaylıkları (eklendi)
- **Fatura okuma** (`edifice/invoice.py`): PDF metin katmanı (pypdf) ya da OCR (pytesseract + Tesseract; taranmış PDF için pypdfium2) -> tür/dönem/tüketim/tutar. Bina menüsü > "Faturadan oku". Her dosya için okunan değer ve uyarı gösterilir, kullanıcı onaylar. Doğalgaz yalnız Sm³ verirse 10,64 kWh/Sm³ (EPDK üst ısıl değer referansı) ile çevrilir, uyarı verir. OCR kurulu değilse nedeni söyler.
- **Teşvik bulucu** (`engine/incentives.py`, `ui/incentives_page.py`, Finans > Teşvik bulucu): katalogdaki programların HİÇBİRİ doğrulanmış değildir (`level="doğrulanmadı"`, kaynak bağlantılı). Varsayılan oran YOKTUR; yalnız kullanıcının girdiği hibe oranı CAPEX'ten düşülür (`Project.finance_with_grants`). Krediler/çerçeve düzenlemeler CAPEX'i düşürmez. Lisanssız GES programında saatlik mahsuplaşma uyarısı var (GES modeli aylık dengeli). Yeni program eklerken kaynak ve durumu yaz, oran girme.
- **Yük analizi** (`engine/loadprofile.py`, `ui/load_page.py`, Finans > Yük profili ve tarife): akıllı sayaç CSV'si (15 dk/30 dk/saatlik, kWh ya da kW) -> pik, temel yük, yük faktörü, gece+hafta sonu payı, bulgular, çok zamanlı tarife karşılaştırması. T1/T2/T3 saat dilimleri ve fiyat ORANLARI (1,0/1,5/0,6) varsayımdır, arayüzden değiştirilir. Talep (kW) bedeli ve reaktif modellenmedi. Veri `interval_data` tablosunda.
- **Kayıt sayfaları**: Ortaklar, Sertifikalar (Sürdürülebilirlik sekmesi), Finansman karması (pasta grafik), Rapor geçmişi (`report_log`), proje harcaması (`projects.spent`). Genel mekanizma `Store.RECORDS` beyaz listesi + `ui/records.py`. Gantt (bitiş tarihli) ve Digital Twin hâlâ yok.
- **CRREM**: esnek sayfa/sütun tanıma, içe aktarma özeti, vekil ülke ipucu, İndirilenler'de otomatik bulma, sürükle-bırak. Veri hâlâ gömülü DEĞİL.

## Akıcılık ve kullanım kolaylığı (eklendi)
- **Hareket**: süreler `widgets.py` başındaki `MOTION_*` tokenlarında (sayfa geçişi 200 ms, gösterge 260 ms, sayaç 650 ms, grafik 850 ms). Giriş animasyonları `first_show()` ile yalnız ilk gösterimde oynar; sekmeler arasında gidip gelince tekrar oynamaz. Yeni animasyonlu widget yazarken aynı kuralı kullan.
- **Kaydırma**: sayfalar `SmoothScrollArea` (fare tekerleği yumuşak, trackpad'e dokunulmaz). `WheelGuard` (uygulama başına tek filtre): odakta olmayan sayı kutusu/açılır liste/kaydırıcı tekerlekle değişmez, sayfa kayar.
- **Gezinme**: bina değiştirmek/düzenlemek/içe aktarmak kullanıcıyı bulunduğu sayfa ve sekmede tutar (`set_project(select=None)`); portföyden/uyarıdan bina açmak Genel Bakış'a gider. Üst çubukta "Sayfa / Sekme" konumu, geri/ileri geçmişi.
- **Komut paleti** (`ui/palette.py`, Ctrl/⌘+K ve üst çubukta "Hızlı git"): sayfa, sekme, bina ve eylemler; Türkçe karakterden bağımsız arama (`norm`), eş anlamlılar `main_window.KEYWORDS`. Yeni sayfa/eylem eklerken `MainWindow.commands()`'a ve gerekirse `KEYWORDS`'e ekle.
- **Kısayollar**: Ctrl+1…0 sayfalar, Ctrl+K, Ctrl+F, Ctrl+N, Ctrl+E, Ctrl+B, Ctrl+I, Ctrl+P, Ctrl+PgUp/PgDown sekme, Alt+←/→ geri/ileri, F1 liste (`palette.SHORTCUTS`). macOS'ta Ctrl = ⌘ olarak gösterilir.
- **Geri bildirim**: `MainWindow.notify()` alt köşede kısa bildirim (isteğe bağlı eylem düğmesi: "Klasörü aç"); uzun işlerde `busy()` bekleme imleci. Silme onayı "Sil / Vazgeç" (varsayılan Vazgeç).
- **Oturum hafızası**: son bina, sayfa, sekme ve pencere boyutu `QSettings("EDIFICE","EDIFICE")`; yalnız `main.py` `restore_session()` çağırır (testler kullanıcı ayarına dokunmaz). Qt'nin kendi düğmeleri `qtbase_tr` çevirisiyle Türkçe.
- Testler: `tests/test_ux_flow.py`.

## Standart açık analizi ve fizik tabanlı çekirdek (eklendi, 2026-12)
- **Açık analizi**: `edifice/calc_registry.py` (STANDARDS: 15 standart/mevzuat Kullanılıyor/Kısmi/Eksik; TOOLS: EnergyPlus, OpenStudio, PVGIS, MGM, SciPy, Pyomo, pymoo, scikit-learn kararı; CALCULATIONS: her hesabın formülü, standardı, veri kaynağı, modülü). `docs/STANDART_ANALIZI.md` buradan `python tools/make_docs.py` ile üretilir (test güncelliği kontrol eder). Uygulamada Raporlar > Kaynaklar ve Yöntem. Kural: ücretli standart metinleri okunmadı; madde numarası/eşik ancak kaynak okunduysa yazılır, yoksa "doğrulanmadı".
- **Fizik modeli** (`engine/envelope.py`, Projeler > Fizik modeli, `envelope` tablosu JSON): EN ISO 6946 ilkesiyle U = 1/(R_si+Σd/λ+R_se), H = ΣUA + ΔU_tb·A + 0,336·n·V, aylık Q = H·HDD·24/1000, E = Q/η (DERECE-GÜN yaklaşımı; TS 825 / 52016-1 DEĞİL). Ölçülen gazla kalibrasyon (oran, CV(RMSE), NMBE); ters model H_etkin = b·η·1000/24. Önlemler (yalıtım, pencere, sızdırmazlık, kazan) fizikten birleşik hesaplanır, tasarruf = ölçülen gaz × göreli azalma. Hedef U, λ, bedeller KULLANICI girer: TS 825 sınır değerleri doğrulanmadığı için varsayılan yok.
- **Finans**: `finance.global_cost` (AB 244/2012 Ek I yapısı: yenileme + doğrusal kalıntı değer). **Çok amaçlı**: `optimizer.pareto_packages`/`weighted_best` (NPV, enerji, karbon, su; Projeler > Optimizasyon). Su önlemi katalogda yok (TS EN 16941 açığı).
- **Hata ve köken**: `engine/stats.py` (CV(RMSE), NMBE n−p, MAPE, FSU — G14 formülleri doğrulanmadı), `mv.py` FSU alanı, `provenance.py` (Ölçülen/Tahmini/Eksik; Kaynaklar ve Yöntem'de bina bazında).
- **Eğitim/Doğrulama/Test** (`dataset_split.py`): bina düzeyinde SHA-256 deterministik, katmanlı ayrım; yeni bina eski atamaları değiştirmez; `MedianEUIBaseline` referans modeli. ODTÜ/İTÜ verisi gelince bu akışla değerlendirilir (veri gizli, repoya konmaz).
- **Doğrulama turu (2026-12-14)**: Doğalgaz CO2 faktörü 0,202 → 0,182 kg/kWh: Türkiye faturası kWh'yi ÜST ısıl değere göre verir (EPDK tebliği, 10,64 kWh/Sm³), IPCC faktörü alt ısıl değer bazlı, AID ≈ 0,9·ÜID (IPCC Cilt 2 1.4.1.2). Kayıtlı 0,202 bir kez 0,182'ye taşınır (`Store._migrate_gas_ef_gcv`), kullanıcı değerine dokunulmaz. Fatura Sm³→kWh 9,4 → 10,64. Fizik kalibrasyonu aylık NMBE ±%5 / CV(RMSE) < %15 (ASHRAE Fundamentals aktarımı). AB 244/2012: kamu/konut 30 yıl, ticari 20 yıl (uygulamada tek ayar; karar bekliyor).
- **Su geri kazanımı** (`engine/water.py`, Projeler > Su geri kazanımı, girdiler `envelope` JSON'unda `water` anahtarı): ÇŞİDB kılavuzu Y = A·h·e·η, depo ≥ %6·Y, gri su depo ≥ ½ günlük klozet; PAİY 57/A(5) zorunluluk kontrolü. e, η, yağış kullanıcı girer.
- **Hızlı kurulum (basitlik, 2026-12-14)**: Ali uygulamanın basit kalmasını istiyor. Fizik modeli 5 soruyla (`envelope.QUESTIONS`: duvar/çatı yalıtımı, pencere, ısıtma sistemi, pencere oranı) çalışır; alanlar brüt alan + kat sayısından (kare plan, 3 m), "Yok/Bilmiyorum" bileşenler ve hava değişimi faturadan (ters model H_etkin) ölçeklenir (`quick_envelope`, katsayı 0,3-3 sınırlı). Tipik değerler evidence.py "Hızlı kurulum" satırlarında (Altun vd. 2020 + varsayım). Ayrıntılı form "Gelişmiş girdiler" altında gizli. Su sekmesi bina bilgisinden ön dolar (`water.quick_defaults`), yalnız yıllık yağış istenir. Yeni girdi eklerken önce otomatik türetmeyi düşün.
- Testler: `tests/test_physics_and_standards.py`, `tests/test_physics_ui.py`.

## Kurum sayaç tabloları ve gerçek veri kontrolleri (eklendi, 2026-12-15)
- **Toplu içe aktarma** (`edifice/meter_import.py`, `ui/meter_dialog.py`; Bina Ekle > "Kurum sayaç tabloları" ya da bina menüsü/komut paleti "Sayaç tablolarından çok bina ekle"): birden çok Excel; sayfa sayfa biçim tanınır: sayaç × ay (ad satırı + "tutar"/"tüketim m³" etiketli satırlar), gün × ay endeks (ilk sütunda 1-31; aynı satırda birden çok ay bloğu, "Bakım" günleri, MAD ile aykırı gün), dönem satırı (Yıl/Ay + "Elektrik | miktar" çiftleri, Lokasyon/Tesis), okuma dönemi (ilk/son okuma/tüketim/tutar, dönem tarihleri başlıkta ya da dosya adında; günlere bölünüp aylara dağıtılır, dosyalar arası okuma zinciri kontrolü). Doğalgaz m³ → 10,64 kWh/Sm³. Fuel oil/motorin/benzin okunmaz, söylenir. Aynı ad+tür seriler dosyalar arasında birleşir (`clean_name` yılı ve "yılı/tüketimi"yi atar). Önizlemede her seri yeni binaya (ad, kullanım, alan, kat) ya da mevcut binaya bağlanır; aynı bina adı = tek bina, aynı ay/tür toplanır. Tam yıl yoksa boş aylar 0 sayılabilir (kalite yine boş ay der). Tutar yoksa tarifeden tahmin.
- **Kalite**: kış ayında çok düşük gaz (`HEATING_LOW`), ay birim fiyatı yılın medyanından 3 kat sapması (miktar/tutar hatası), elektrik verisi yoksa `rating()["partial"]` ve Genel Bakış'ta sınıf yanında "*".
- Kurum verileri GİZLİDİR: testler yapay dosyalarla yazılır; gerçek dosya adı, sayaç adı, tarih ya da rakam repoya girmez.
- **İşletme katsayısı** (`envelope.usage_factor`, hızlı kurulumda 6. soru "Bina nasıl ısıtılıyor?"; cevap yoksa kullanım tipinden `SCHEDULE_BY_USE`): sürekli 1 / mesai 0,75 / kısmi 0,5 (VARSAYIM, evidence.py). Teslim edilen yakıt × katsayı. Faturayla kalibrasyonda bilinmeyen bileşen ölçeği alt sınıra (0,3) dayanırsa kalan fark işletme katsayısına yazılır (alt sınır 0,15) ve not bunu söyler; önceden model bu binalarda faturanın çok üstünde kalıyordu. Önlemlerin göreli etkisi değişmez.
- **Model doğrulama** (`edifice/model_check.py`, `ui/validation_page.py`; Raporlar > Model doğrulama): (1) zaman içinde: hava modeli ilk yıllarla kurulur, sondan bir önceki yıl doğrulama, son yıl test (her yıl ≥10 ay tüketim + hava); CV(RMSE)/NMBE ve mv.py eşikleri; not, hava dışı değişimi (yük artışı, tasarruf) söyler. (2) binalar arası: birini-dışarıda-bırak, portföyün kendi kullanım tipi medyanı vs genel kıyas değeri (MAPE). Dönem satırı biçiminde yalnız başlığı miktar/birim olan sütunlar okunur (yan tablolardaki katsayılar karışmasın).

## Bağımsız sınama (eklendi, 2026-12-15)
`tests/test_independent_check.py`: motor sonuçları motor kodu kullanılmadan başka yoldan yeniden hesaplanır (NPV kapalı form, IRR polinom kökü, geri ödeme, küresel maliyet elle, U/H elle, derece-gün analitik, kaba kuvvet NNLS, pandas KPI/hata ölçütleri, NormalDist yüzdelik, sınıf sınırları, M&V bilinen tasarruf). Bulunan ve düzeltilen: `weather_norm._fit` iki eğim birden negatifken ikisini atıyordu (tam NNLS değildi), `normal_year` 10 yerine 11 yıl ortalıyordu, M&V serbestlik derecesi atılan parametreleri saymıyordu.

## Belirsizlik, basamak tespiti, ad eşleştirme (eklendi, 2026-12-15)
- **Monte Carlo** (`engine/montecarlo.py`, Senaryo > Finans paneli "Belirsizlik analizi", PDF satırı): her önlemin tasarruf aralığı (üçgen, bağımsız), CAPEX ×0,85–1,30, iskonto ±2 puan, fiyat artışı 0–2×, tasarruf kaybı birlikte 4000 kez örneklenir → kârlı olma olasılığı P(NPV>0), P10/P50/P90 NPV ve geri ödeme, tornado (girdi P10/P90'dayken NPV). Çekirdek `finance.analyze` ile birebir (test). Tohum paket kodlarından: aynı paket aynı sonuç. Dağılımlar VARSAYIM (evidence.py).
- **Basamak tespiti** (`engine/changepoint.py`, `model_check.temporal` notu): a + b·HDD + c·CDD + Σ basamak; ileri seçimle en çok 3 basamak, F ≥ 12 ve |%| ≥ 5 (varsayım). Neden söylemez.
- **Ad eşleştirme** (`name_aliases` tablosu, `meter_import.name_key/suggest_building`): sayaç tablosu içe aktarılınca seri adı → bina eşleştirmesi saklanır; sonraki içe aktarmada hatırlanan eşleştirme, yoksa dolgu sözcüksüz ad eşitliği (tek aday varsa) önerilir. Ayarlar > Bina adı eşleştirmeleri'nden silinir. Bina silinince eşleştirmesi de gider.
- **Toplu doğrulama** (`edifice/validation_batch.py`: run → BatchReport, summary_text, write_xlsx): tüm binalarda veri kalitesi + model_check.temporal (eğitim/doğrulama/test) + portfolio_loo; enerji türü başına geçme oranı, medyan/P90 CV(RMSE), medyan |NMBE|, basamaklı bina sayısı. CLI: `python tools/validate_dataset.py [--db yol] [--out rapor.xlsx]`; DB geçici kopyadan okunur (asıl dosyaya yazmaz), hava yalnız önbellekten; rapor gizli veridir, repoya konmaz. `docs/ITU_VERI_TALEBI.md`: kurumdan istenecek veri listesi.
- **Kilitli tahmin takibi** (`engine/forecast_track.py`, `forecasts` tablosu, Raporlar > Model doğrulama "İleriye dönük"): hava verisi yüklenince (MainWindow._on_weather) son okunan aydan sonraki 3 ayın tahmini (son 24 ay hava modeli, normal yıl havası, ±1,96σ) yazılır ve asla güncellenmez; fatura gelince hata, %95 aralık isabeti ve ayın gerçek havasıyla aynı modelin tahmini gösterilir. R² < 0,3 ya da < 12 ay ise tahmin yok.

## Ölçülen kazan verimi (eklendi, 2026-12-15)
Fizik modeli sekmesinde "Ölçülen kazan (yanma) verimi" (`envelope` JSON `eta_measured`, 0,3-1,2). Girilirse o binanın Kazan değişimi önerisi katalog yerine ölçümden hesaplanır (`envelope.boiler_saving_measured`: mevsimsel verim = yanma verimi − 0/5/10 puan, yeni kazan 0,886; tasarruf = 1 − η_eski/η_yeni, düzey "ikincil"). Bina özelinde geçersiz kılma `db._opportunities_for`; Ayarlar'daki katalog `load_opportunities()` ile global kalır. Testler: tests/test_boiler_measured.py.

## BDG2 ile ayarlanan sabitler (eklendi, 2026-12-15)
BDG2 (1.400+ gerçek bina, görülmemiş yıl) sınamasıyla: `rating.LOG_SIGMA` 0,35 → 0,55 (yüzdelik ifadeleri aşırı uçtu); HDD/CDD tabanı 15/22 °C korundu (değişken denge noktası görülmemiş yılda iyileşme getirmedi, evidence "ikincil"); `engine/error_bands.py` yıllık toplamın %80 hata bandı (elektrik kullanıma göre ±%5,5-8, gaz ±%17, basamak varsa ±%21-22), Genel Bakış "Hava düzeltmeli tüketim" tablosunda "Belirsizlik" sütunu; `changepoint.F_MIN_BY_UTILITY` (elektrik 16, gaz 20; yanlış alarm ≈%5/%7), `detect_steps(..., f_min=)`, gaz basamak notu "düşük güvenli". Testler: tests/test_error_bands.py.
