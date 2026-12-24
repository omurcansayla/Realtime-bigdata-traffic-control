# Gerçek Zamanlı Büyük Veri Tabanlı Adaptif Trafik Sinyal Kontrol Sistemi

İstanbul Kadıköy’deki **Bağdat Caddesi** üzerinde üç bağlantılı kavşağı izliyoruz. Ana yolda kuyruk oluştuğunda yeşil ışığı uzatmak, bütün araçların ortalama bekleme süresini azaltıyor mu?

[Proje raporu (PDF)](output/pdf/traffic-report.pdf) · [Deneylerin ayrıntıları](report.md) · [Canlı deney verileri](results/live_comparison.csv)

## Deneyin sonucu

Yoğun talep senaryosunda araç başına bekleme sabit planda **49,03 saniye**, eşik kontrolünde **53,22 saniye** oldu. Bekleme %8,55 arttı. Aynı senaryoda ortalama duruş sayısı 2,34’ten 2,26’ya düştü. Daha az duruş, bu deneyde daha kısa bekleme sağlamadı.

![Üç senaryoda sabit zamanlı, eşik tabanlı ve ek öğrenme yöntemlerinin ortalama bekleme süreleri](results/wait.png)

## Docker ile çalıştırma

Docker Desktop’ı Linux konteynerleriyle başlatın. Proje kökünde, `.env.example` ile aynı klasörde PowerShell açın. İlk kurulumda imajlar, Python bağımlılıkları ve Spark’ın Kafka bağlayıcısı için internet gerekir.

1. Yeni kurulumda `.env.example` dosyasını `.env` adıyla kopyalayın. `CLICKHOUSE_PASSWORD` ve `GRAFANA_ADMIN_PASSWORD` alanlarına kendi yerel parolalarınızı yazın. Mevcut bir `.env` varsa onu kullanın.
2. Tüm servisleri ve örnek deneyi tek komutla başlatın.

```powershell
docker compose --profile demo up --build
```

3. [Grafana’da trafik panelini](http://localhost:3000/d/traffic-control) açın. `GRAFANA_ADMIN_USER` ve `GRAFANA_ADMIN_PASSWORD` değerleriyle giriş yapın. Varsayılan demo S2’de eşik kontrolünü ve 42 tohumunu kullanır. 600 saniyelik talebi 300 saniyelik boşaltma izler. Bunlar simülasyon süreleridir.
4. Üretici son araç özetini yazıp kapanır. Arka planda açık kalan servisleri durdurmak için başka bir terminalde `docker compose stop` çalıştırın.

**Başarı kontrolü.** Terminalde `Run` satırından sonra her 30 simülasyon saniyesinde `t=`, `actions=` ve `latency=` görünür. [Kaydedilen Docker demosunda](results/docker_validation.json) 350 aracın tamamı hedefine ulaştı. 3 kavşakta 30’ar pencere için 90 karar üretildi, 6 sinyal planı değişikliği uygulandı. Grafana’nın 10 panel sorgusu başarıyla çalıştı.

### İmajlar hazırsa

Altyapıyı başlatın. `docker compose ps -a` çıktısında Spark ve karar servisini kontrol edin. Kafka konu kurulumunun başarıyla sona ermesi beklenir. İkinci terminalde üreticiyi bir kez çalıştırın.

```powershell
docker compose up -d --no-build --pull never
docker compose ps -a
docker compose --profile demo run --rm --no-deps --pull never producer
```

Bu komutlar yerel imajları kullanır. Spark servisi yeniden oluşturulursa Kafka bağlayıcısını indirmesi gerekebilir. İlerleme durursa `docker compose logs --tail 40 spark-stream decision-service` ile servis kayıtlarını inceleyin.

| İzleme noktası | Varsayılan adres | Kontrol |
|---|---|---|
| Grafana | [Trafik paneli](http://localhost:3000/d/traffic-control) | K1–K3, seçilen ve uygulanan planlar, kuyruk, bekleme, gecikme |
| Spark Master | [Yerel arayüz](http://localhost:8080) | Etkin işçi ve akış uygulaması |
| ClickHouse | [Sağlık sorgusu](http://localhost:8123/ping) | HTTP yanıtı |
| Kafka | `127.0.0.1:9092` | Bilgisayardan bağlantı. Konteynerler `kafka:19092` kullanır. |

Grafana en son veri gönderen deneyi gösterir. Boşaltma sonunda güncel kuyruk sıfıra düşebilir. Geçmişi incelemek için zaman aralığını koşunun yapıldığı saate getirin.

## Yol ağı ve deney düzeni

| Kavşak | SUMO trafik ışığı |
|---|---|
| K1, Kazım Özalp Sokağı | 2437124290 |
| K2, Noter Sokağı | 254013260 |
| K3, Abdül Kadir Noyan Sokağı | cluster_13058087535_254013279 |

Ana koridor bu üç ışığı art arda geçer. Yol ağı `sumo_network/bagdat_caddesi/fixed.net.xml.gz` dosyasındadır. Harita kaynağı © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Kavşak ve senaryo ayarları `config/experiment.json` dosyasında bulunur.

Yol geometrisi gerçek, araç talebi sentetiktir. Giriş hızları hedef değerlerdir. Aynı senaryo ve tohumda iki yöntem aynı rotaları, başlangıç koşullarını ve süreyi kullanır.

| Senaryo | Uygulama | Zaman |
|---|---|---|
| S1 · Normal | Ana girişte 900 araç/saat, üç yan girişin her birinde 180 araç/saat | 0–1.800 sn |
| S2 · Yoğun | Ana giriş talebi 2,5 katına, 2.250 araç/saate çıkar | 300–1.200 sn |
| S3 · Daralma | S1 talebi korunur. K1 ve K2 arasındaki bir şerit binek araçlarına kapanır. | 300–1.200 sn |

Tam deneyde 1.800 saniye talep ve 300 saniye boşaltma vardır. **3 senaryo × 2 kontrol yöntemi × 3 rastgele tohum (42, 43, 44) = 18 canlı koşu.** [Rota dosyaları](sumo_network/scenarios/) ve [deney ayarları](config/experiment.json) depodadır. Kısa demolar bu ortalamalara katılmadı.

## Ölçümden sinyal değişimine

![SUMO, Kafka, Spark, karar servisi, ClickHouse ve Grafana arasındaki veri akışı](results/architecture.png)

1. [Python üreticisi](producer/live.py) SUMO’dan TraCI ile saniyelik gözlemleri alır. Her 30 simülasyon saniyesinde bir pencereyi Kafka’daki `traffic.raw` konusuna gönderir.
2. [Spark Structured Streaming](spark_streaming/stream.py) her kavşağın kuyruk, bekleme, hız ve doluluk değerlerini hesaplar. Metrikleri ClickHouse’a kaydeder ve `traffic.metrics` üzerinden yayımlar.
3. [Karar servisi](decision_service/service.py) her kavşak için plan seçer. Komut `traffic.commands` üzerinden üreticiye döner. [SUMO denetleyicisi](producer/simulation.py) yeşil süreyi uygun faz geçişinde uygular.
4. [ClickHouse](clickhouse/schema.sql) ölçümleri, kararları, fiilî değişiklikleri ve koşu özetlerini saklar. [Grafana](grafana/dashboards/traffic.json) bu kayıtları sorgular.

### Eşik kuralı

Kavşak başına ana ve yan yolun ortalama kuyrukları arasındaki farkı hesaplıyoruz. **Sabit kontrol** her zaman dengeli planı kullanır. **Eşik kontrolü** iki ardışık pencerede aynı aday planı gördüğünde ve son değişiklikten en az 90 simülasyon saniyesi geçtiğinde planı değiştirir.

| Ana yol kuyruğu − yan yol kuyruğu | Plan | Ana yol yeşili | Yan yol yeşili |
|---|---|---:|---:|
| ≥ 12 araç | Ana yol öncelikli | 60 sn | 24 sn |
| −5 ile +5 arası, sınırlar dahil | Dengeli | 42 sn | 42 sn |
| ≤ −12 araç | Yan yol öncelikli | 24 sn | 60 sn |
| Kalan değerler | Mevcut seçim korunur | Aynı | Aynı |

İki sarı fazın her biri 3 saniyedir. Çevrim 90 saniye sürer. Örneğin ana yolda 18, yan yolda 4 araç bekliyorsa fark 14’tür. İki pencere boyunca bu fark 12 veya üzerinde kalırsa ana yol öncelik kazanır. Grafana yoğunluğu iki kuyruktan büyük olana göre gösterir. Kontrol kararı için iki kuyruğun **farkı** kullanılır. [Karar kodu](decision_service/policies.py)

## Sabit ve eşik tabanlı kontrolün karşılaştırması

Her satır üç tohumun ortalamasıdır. Bekleme, yolculuk ve duruş araç başınadır. Kuyruk zaman ve kavşak üzerinden ortalanır. Saatlik akış, varış sayısının 2.100 saniyelik toplam süreye oranından hesaplanır.

| Senaryo | Yöntem | Bekleme (sn) | Kuyruk (araç) | Yolculuk (sn) | Akış (araç/sa) | Hız (m/sn) | Duruş |
|---|---|---:|---:|---:|---:|---:|---:|
| S1 | Sabit | 39,42 | 4,34 | 142,56 | 1224,00 | 7,71 | 1,94 |
| S1 | Eşik | 39,42 | 4,34 | 142,56 | 1224,00 | 7,71 | 1,94 |
| S2 | Sabit | 49,03 | 7,30 | 160,98 | 1802,86 | 7,01 | 2,34 |
| S2 | Eşik | 53,22 | 7,38 | 164,21 | 1802,86 | 6,88 | 2,26 |
| S3 | Sabit | 38,70 | 4,28 | 142,89 | 1224,00 | 7,70 | 1,98 |
| S3 | Eşik | 38,70 | 4,28 | 142,89 | 1224,00 | 7,70 | 1,98 |

S1 ve S3’te eşik kontrolü dengeli planda kaldı. S2’de üç tohumun tamamında bekleme arttı. Tüm araçlar çıkışa ulaştığı için aynı talepte iki yaklaşımın akışı eşit kaldı. Sonuçlar bu koridor ve sentetik taleple sınırlıdır. [Koşu bazında ölçümler](results/live_comparison.csv) · [Yüzde değişimler](results/improvement.csv)

| Sistem ölçümü | 18 canlı koşunun sonucu |
|---|---:|
| Ölçüm ve kararı eşleşen kavşak penceresi | 3.780 / 3.780 |
| İncelenen kavşak-saniye kaydı | 113.400 |
| Kafka’ya gönderimden komutun geri dönmesine kadar ortalama süre | 1.494,20 ms |
| Gönderimden fiilî plan değişimine kadar ortalama süre | 2.813,23 ms (22 değişim) |
| Spark işlem gruplarının ortalama hızı | 511,48 kayıt/sn |
| İlk gönderimden son yanıta kadar ortalama hız | 231,34 kayıt/sn |

Gecikmeler gerçek saatle ölçülür. Üretici komutu beklerken simülasyon durur. Sistem hızında bir kayıt, bir kavşağın bir simülasyon saniyesindeki gözlemidir. [Ölçüm kayıtları](results/live_matrix.json) · [Koşu kimlikleri](results/live_runs.csv)

## Deneyi tekrarlama

Servisler hazırken aynı S2 talebiyle aşağıdaki komutları sırayla çalıştırın. Her koşuya ayrı bir kimlik atanır.

```powershell
docker compose --profile demo run --rm --no-deps producer --scenario S2 --algorithm fixed --seed 42 --duration 1800
docker compose --profile demo run --rm --no-deps producer --scenario S2 --algorithm threshold --seed 42 --duration 1800
```

<details>
<summary>Windows kurulumu, yerel demo ve canlı deneylerin doğrulanması</summary>

Python 3.13, SUMO 1.29 ve Git kurulu olmalıdır. SUMO'nun bin klasörü PATH içinde ve SUMO_HOME tanımlı olmalıdır. Python sanal ortamı için:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install libsumo==1.29.0
.\.venv\Scripts\python.exe -m pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu
```

Libsumo yerel çalışmayı hızlandırır. Kurulu olmadığı durumda TraCI istemcisi SUMO işlemini başlatır.

İmajlar önceden oluşturulmuşsa aşağıdaki PowerShell komutu Docker servislerini önbellekten başlatır ve üreticiyi kurulu Windows SUMO ile çalıştırır. Bu yöntemde SUMO–TraCI–Kafka–Spark–karar servisi–ClickHouse–Grafana akışı aynı şekilde kullanılır.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\config\run-demo-local.ps1
```

Yerel Python ortamı, ClickHouse ve Grafana hazırken son kısa demo için aşağıdaki komutu kullanın. Tam koşu için `--seconds 2100` yazın. İsterseniz `--run-id` ile belirli bir koşu seçebilirsiniz.

```powershell
.\.venv\Scripts\python.exe config/verify_live.py --seconds 900
```

`results/live_validation.json` son doğrulamayla yenilenir. [Windows demo kaydı](results/windows_validation.json) ve [Docker demo kaydı](results/docker_validation.json) ayrı saklanır.

Tam canlı karşılaştırma Windows SUMO ile çalışır. Altyapı servisleri açık kalmalıdır. Varsayılan altı eşzamanlı süreç yerine düşük bellekte `--workers 1` kullanabilirsiniz. Eşzamanlılık gecikme sonuçlarını etkiler. Yeniden çalıştırma sonuç dosyalarını günceller.

```powershell
.\.venv\Scripts\python.exe config/live_matrix.py --workers 6
.\.venv\Scripts\python.exe config/verify_live.py --matrix
```

</details>

<details>
<summary>Ek deneyler ve yerel eğitim</summary>

Ana karşılaştırmada eşik denetleyicisi öğrenme kullanmaz. Ek olarak MADQN, MAPPO, QMIX yöntemleriyle toplam 45 yerel ölçüm yapıldı. Bu yöntemlerin eğitim ve değerlendirme tohumları ayrıdır. Canlı gecikme hesabı 18 sabit ve eşik deneyine dayanır.

```powershell
.\.venv\Scripts\python.exe -m sumo_network.scenarios
.\.venv\Scripts\python.exe -m decision_service.train --episodes 12
.\.venv\Scripts\python.exe experiments.py
```

Eğitim 1000–1011 tohumlarını kullanır ve modelleri `models/` içine kaydeder. Değerlendirme ayrı tohumlar olan 42, 43 ve 44 ile 3 senaryo × 5 algoritma × 3 tohum = 45 deney yürütür. `results/` içinde her deneyin sonuçları, ortalama ve standart sapmalar, sabit zamana göre iyileşme yüzdeleri ve grafikler bulunur. Yerel deneylerde aynı gözlem ve kontrol fonksiyonları kullanılır. Kafka/Spark gecikmesi ayrıca canlı deneyde ölçülür.

[Model dosyaları](models/) · [Yerel sonuçlar](results/runs.csv) · [Eğitim kodu](decision_service/train.py)

</details>

## Doğrulama ve kaynaklar

Proje kökünde, yerel bağımlılıkları kurduktan sonra aşağıdaki testler deney eşleşmelerini, eşiklerin zamanlamasını, eksik kayıtları, Docker demosunu ve Grafana sorgu kayıtlarını çevrimdışı denetler.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

[OpenStreetMap katkıcıları](https://www.openstreetmap.org/copyright) · [SUMO ve TraCI](https://eclipse.dev/sumo/docs/) · [Kafka](https://kafka.apache.org/documentation/) · [Spark Structured Streaming](https://spark.apache.org/docs/latest/streaming/structured-streaming-kafka-integration.html) · [ClickHouse](https://clickhouse.com/docs) · [Grafana](https://grafana.com/docs/) · [Docker Compose](https://docs.docker.com/compose/) · [Python bağımlılıkları](requirements.txt) · [PyTorch](https://pytorch.org/)
