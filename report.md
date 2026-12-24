# Gerçek Zamanlı Büyük Veri Tabanlı Adaptif Trafik Sinyal Kontrol Sistemi

## Özet

Bağdat Caddesi'nde üç bağlantılı sinyalize kavşak üzerinde, farklı talep ve kapasite koşullarında beş kontrol algoritması karşılaştırılmıştır. Yol ağı OpenStreetMap verisinden SUMO ağına dönüştürülmüş, trafik talebi üç senaryo için sentetik olarak üretilmiştir. SUMO, Kafka, Spark Structured Streaming, karar servisi, ClickHouse ve Grafana bileşenleri bir kapalı çevrim veri işleme mimarisinde birleştirilmiştir. Yerel simülasyon değerlendirmesinde 45 eşleştirilmiş koşu tamamlanmıştır. Üç senaryoda da MAPPO en düşük ortalama bekleme süresini verirken eşik tabanlı kontrolün yoğunluk senaryosundaki ortalama bekleme süresi sabit zamanlı kontrolden %8,55 daha yüksektir.

## 1. Problem tanımı

Sabit süreli trafik sinyal planları, trafik yoğunluğunda meydana gelen değişimlere göre sürelerini uyarlamaz. Bu çalışmanın amacı üç bağlantılı kavşağın araç akışını gözlemlemek, kısa zaman pencerelerinde göstergeler hesaplamak, uygun sinyal planını seçmek ve kapalı çevrim kontrolün trafik performansına etkisini incelemektir.

## 2. Veri kümesi ve senaryolar

İstanbul'un Kadıköy ilçesindeki Bağdat Caddesi üzerinde yer alan K1 Kazım Özalp Sokağı, K2 Noter Sokağı ve K3 Abdül Kadir Noyan Sokağı kavşakları kullanılmıştır. Harita OpenStreetMap'ten alınmıştır. SUMO ağında 55 normal yol kenarı ve üç adet dört fazlı sabit süreli sinyal mantığı bulunmaktadır. Ana güzergâh yaklaşık 1,13 km uzunluğunda olup üç kavşağı sırasıyla geçmektedir.

| Senaryo | Talep ve yol koşulları |
| --- | --- |
| S1 | Ana yol 900 araç/saat, üç yan girişin her biri 180 araç/saat hedef talebe sahiptir. |
| S2 | S1'e göre ana yol talebi simülasyonun 300–1200. saniyelerinde 2,5 katına çıkarılır. |
| S3 | S1 ile aynı araç talebi kullanılır. 300–1200. saniyelerinde K1–K2 arasındaki bir şerit binek araçlarına kapatılır. |

Sentetik trafik akışıyla gerçek trafik sayımları arasındaki temsil farkı değerlendirmenin bir sınırlılığıdır. Yol geometrisi gerçek olmakla birlikte sonuçlar kullanılan sentetik taleplere koşulludur.

## 3. Yazılım mimarisi

![Kafka ve TraCI geri besleme döngüsü](results/architecture.png)

```mermaid
flowchart LR
    O[OpenStreetMap] --> S[SUMO ve TraCI]
    S --> P[Python Kafka Üreticisi]
    P --> K[Kafka ham trafik]
    K --> A[Spark Structured Streaming]
    A --> M[Kafka metrikler]
    A --> H[(ClickHouse)]
    M --> D[Karar servisi]
    D --> E[Kafka kontrol komutları]
    E --> P
    P --> S
    P --> H
    H --> G[Grafana]
```

SUMO her simülasyon saniyesinde araç verilerini ve kavşak göstergelerini üretir. Python üreticisi, 30 saniyelik örnek bloklarını Kafka ile Spark'a iletir. Spark kavşak bazında ortalama kuyruk, bekleme, hız ve doluluk hesaplar. Karar servisi gözlemlerden sinyal planı seçer ve Kafka üzerinden üreticiye iletir. Üretici planı bir sonraki doğal yeşil fazda TraCI ile uygular. ClickHouse metrik, karar, uygulama ve sonuç kayıtlarını saklar. Grafana bu kayıtları zaman serisi ve tablo panellerinde gösterir.

## 4. Kontrol yöntemleri

Proje dokümanındaki ana değerlendirme sabit zamanlı ve eşik tabanlı yöntemlerle yapılmıştır. Öğrenme yöntemleri ek karşılaştırma olarak ayrı değerlendirilir.

Temel sinyal planında her iki yönün yeşil fazı 42, sarı fazları 3 saniyedir. Ana yol öncelikli planda ana yol yeşili 60, yan yol yeşili 24 saniyedir. Yan yol öncelikli planda bu değerler ters çevrilir. Üç plan da 90 saniyelik çevrimi ve sarı fazları korur.

**Sabit zamanlı kontrol.** Dengeli planın faz süreleri koşu boyunca korunur.

**Eşik tabanlı kontrol.** Ana ve yan yol ortalama kuyruk farkının mutlak değeri 12 araca ulaştığında yoğun yön öncelik kazanır. Farkın mutlak değeri 5 araç veya altına indiğinde dengeli plana dönülür. Ara bölgede geçerli plan korunur. İki ardışık pencere koşulu ve 90 saniyelik minimum değişiklik aralığı kullanılır. Bu histerezis geçici dalgalanmalardan kaynaklanan plan değişimlerini azaltmayı amaçlar.

**MADQN.** Her kavşak, kendi dokuz bileşenli gözlem vektörü ile üç ayrık plandan birini seçen bağımsız DQN ağına sahiptir. Deneyimli geçişler tekrar belleğinden örneklenir, hedef ağlar düzenli olarak yenilenir. Yerel ödül, kuyruk ve bekleme maliyetinin negatif toplamıdır. [Mnih vd., 2015](https://www.nature.com/articles/nature14236).

**QMIX.** Yerel Q ağları, merkezi durumdan üretilen negatif olmayan ağırlıklara sahip bir karıştırma ağı üzerinden ortak Q değerini öğrenir. Eğitimde ortak ödül kullanılır. Çalıştırmada her kavşak kendi Q değerlerine göre seçim yapar. [Rashid vd., 2018](https://proceedings.mlr.press/v80/rashid18a.html).

**MAPPO.** Üç ayrı aktör yerel gözlemlerden ayrık eylem dağılımları üretir. Eğitimde birleşik gözlemlere erişen merkezi değer ağı, GAE ve kırpılmış PPO amacı kullanılır. [Yu vd., 2022](https://arxiv.org/abs/2103.01955).

Öğrenme yöntemleri için her algoritma 12 eğitim koşusu yürütmüştür. Eğitim tohumları 1000 ile 1011 arasındadır. Her senaryo eğitime dört kez dâhil edilmiştir. Değerlendirmede öğrenme kapalı ve eğitilmiş ağırlıklar sabittir.

## 5. Deneysel tasarım ve ölçümler

Her algoritma üç senaryoda 42, 43 ve 44 tohumlarıyla çalıştırılmıştır. Aynı senaryo ve tohumda rota dosyası, yol ağı, başlangıç koşulları ve 1800 saniye talep + 300 saniye boşaltma süresi eşittir. Toplam 45 ölçüm koşusu gerçekleştirilmiştir.

Bekleme, seyahat ve duruş ölçümleri tamamlanmış araçların SUMO tripinfo kayıtlarından alınmıştır. Ortalama kuyruk üç kavşağın saniyelik duran araç sayılarının ortalamasıdır. Ortalama hız tamamlanan araçların toplam rota uzunluğunun toplam seyahat zamanına bölümüdür. Throughput, varan araç sayısının simülasyon saatine oranıdır. CO₂ toplam salım kütlesi kilogram cinsinden raporlanmıştır. Sabit zamanlı deneye göre bekleme ve kuyruk iyileşmesi (referans − yöntem) / referans × 100 olarak hesaplanmıştır.

## 6. Yerel deney sonuçları

Tabloda her grup için üç tekrarın aritmetik ortalaması gösterilmektedir. Standart sapmalar ve her koşunun detayları [comparison.csv](results/comparison.csv) ile [runs.csv](results/runs.csv) dosyalarında bulunmaktadır.

| Senaryo | Algoritma | Bekleme (s) | Kuyruk (araç) | Seyahat (s) | Hız (m/s) | Duruş/araç | CO₂ (kg) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| S1 | Fixed | 39,42 | 4,34 | 142,56 | 7,71 | 1,94 | 272,33 |
| S1 | Threshold | 39,42 | 4,34 | 142,56 | 7,71 | 1,94 | 272,33 |
| S1 | MADQN | 23,92 | 2,66 | 120,89 | 9,12 | 1,19 | 226,24 |
| S1 | QMIX | 26,51 | 2,93 | 123,66 | 8,91 | 1,16 | 231,33 |
| S1 | MAPPO | 15,36 | 1,68 | 109,54 | 10,04 | 0,88 | 201,86 |
| S2 | Fixed | 49,03 | 7,30 | 160,98 | 7,01 | 2,34 | 449,81 |
| S2 | Threshold | 53,22 | 7,38 | 164,21 | 6,88 | 2,26 | 458,35 |
| S2 | MADQN | 28,76 | 4,20 | 132,19 | 8,54 | 1,41 | 363,81 |
| S2 | QMIX | 42,93 | 6,74 | 150,89 | 7,56 | 1,70 | 416,85 |
| S2 | MAPPO | 16,26 | 2,66 | 116,27 | 9,70 | 0,97 | 315,77 |
| S3 | Fixed | 38,70 | 4,28 | 142,89 | 7,70 | 1,98 | 273,88 |
| S3 | Threshold | 38,70 | 4,28 | 142,89 | 7,70 | 1,98 | 273,88 |
| S3 | MADQN | 22,89 | 2,55 | 120,50 | 9,13 | 1,21 | 226,29 |
| S3 | QMIX | 27,53 | 3,03 | 125,20 | 8,80 | 1,17 | 234,79 |
| S3 | MAPPO | 15,57 | 1,70 | 110,11 | 9,99 | 0,86 | 203,42 |

Tüm algoritmaların ortalama throughput değerleri S1 ve S3'te 1224,00 araç/saat, S2'de 1802,86 araç/saattir. 45 koşuda planlanan araçların tamamı varışa ulaşmış ve sıfır teleport olayı kaydedilmiştir.

![Bekleme süresi](results/wait.png)

![Kuyruk uzunluğu](results/queue.png)

![Seyahat süresi](results/travel_time.png)

![CO₂ emisyonu](results/co2_kg.png)

Diğer grafikler [hız](results/speed.png), [duruş](results/stops.png) ve [throughput](results/throughput.png) dosyalarındadır.

| Algoritma | S1 bekleme iyileşmesi | S2 bekleme iyileşmesi | S3 bekleme iyileşmesi |
| --- | ---: | ---: | ---: |
| Threshold | %0,00 | −%8,55 | %0,00 |
| MADQN | %39,31 | %41,33 | %40,86 |
| QMIX | %32,74 | %12,43 | %28,87 |
| MAPPO | %61,03 | %66,83 | %59,77 |

## 7. Canlı sistem performansı

İlk kısa S2 testinde 600 saniye araç girişi ve 300 saniye boşaltma süresi kullandık. Eşik yöntemiyle 350 aracın tamamı yolculuğunu tamamladı. İlk pencerenin komut gecikmesi 25,26 saniyeydi. Bu kısa koşu aşağıdaki karşılaştırmaya dahil edilmedi. [Demo kaydı](results/windows_validation.json)

### 7.1. Deney düzeni

Yerel karşılaştırmadaki sabit ve eşik tabanlı koşuları aynı rota, süre ve tohumlarla canlı veri hattında tekrarladık. Her senaryo için üç tohum ve iki yöntem birlikte çalıştı. Böylece aynı anda altı ayrı SUMO süreci Kafka, Spark ve karar servisini paylaştı. SUMO ve TraCI Windows'ta, diğer servisler Docker Desktop üzerinde çalıştı. Her koşu 2.100 simülasyon saniyesi sürdü. Öğrenme yöntemlerinin sonuçları yalnızca yerel deneylere aittir.

Üç kavşağın her birinde koşu başına 70 pencere bekledik. Toplam 3.780 kavşak penceresinin tamamı için hem metrik hem karar kaydı bulundu. 113.400 kavşak-saniye gözleminde eksik pencere görülmedi. Canlı deneylerin her birinde kuyruk ve bekleme ortalamaları aynı tohumlu yerel sonuçlarla eşleşti. Bu kontrol tek tek araç iletilerinde tekrar veya kayıp olup olmadığını ölçmez.

### 7.2. Gecikme ve kapasite

| Gösterge | Ölçüm |
| --- | ---: |
| Komut yanıt süresi, 1.260 pencere ortalaması | 1.494,20 ms |
| Yanıt süresi, 95. yüzdelik | 2.571 ms |
| En yüksek yanıt süresi | 5.253 ms |
| 22 fiili plan değişikliği için ortalama uygulama gecikmesi | 2.813,23 ms |
| En yüksek uygulama gecikmesi | 4.580 ms |
| Spark işleme hızı, 388 grupta aritmetik ortalama | 511,48 kavşak kaydı/sn |
| İlk yayımdan son yanıta kadar ortalama hız | 231,34 kavşak kaydı/sn |

Yanıt süresi, 30 saniyelik pencereyi Kafka’ya gönderme anından komutun üreticiye dönmesine kadar geçen duvar saati süresidir. Sinyal planı değiştiğinde aynı başlangıçtan yeni yeşil sürenin TraCI ile uygulanmasına kadar geçen süre ayrıca kaydedilir. Üretici karar beklerken SUMO saati durur. Canlı akışın toplam ölçüm aralığı 490,182 saniyedir. Spark hızı yalnızca toplulaştırma süresini kapsar. Ölçümlerde araç telemetrisi ayrı kayıt olarak sayılmamıştır.

| Senaryo | Sabit yanıt (ms) | Eşik yanıt (ms) | Fiilen değişen plan sayısı (eşik) |
| --- | ---: | ---: | ---: |
| S1 | 1687,41 | 1708,49 | 0 |
| S2 | 1458,83 | 1451,67 | 22 |
| S3 | 1339,02 | 1319,81 | 0 |

Grafana veri kaynağı sağlık kontrolü başarılı oldu. On panel sorgusu hatasız çalıştı. Plan uygulama grafiği yalnızca gerçekleşen değişiklikleri gösterir. Planın sabit kaldığı bir koşuda bu grafik boş kalır. Tüm ölçümler [canlı veri dosyasında](results/live_matrix.json), koşu kimlikleri [deney listesinde](results/live_runs.csv) ve eşleştirilmiş farklar [karşılaştırma tablosunda](results/live_comparison.csv) bulunur.

### 7.3. Docker ile uçtan uca doğrulama

Üreticiyi ve SUMO’yu da Docker içinde çalıştırarak S2 senaryosunu eşik kontrolü ve 42 tohumu ile sınadık. 600 saniyelik talep ve 300 saniyelik boşaltma boyunca 350 aracın tamamı yolculuğunu tamamladı. Üç kavşağın her birinde 30 pencere ve 30 karar kaydedildi. Sekiz karar mevcut plandan farklıydı. K3’te iki komut yeşil fazı beklerken tekrarlandı. Böylece altı plan değişimi sinyallere uygulandı. Grafana veri kaynağı ve on panelin sorguları doğrulandı. Bu kısa [demo kaydını](results/docker_validation.json) 18 tam deneyin ortalamalarına katmadık.

## 8. Tartışma ve sonuç

S2’de eşik kontrolü sabit plana göre ortalama beklemeyi %8,55, ortalama kuyruğu %1,03 artırdı. Üç tohumda da bekleme arttı. S1 ve S3’te kararlar dengeli planda kaldı. Sinyal süresinin ana yola aktarılması diğer yönlerdeki beklemeyi uzatabilir. Bu etkiyi ayırmak için her giriş yönünü ayrıca değerlendirmek gerekir. Yalnızca üç tohum kullanıldığı için istatistiksel genelleme yapılamaz.

Ek deneylerde MAPPO yoğun senaryoda ortalama beklemeyi sabit plana göre %66,83 azalttı. Bu karşılaştırma üç tohumun ortalamasına dayanır. Değerlendirme tohumları eğitimden ayrıdır. Her yöntem için tek bir eğitim dizisi kullanılması, farklı başlangıç ağırlıklarının etkisini ölçmeyi engeller.

Seçilen eşik, gözlem penceresi, yönlere ayrılan yeşil süreleri ve kontrol değişikliklerinin faz sınırında uygulanması bu sonucu etkileyebilir. S3'te tek şerit kapanmasının ortalama beklemeye etkisi sınırlı kalmıştır. Üç senaryo, üç rastgele tohum, sentetik talepler ve kısa eğitim süresi bu deneylerin kapsamını sınırlar. Sonuçlar belirtilen trafik ağındaki karşılaştırmayı gösterir.

## Kaynakça

- OpenStreetMap contributors. [OpenStreetMap veri lisansı ve atıf](https://www.openstreetmap.org/copyright).
- Eclipse Foundation. [SUMO ve TraCI belgeleri](https://eclipse.dev/sumo/docs/).
- Apache Software Foundation. [Kafka](https://kafka.apache.org/documentation/) ve [Spark Structured Streaming Kafka entegrasyonu](https://spark.apache.org/docs/latest/streaming/structured-streaming-kafka-integration.html).
- Mnih, V. vd. (2015). Human-level control through deep reinforcement learning. Nature, 518, 529–533. [Makale](https://www.nature.com/articles/nature14236).
- Rashid, T. vd. (2018). QMIX: Monotonic Value Function Factorisation for Deep Multi-Agent Reinforcement Learning. ICML. [Makale](https://proceedings.mlr.press/v80/rashid18a.html).
- Yu, C. vd. (2022). The Surprising Effectiveness of PPO in Cooperative, Multi-Agent Games. [Makale](https://arxiv.org/abs/2103.01955).
- [PyTorch](https://pytorch.org/), [ClickHouse](https://clickhouse.com/docs), [Grafana](https://grafana.com/docs/).

