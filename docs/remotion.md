# CueToCut ile Remotion

Windows 0.2.122 ve üzeri sürümlerde **Üretim hazırlığı → Remotion** menüsünden etkinleştir. İlk kurulum için npm ile Node.js 22.19+ ve Chrome veya Edge önerilir. Bu bilgisayarda Node.js 24 ile sınandı. [Remotion lisansı](https://www.remotion.dev/pricing) bireyler ve en fazla üç kişilik şirketler için ücretsiz kullanım sunuyor. Daha büyük kuruluşlar dağıtımdan önce [lisans koşullarını](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md) kontrol etmeli.

## Kurulum

- **Evet** seçeneği uygulamanın araç dizinine `remotion-4.0.551` projesini kurar. Kurulum kilit dosyasını kullanır ve npm kurulum betiklerini çalıştırmaz. Windows paketinde React şablonu, çalıştırıcı ve iki npm tanım dosyası bulunur. Node bağımlılıkları, tarayıcı ve derleme önbelleği ayrı kalır.
- **Hayır** seçeneği önceden kurulmuş, güvendiğin bir CueToCut Remotion projesini seçer. Uygulama dört dosyayı ve doğrudan bağımlılıkların sürümlerini kontrol eder. Başka bir kaynaktan alınmış `node_modules` dizinine güvenme.
- **Remotion açık** düğmesi bağlantıyı kapatır. Proje dosyaları saklanır. Özel bir konumu geri bağlamak için klasörü yeniden seç.

## Sahneler

Yönetmen her sahnenin görsel yöntemini belirler. Hareketli teknik çizim ve ölçü grafiği seçildiğinde motor, doğrulanmış geometriyi, kısa etiketleri, hareket evrelerini ve renkleri `CueToCutDiagram` bileşenine aktarır. Bileşen, 720 × 1280 çözünürlükte ve saniyede 24 kareyle dört saniyelik sessiz bir kaynak klip üretir. Kurgu, seslendirme süresine göre klibi kullanır. Ses ve altyazıyı CueToCut ekler.

Kliplerin kare sayısı, süresi, çözünürlüğü ve görünür hareketi doğrulanır. Başarılı sahnenin üretim kaydında `source_method=schematic` ile `renderer=remotion` yer alır. Remotion çalışmazsa etkin HyperFrames veya standart çizim yolu devreye girer. Başarısız denemeler Remotion önbelleğine yazılmaz. Sabit çizimler, özel HTML, WebGL, Three.js, Blender ve gerçek görüntüler kendi üretim yollarını korur. Modelden JSX ya da çalıştırılabilir dosya alınmaz.

## Başlık, vurgu ve geçiş

0.2.124 ile yeni otomatik yönetilen bilgi videoları `rhythm-1` kurgusunu kullanır. Yönetmen kısa bir başlıkla açabilir veya konuşmanın içinden en fazla üç kelimelik bir vurguyu işaretleyebilir. Kurgu vurguyu yalnızca sözü kayıtta zamanlayabildiğinde, altta altyazı için yer kaldığında ve okuma süresi yeterliyse ekler. Bölüm başlıklarının üstüne ikinci bir başlık koymaz.

Grafik geçişinde FFmpeg önceki son kareyle yeni çekimi birleştirir. Remotion açıksa `CueToCutOverlay` bileşeni geçişe hareketli bir çizgi ekleyebilir. Kesintisiz çekimlerde veya önemli hareket ilk karelerde başlıyorsa kurgu geçişi atlar. Katmanların çıkışı, saydamlığı ve kare sayısı gerektiğinde yeniden denetlenir.

Sahne kaydındaki `edit.overlay` alanının `remotion` değeri katmanın işlendiğini, `fallback` değeri temel kurguya dönüldüğünü gösterir. Remotion kapalıysa katman oluşturulmaz. Standart başlık, altyazı ve ses zamanlaması çalışmaya devam eder. Mevcut uyumlu proje yeniden kullanılabilir. Ek bir npm kurulumu gerekmez.

## Geliştirme ve deneme

Katmanın kaynakları `assets/remotion/overlay.cjs` ve `assets/remotion/src/overlay.jsx` altındadır. Windows paketi bu dosyaları taşır. Katman önbelleğinin anahtarı iki dosyanın içeriğini, sürümü ve kare ayarlarını kapsar. `CUETOCUT_TEST_REMOTION` ayarlıyken `python -B -m unittest tests.test_rhythm` gerçek bir katmanı üretir, saydamlığı doğrular ve aynı dosyanın tekrar kullanıldığını sınar.

Kurulu proje dizininde `npm run studio` ile piston örneğini aç. `npm run render` aynı örneği `out/diagram.mp4` dosyasına yazar. Remotion CLI tarayıcı indirebilir. Mevcut Chrome’u seçmek için Windows PowerShell’de şu komutu kullanabilirsin.

```powershell
npm.cmd run render -- "--browser-executable=$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
```

Kaynak ağaçtaki [bileşen](../cuetocut/engine/assets/remotion/src/index.jsx) değişirse kurulu eşini güncelle ve `remotion.py` içindeki `CACHE_TAG` değerini artır. Üretim komut satırında çalışma klasörünü `CUETOCUT_REMOTION_ROOT` ile seçebilirsin. Gerçek entegrasyon testi için `CUETOCUT_TEST_REMOTION` değişkenini aynı proje klasörüne ayarla. CueToCut deposunda `python -B -m unittest discover -s tests -p test_remotion.py` çalıştır. Test, model çağırmadan gerçek bir ölçü grafiğini oluşturup doğrular.
