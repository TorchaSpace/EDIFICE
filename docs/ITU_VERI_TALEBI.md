# Veri talep listesi (kurum binaları, doğrulama için)

Amaç: EDIFI'CE'nin tahminlerini gerçek binalarda sınamak (aylık sapma: CV(RMSE), NMBE) ve öneri tasarruf aralıklarını
daraltmak. Liste öncelik sırasındadır; ilk iki madde olmadan doğrulama yapılamaz, gerisi sapmayı azaltır.
Veriler yalnız yerel bilgisayarda işlenir, depoya (GitHub) konmaz; rapora bina adları yerine kod da yazılabilir.

## 1. Zorunlu

| # | Veri | Biçim | Neden |
|---|------|-------|-------|
| 1 | Aylık elektrik tüketimi (kWh), **en az 3 yıl** (tercihen 5) | Excel/CSV, sayaç tablosu ya da fatura dökümü | Zaman içinde sınama: eğitim, doğrulama ve hiç görülmemiş test yılı ayrımı için ≥ 3 yıl gerekir |
| 2 | Aylık doğalgaz tüketimi (kWh ya da Sm³; Sm³ ise belirtin), aynı dönem | Aynı | Isıtma modeli ve hava düzeltmesi gazla sınanır |
| 3 | Her sayacın hangi binaya/binalara ait olduğu | Tablo: sayaç → bina | Ortak sayaçlar yanlış eşleşirse sapma veri hatasından gelir |
| 4 | Bina brüt kapalı alanı (m²) ve kullanım tipi | Tablo | EUI (kWh/m²) ve binalar arası kıyas |
| 5 | Bina konumu (adres ya da koordinat) | Tablo | Hava verisi (derece-gün) konumdan çekilir |

## 2. Sapmayı en çok azaltanlar

| # | Veri | Neden |
|---|------|-------|
| 6 | Dönem içindeki **değişiklikler ve tarihleri**: yeni bina/kanat, kullanım değişikliği, sayaç değişimi, kapanma (ör. pandemi dönemi) | Model "hava dışı kalıcı değişim" bulduğunda nedenini ayırmak için; yoksa gerçek değişim model hatası gibi görünür |
| 7 | Yapılmış **yenileme projeleri** (ne, ne zaman bitti, maliyet) | Gerçekleşen tasarrufu (M&V) ölçmek ve katalogdaki tasarruf aralıklarını gerçek sonuçla daraltmak; şu an en büyük belirsizlik (±%43-62) burada |
| 8 | Varsa **Enerji Kimlik Belgesi** (EKB): sınıf, Ep, birincil enerji, alan | Enerji sınıfı tahminini kalibre etmenin tek yolu |
| 9 | Isıtma sistemi (kazan tipi, yaşı, merkezi/bölgesel), soğutma (chiller/split) | Fizik modeli ve öneri uygunluğu |
| 10 | Fatura tutarları (₺) ya da tarife grubu | Birim fiyat analizi ve finans; yoksa tarife varsayımı kullanılır |

## 3. Varsa faydalı

| # | Veri | Neden |
|---|------|-------|
| 11 | Akıllı sayaç (15 dk / saatlik) elektrik verisi, en az 1 ay | Yük profili, gece/hafta sonu yükü, tarife karşılaştırması |
| 12 | Kat sayısı, yapım yılı, kullanıcı sayısı, çalışma saatleri | Veri kalitesi kontrolleri ve işletme katsayısı |
| 13 | Su tüketimi (m³), aylık | Su KPI'ları ve yağmur/gri su hesabı |
| 14 | Çatı alanı ve gölgelenme durumu | GES boyutlandırma |

## Teslim sonrası akış

1. Uygulamada **+ Bina Ekle > Kurum sayaç tabloları** ile içe aktar (sayaç-bina eşleştirmesi onaylanır).
2. Binalar bir kez açılır; hava verisi konumdan indirilip önbelleğe alınır.
3. `python tools/validate_dataset.py --out dogrulama_raporu.xlsx` → bina bazında sapma tablosu, geçen/kalan binalar,
   binalar arası tahmin hatası. Rapor gizli veri içerir; depoya konmaz.
