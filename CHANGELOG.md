# CueToCut’ta yenilikler

CueToCut’a eklenen özellikler ve düzeltmeler doğrulandıkça burada kayda girer. Her kayıtta neyin değiştiğini ve yeni özelliği nerede bulacağını görebilirsin.

| Alan | Durum | Değişiklikler |
| --- | --- | --- |
| macOS | Apple Silicon için 0.2.96 önizlemesi indirilebilir. | [Mac sürüm notları](#12-aralık-2026--macos-0296-önizlemesi) |
| Windows | 0.2.122 önizlemesi indirilebilir. | [Son Windows sürüm notları](#23-aralık-2026--windows-02122-önizlemesi) |
| Cloud | Konuya göre sahne önerileri, Codex Hybrid kuyruğu ve anlatım denetimi yayında. | [Cloud güncellemesi](#18-aralık-2026--cloud-güncellemesi) |
| Instagram | Canlı hesap bağlantısı kurulum bekliyor. | [Instagram özellikleri](#cloud--instagram-bağlantısı-gereken-özellikler) |

[CueToCut Cloud’u aç](https://cuetocut.baydoganmirac.net/) · [Mac 0.2.96’yı indir](https://github.com/BaydoganMirac/cuetocut/releases/download/v0.2.96-preview/CueToCut-0.2.96-macOS-arm64.dmg) · [Windows 0.2.122 indir](https://github.com/BaydoganMirac/cuetocut/releases/download/v0.2.122-preview/CueToCut-Setup-0.2.122-x64.exe) · [Tüm sürümler](https://github.com/BaydoganMirac/cuetocut/releases)

## 23 Aralık 2026 · Windows 0.2.122 önizlemesi

- Windows istemcisi artık proje ve sürüm kayıtlarını arşiv boyutu sınırına kadar okuyabiliyor. Birden fazla sürümün bilgisi 16 KB’ı geçtiğinde kayıtların boş görünmesine yol açan sorunu düzelttik.
- Kayıtlar arşiv boyutu sınırını aştığında istemci nedenini açıkça bildiriyor.
- [0.2.121 sürümündeki 3D kesit ve altyazı iyileştirmeleri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.121-preview) bu pakete dahil.

## 23 Aralık 2026 · Windows 0.2.121 önizlemesi

- V-Twin kesitinde iki biyel aynı krank piminde döner. Ana mil, kolların hareket alanının gerisinde kalır. Farklı renkler iki kolu takip etmeyi kolaylaştırır.
- Mekanik videolarda altyazılar kısa ifadelerle ve yumuşak bir girişle gösterilir. V-Twin çekimlerinde konum sabit kalır. Instagram ve TikTok için ayrı genişlikler kullanılır.
- Codex Hybrid, uzun 3D tasarımları aşamalar halinde hazırlar. Bir aşama süreyi aşarsa kaydedilen tasarım kararlarını kullanarak devam edebilir.
- Windows, stüdyoda seçtiğiniz üretim yöntemini hatırlar. Yerel yazım modeli indirmeden önce onay ister.

## 23 Aralık 2026 · Windows 0.2.118 önizlemesi

- Windows, tüm sahnelerin zamanlaması ve sesi hazır olduğunda bir kontrol noktası kaydeder. Kurgu sırasında kesinti olursa tamamlanmış çekimleri ve sesleri tekrar üretmeden devam eder.
- MP4 hazırsa kaydın doğruluğunu kontrol eder ve aynı dosyayla kalite incelemesini tamamlar. Kurguya geçilmişse normal sürenin sonunda yalnızca bitirme adımları için 15 dakikaya kadar ek süre tanır.
- Kurtarılan sürüm aynı projede incelemeye gelir. Otomatik paylaşım yapılmaz. Dosya veya kanal kimliği değişirse işlem durur.

## 23 Aralık 2026 · Windows 0.2.117 önizlemesi

- **Codex Hybrid** aynı bilgisayarda değişmeden yeniden başlatılan kaynaklı Tam 3D projelerinde kayıtlı senaryoyu tekrar denetler. Mekanik çekimlerde sorun belirli sahnelerle sınırlıysa o sahneleri yeniler ve kurgunun tamamını kontrol eder. Türbin, mil ve kompresör çekimleri arasında dönüş açısı korunur.

- **Codex Hybrid** artık kanala bağlanan özgün logoyu senaryo aşamasında dosyadan doğrular. Videoyu oluşturduktan sonra logoyu sahne sınırlarında ve yarım saniye aralıklarla denetler. Diğer kanal kuralları senaryo denetiminde kalır.
- **Tam 3D** mekanik çekimlerde motor sesi, ateşleme ve parça adları seçilen çekimin zamanına uyar. İngilizce kanal sesinde konuşma durakları ve esprinin ardından gelen tepki için süre ayrılır. Ölçülen konuşma hedef süreye sığmazsa motor metnin düzeltilmesini ister.

- Turbo kesitinde milin işareti, kamera mekanizmayı yandan gösterirken görünür kalır. Çarkların dönüş hızı ve hava akışı korunur.
- **Codex Hybrid → Tam 3D** çekimlerinde yönetmen, hareketin okunacağı açıyı, vurgulu sözcükle hareketin zamanlamasını ve kesmeler arasındaki devamlılığı birlikte değerlendirir. [Blender çalışma yöntemlerinden](https://github.com/remi-kailli/blender-procedural-animation-skill) uyarlanan yönergeler, tekerlek ve kanat dönüşüyle el ve ayak temaslarına özel kontroller de içerir.
- **Codex Hybrid → Tam 3D** üretiminde sahne tasarımı ve denetimi için yüksek düşünme düzeyi istenir. Bu işlemler daha uzun sürebilir ve daha fazla Codex kullanım hakkı tüketebilir.
- **Yeni video → Bilgilendirici → Codex Hybrid → Tam 3D** akışında motosiklet, turbo, tek silindir ve V motor konularını kesitler ve hareketli parçalarla anlatabilirsin. Blender önce deneme kareleri çıkarır. Bir parça görünmüyorsa aynı hareket için beş kamera açısını karşılaştırabilir. Uygun çekimler 1080 × 1920 hazırlanır.
- Özgün 3B sahnelerde borular, yaylar ve kıvrımlı kanatlar kullanılabilir. [Yerel kanal ayarları](docs/3d-direction.md) ile bir kanala kendi şeffaf logonu, İngilizce sesini ve esprili anlatım tercihini ekleyebilirsin. Bu ayarlar yalnızca yapılandırdığın bilgisayarda çalışır.

## 22 Aralık 2026 · Windows 0.2.115 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.115-preview)

- **Kanallar → Düzenle → Kanal tercihleri** bölümünde kanalın varsayılan süresini 15, 30, 45 veya 60 saniye olarak seçebilirsin. Yeni bir videoda süreyi ayrıca değiştirebilirsin.
- **Tam 3D** ile her sahneyi Blender’da oluşturabilirsin. Windows’ta Cloud işleri için Codex Hybrid’i aç ve Blender’ı hazırla. Yeni bir **Bilgilendirici** videoda yalnızca konuyu yaz. Hazır senaryo veya dosya eklediğinde Tam 3D çekimi başlamaz.
- Yeni görsel tarzlar arasında izometrik maket, teknik ozalit, piksel sanatı, çizgi roman, suluboya, kâğıt diorama, neon kontur ve karakalem var.
- Yerel seslendirme, sahne geçişleri ve altyazı zamanlaması için yeni denetimler eklendi. [VoxCPM2 ses kurulumu](docs/vox-full.md) ve [Remotion grafikleri](docs/remotion.md) isteğe bağlı.
- Her iki Windows paketi de imzasız önizlemedir. İndirilen dosyayı aynı adlı `.sha256` dosyasıyla kontrol edebilirsin.

## 20 Aralık 2026 · Windows 0.2.114 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.114-preview)

- **Yerel stüdyo → Hybrid → Bilgilendirici → Stüdyo seçsin** yolunda konunu yaz. Yönetmen her sahne için tekniği seçebilir. Işık ve akış için WebGL kodu, hareketli parçalar ve kamera için özel Three.js kodu yazabilir.
- **Üretim hazırlığı → Grafikler** açık olmalı. WebGL 2 ve isteğe bağlı Three.js desteği cihazda sınanır. [Kurulum ve sınırlar](docs/video-direction.md#karma-çekimler-ve-web-animasyonu)
- Kesintisiz çekimler aynı programı ve zaman çizelgesini paylaşır. Derleme, geometri veya hareket hatası çıktığında stüdyo ilgili çekim için düzeltme isteyebilir.
- Anlatımın sonu açılıştaki soruyu karşılamadığında, otomatik senaryo düzeltmesi artık ilk cümleyi de değiştirebilir.

## 20 Aralık 2026 · Windows 0.2.113 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.113-preview)

- **Yerel stüdyo → Hybrid** menüsünde Türkçe anlatıcıyı seçebilirsin. EMA kelime zamanlarını verir. Pocket’ın tok erkek ve yumuşak kadın sesleri ilk kullanımda yaklaşık 440 MB indirir ve aynı modeli paylaşır.
- **Bilgilendirici → Stüdyo seçsin** ile yalnızca konunu gir. **Üretim hazırlığı → Grafikler** açıksa yönetmen HTML ve Three.js çekimlerini 1080 × 1920 çözünürlükte işler. Seslendirmeye göre kamerayı ve kesmeleri zamanlar. Filmdeki özgün müzik seçimi anlatıma göre değişir.
- Web animasyonunda eksik öğe ve hatalı SVG hareketi için sorunlu kare bulunur. Stüdyo önce o çekimi düzeltir. Devam çekiminde önceki tasarımı ve renkleri kullanabilir.
- Son ses kanalı sahne sahne kayıtla karşılaştırılır. EMA zamanları uygun olduğunda altyazılar kısa öbeklere ayrılır. [Kullanım ve sınırlar](docs/video-direction.md#karma-çekimler-ve-web-animasyonu)

## 19 Aralık 2026 · Windows 0.2.112 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.112-preview)

- Yeni bir **Bilgilendirici** projede **Stüdyo seçsin** ile konunu yaz. Yönetmen sahneye göre arşiv görüntüsü, ölçülü çizim, HTML animasyonu, Three.js veya uygun 3B çekimi seçer. Teknik adı vermen gerekmez.
- **Üretim hazırlığı → Grafikler** üzerinden Three.js desteğini açabilirsin. Grafikler zaten açıksa aynı menüden ekle. Chrome ya da Edge’de WebGL 2 gerektiği için üretim başlamadan önce cihazda denenir.
- Stüdyo film boyunca aynı renkleri ve nesne tanımını kullanır. Devam eden Three.js çekimleri parçaların ölçülerini ve son konumunu devralır. [Kurulum ve sınırlar](DEVELOPMENT.md#yerel-üretim)

## 19 Aralık 2026 · Windows 0.2.111 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.111-preview)

- **Üretim hazırlığı → Grafikler** açıkken bilgi videosunda “HTML animasyonu” isteyebilirsin. Seçtiğin sağlayıcı sahneye özgü HTML, CSS ve hareket kodunu yazar. Animasyon bilgisayarında işlenir.
- **Hybrid → Codex** ile aynı videoda 3B çekim, hareketli grafik ve uygun arşiv görüntüsü kullanabilirsin. Örneğin “İki dişliyi 3B göster, ardından dönüşlerini HTML animasyonuyla karşılaştır” yaz. [Kurulum ve sınırlar](DEVELOPMENT.md#yerel-üretim)
- İsteğe bağlı grafik paketi yeniden kullanılır. Ek bir görsel üretim modeli indirmen gerekmez.

## 19 Aralık 2026 · Windows 0.2.110 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.110-preview)

- [Cloud’da](https://cuetocut.baydoganmirac.net/) Codex Hybrid ile hazırlanan 3B bilgi videolarında yönetmen, bir olayın geçtiği mekânı ana modelden ayrı kurabilir. Sabit çevre parçaları kamera değişirken yerlerini korur.
- Denetçi, kavisli ve ince yüzeylerin gerçekten kadrajda kalan bölümlerini kontrol eder. Böylece bir bölümü görünen uzun bir yüzeyin tamamı gizlenmiş sanılmaz.

## 19 Aralık 2026 · Windows 0.2.109 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.109-preview)

- [Cloud’da](https://cuetocut.baydoganmirac.net/) Codex Hybrid ile bir 3B anlatım istediğinde Windows istemcisi yuvarlak gövdeleri değişen kesitlerden oluşturabilir. Blender yakın planlarda mat yüzey dokusunu, kenarları ve parlak kaplamaları ayrı işler.
- Hareketli parçalar arasındaki bağlantıların iki ucu çekim boyunca kendi bağlantı noktalarını izleyebilir. Denetçi, kadrajda görünmeyen parçaları yönetmene adıyla bildirir. Düzeltilen çekimler tekrar denetlenir.
- Otomatik çekim planı görüntü denetiminden geçmezse yönetmen aynı isteği ve doğrulanmış kaynakları kullanarak sahne sırasını yeniden kurabilir. Sesli anlatımda küçük süre farkları olduğunda, hareketin sonuna birkaç kare daha ayrılır.

## 19 Aralık 2026 · Windows 0.2.108 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.108-preview)

- [Cloud’da](https://cuetocut.baydoganmirac.net/) yeni bir bilgi videosu açıp otomatik veya teknik tarzda 3B animasyon isteyebilirsin. Windows’ta Codex Hybrid ve Blender ile hazırlanan çekimlerde kamera değişse bile parçalar son konumlarını, dönüşlerini ve biçimlerini korur.
- Anlatımda eksik bir bağlantı bulunduğunda sistem önce ilgili cümleyi yeniden değerlendirir. Teknik çizimler önceki sahnenin tasarımını kullanabilir. Hareketler ve ses efektleri sahne içindeki olaylara göre zamanlanır.
- Üretim bir sonraki aşamaya geçtiğinde çözülen hata ekrandan kalkar. Bulgu kalite geçmişinde saklanır. [Üretim ve denetim akışını incele](docs/video-direction.md).

## 19 Aralık 2026 · Windows 0.2.107 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.107-preview)

Küçük parçalar birbirini örttüğünde yön ve temas her denemede net görünmeyebilir. [Sınama sonuçlarını incele](docs/video-direction.md).

- **Yerel stüdyo → Üretim yöntemi** üzerinden yeni bir fikirle başladığında CueToCut anlatımdaki değişimi, kadrajı ve görsel vurguyu birlikte planlar. [Çekim planı ve sanat yönetimi](docs/video-direction.md) kurulumla gelir.
- **Codex Hybrid** ile 3B bilgi videolarında hareketi bir iz üzerinden takip edebilir, yön değişimlerini kesikli ve düz çizgilerle karşılaştırabilirsin. Göstergeyi sistem sahneye göre seçer. Uzun hareketlerde ışık ana parçayı takip eder. [Blender](https://www.blender.org/download/) ve açık bir [Codex oturumu](https://developers.openai.com/codex/cli/) gerekir.
- Son turda hâlâ anlaşılmayan çekimler için CueToCut beşer kadrajı karşılaştırabilir. Seçilen kadrajlar bütün çekimlerle birlikte son kontrolden geçer.
- [Cloud projelerinde](https://cuetocut.baydoganmirac.net/) 3B çekimin neden durduğunu proje durumunda görebilirsin. Aynı görüntü tekrar incelenmez. Başarısız çekimin ardından bilgisayar bütün üretimi kendiliğinden başlatmaz.

## 18 Aralık 2026 · Windows 0.2.106 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.106-preview)

- **Yerel stüdyo → Üretim yöntemi → Codex Hybrid** ile bilgi videosu hazırlarken konuda 3B istediğini belirt. Tarz olarak **Stüdyo seçsin** veya **Teknik şema** kullan. Aynı bilgisayara gelen [Cloud işlerinde](https://cuetocut.baydoganmirac.net/) de üç yeni beceri otomatik çalışır. [Blender](https://www.blender.org/download/) ve açık bir [Codex oturumu](https://developers.openai.com/codex/cli/) gerekir.
- CueToCut önce ortak modeli kurar. Her çekimde ana hareketin ve varsa karşılaştırma noktasının görünürlüğünü ölçer. Gerekirse başka bir açı dener ve beş kareyi birlikte inceler.
- Bir çekimde sorun çıkarsa kamera veya hareket o çekimde düzeltilebilir. Ortak parçadaki hata ayrıca ele alınır. Aynı tasarımda süre dolduğunda doğrulanmış adımlar yeniden kullanılabilir.

## 18 Aralık 2026 · Windows 0.2.105 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.105-preview)

- **Yerel stüdyo → Üretim yöntemi → Codex modeli** bölümünde GPT-6.3 Astra dahil dokuz modelden hesabında erişimin olanı seçebilir veya Codex’in varsayılanına dönebilirsin. [Codex oturumu](https://developers.openai.com/codex/cli/) gerekir. Seçim bu bilgisayarda, bağlı çalışma alanına kaydedilir.
- **Cloud işleri için Codex Hybrid** açıkken aynı bilgisayara gelen yeni Hybrid işlerinde de seçimin kullanılır. [Cloud projesinde](https://cuetocut.baydoganmirac.net/) üretim sürerken seçilen modelin adını görebilirsin. Bir işin otomatik düzeltmeleri ilk seçimle devam eder.
- Belirli bir model seçtiğinde 3B sahne tasarımı ve düzeltmeleri yüksek düşünme düzeyini kullanır. Süre ve kullanım artabilir. Yeni sahnelerde her parçanın alan sayısı Codex yanıtı oluşturulurken de denetlenir.
- Yüksek düşünme düzeyinde süre dolarsa CueToCut aynı adımı seçtiğin modelin standart ayarıyla bir kez daha dener. Kamera düzeltmesinde mevcut model ve inceleme karesi korunur. Kalite denetimi tekrar yapılır.

## 18 Aralık 2026 · Cloud güncellemesi

[Stüdyoyu aç](https://cuetocut.baydoganmirac.net/) · [Windows 0.2.104](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.104-preview)

- Konudan oluşturduğun tamamlanmış bir videoyu **Projeler → Proje ayarları → Yeniden üret** ile aynı konu ve ayarlarla baştan hazırlatabilirsin. Önceki sürüm ve yorumların korunur. Yeni sürüm hazır olduğunda **Sürüm 1 ile karşılaştır** düğmesiyle iki videoyu yan yana izleyebilirsin. Yorumların yeni kurguyu yönlendirmesini istiyorsan **Yorumları uygula** seçeneğini kullan.
- **Stüdyo → Yeni video → Başlat** ekranında seçtiğin Windows bilgisayarı Codex Hybrid ile anlatım denetimi yapabiliyorsa bu bilgi üretim yönteminde görünür. Windows 0.2.104 veya üzeri ve bilgisayarda Cloud işleri için Codex Hybrid izni gerekir.
- **Stüdyo → Yeni video** ekranında konuna uygun görünümleri önce görebilirsin. **Stüdyo seçsin**, uygun mekanizma ve karşılaştırma konularında teknik anlatımı önerir. Üretim özetinde uygulanacak tarzı görebilir ve değiştirebilirsin. Kendi seçimlerin ve kanalının belirlediği tarz korunur.
- **Projeler** listesinde işin neden beklediğini görebilirsin. **Yeni video → Başlat** ekranı, konuya özel 3B çekimlerde seçilen bilgisayarda Codex Hybrid ve Blender’ın hazır olup olmadığını gösterir. Bilgisayar, uygun işleri Ollama ve ComfyUI kapalıyken de alabilir.

## 18 Aralık 2026 · Windows 0.2.104 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.104-preview)

- **Yerel stüdyo** ve uygun Cloud işlerinde konu vererek başladığın videolar için anlatım, konuşma ritmi, kadraj ve hareket yönergeleri uygulamayla kurulur. [Beceri kaynakları](cuetocut/engine/assets/skills/SOURCES.md) uygulamaya özeldir. Codex ayarların ve seçtiğin ses değişmez.
- **Anlatım akışı** denetimi, seslendirme metnini görüntüler olmadan baştan sona inceler. Aynı fikri tekrarlayan, bağlantısı kopan veya açılışı yanıtsız bırakan metin düzeltmeye döner. Hazır metnin, ses kaydın ve yorumla yaptığın revizyon korunur. Dış sağlayıcı seçtiysen bu inceleme kullanım limitine dahildir.
- Windows kurulumunda Cloud’dan gelen işlerin yönetmen dosyasını bulmasını engelleyen klasör hatası giderildi.

## 18 Aralık 2026 · Windows 0.2.103 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.103-preview)

- **Yerel stüdyo → Üretim yöntemi** penceresinden Cloud’daki bilgilendirici projeler için Codex Hybrid’i açabilirsin. Bu izin yalnızca o bilgisayarda geçerlidir. Hazır metin, ekli dosya ve yorumla revizyon bu ayarı kullanmaz. [Codex CLI](https://developers.openai.com/codex/cli/) oturumu, internet ve seçtiğin dilde ses kurulumu gerekir.
- **Konuna “3B” eklediğinde** Codex Hybrid konuya göre hareketli bir model tasarlar. [Blender](https://www.blender.org/download/) aynı modeli farklı açılardan çeker. Sistem çekimlerden önce modelin yapısını ve kontrol karelerini denetler. Hatalı sahnelerde düz görüntüye geçmez.
- Codex ile Türkçe seslendirmede bellek bekleme süresi azaltıldı. Geçici kesintilerde aynı iş için çekim planı korunur.
- **İlk iki saniyenin denetiminde** hareket anlaşılamazsa stüdyo ilgili 3B çekimi yeni bir kadrajla tekrar deneyebilir. Ortak model, anlatım ve diğer çekimler korunur.
- **Kurgu denetimi** benzer görünen iki 3B çekimin sessiz karelerini yan yana inceler. Yeni bir ayrıntı görünmüyorsa o çekimi farklı bir açıyla yenileyebilir. Önceden düzeltilmiş çekimler korunur.
- 3B çekim düzeltilirken denetçinin gerekçesi iş durumunda kısaca gösterilir. Ayrıntılı not, denetim görselinin yanında bilgisayarda saklanır.

## 17 Aralık 2026 · Windows 0.2.101 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.101-preview)

- **Yerel stüdyo → Yerel ▾ → Hybrid** ile Codex, bilgilendirici bir videonun çekim planını hazırlar, senaryoyu kaynaklarla karşılaştırır ve sahne karelerini inceler. Türkçe seslendirmeyi bilgisayarındaki EMA Lightning yapar. Bu akışta Ollama ve ComfyUI gerekmez. Codex CLI oturumu ve internet gerekir. [Codex kullanım bilgileri](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan)

- **Cloud AI** seçtiğinde seslendirme için Gemini TTS kullanılır. Yerel yapay zekâ modeli gerekmez. Kurgu ve Blender çekimleri bilgisayarında çalışır. **Yerel** seçeneğinde mevcut akış korunur.

- **Claude ve Gemini** bağlantılarını aynı pencerede kendi API anahtarınla deneyebilirsin. Anahtarlar Windows hesabında şifrelenir. API çağrıları ücretli olabilir. Bu bağlantılar ve Cloud AI seslendirmesi deneysel aşamadadır. [Yöntemler, veri paylaşımı ve kurulum](DEVELOPMENT.md#yerel-üretim)

## 17 Aralık 2026 · Windows 0.2.100 önizlemesi

[Kurulum, taşınabilir sürüm ve dosya doğrulama bilgileri](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.100-preview)

- **Sahne kontrolünde** yerel senaryo düzeltildiğinde istemci artık seslendirmede geçmeyen sözlere göre hareket zamanlamaz. İki kare için yalnızca altyazıyı tekrarlayan açıklamalar, görüntüye yapılan itirazı kapatamaz.

- **Seslendirme öncesinde** istemci yazım modelini bırakır ve Windows’un yeni bir işlem için ayırabileceği belleği ayrıca denetler. Bellek daraldığında kayıtlı iş sırada kalır.

- **Yeniden çekimlerde** sürekli hareket belirsizse istemci farklı anları daha büyük karelerle tekrar inceler. Yalnızca görüntüye itiraz edildiğinde doğrulanmış anlatımı ve kaynaklarını korur. Kurguya eklenen yazı ve kadrajı ayrıca kontrol eder.

- **Senaryo kontrolünde** denetçinin teknik bir itirazı anlatım hatası olarak işaretlemesi kaynak kontrolünü engellemez. Genel rapor okunamazsa uygun bilgilendirici projelerde sistem sahne numaralarını sabitleyerek her cümle için kendi kaynağından alıntı ister.

- **Son kalite kontrolünde** kaynakları ve senaryosu onaylanmış bilgilendirici videolarda istemci, çekimin dosyasını, hareket tarifini ve seslendirilen cümleyi eşleştirir. Kurgu boyunca kare sırası doğrulanırsa her sahnenin kadrajını ve altyazısını ayrı inceler. Eksik eşleşmede kapsamlı incelemeye geri döner.

- **Üretim sırasında** Windows’ta boş bellek daralırsa istemci yeni bir model yüklemeden önce bekler. Bekleme uzarsa nedenini projede gösterir ve son kayıtlı aşamadan devam eder. Farklı disklerdeki üretim işleri aynı anda ekran kartını kullanmaz.

- **Yerelde üret** ile EMA seslendirmesi tamamlandığında istemci ses modelinin belleğini görsel denetimden önce serbest bırakır. Kendi açtığı yazım servisinde aynı anda tek model ve tek istek çalıştırır.

- **3B sahnelerin son kontrolünde** istemci, kurgudaki hareket sırasını orijinal çekimden alınan karelerle karşılaştırır. Kamera değiştiğinde veya görüntünün üzerine altyazı geldiğinde denetçi aynı sahnenin önceki gözlemini de görebilir.

- **Kaynağa dayalı itirazlarda** istemci, metni değiştirmeden önce söz konusu sahnenin kullandığı kaynakları yeniden inceler. İtirazın kaldırılması için anlatımı destekleyen bölümün kaynak metinde birebir bulunması gerekir.

- **Hareketi belirsiz kalan 3B sahnelerde** istemci, metni yeniden planlamadan önce aynı hareketi farklı bir açı ve ölçekte bir kez daha çeker.

- **Son kurgu kontrolünde** anlatım ile görüntünün uyuşmadığı bildirilirse sistem ilgili sahnenin kendi metnini ve dokuz karesini karşılaştırır. Başka sahneden alınan bir cümleyle metni değiştirme riski azalır.

- **Ardışık 3B çekimlerde** görsel denetçi, Blender’ın bir sonraki sahneye geçebilmesi için kontrolün ardından belleği bırakır.

- **Üç boyutlu teknik videolar** için Windows’ta **Bilgilendirici** ve **Teknik şema** seçenekleriyle konunu yaz. [Blender 4.5 LTS](https://www.blender.org/download/lts/4-5/) kuruluysa CueToCut dişlileri, sarkacı, krank mekanizmasını veya dört zamanlı benzinli motor kesitini bilgisayarında canlandırabilir. Kadrajı sahneye göre seçer. Bu çekimler için ComfyUI gerekmez. [Kurulum ve kapsam](DEVELOPMENT.md#yerel-üretim)

- **Öyküde ilk kare** uygun bulunmazsa istemci, oluşturduğu çizimi aynı plan ve seslendirmeyle bir kez daha dener. Kullanıcının yüklediği görüntüler ve mevcut sürümler bu işlemle değiştirilmez.

- **Hareketli sahnelerde** 16 GB veya daha az RAM bulunan Windows cihazlar Wan çıktısını küçük, örtüşen parçalar halinde karelere dönüştürür. Üretim çözünürlüğü, kare sayısı ve oynatma hızı korunur.

- **Görsel kontrolü** için 16 GB veya daha az RAM bulunan Windows cihazlarda varsayılan Qwen 3.5 4B modelinin yükü işlemci ile ekran kartı arasında paylaşılır. Metin üretiminin ayarı ve kullanıcının işlemci tercihi korunur.

- **Yerel üretim** sırasında istemci, görsel kontrolüne geçmeden önce boşta kalan ComfyUI kuyruğundaki modelin belleği bırakmasını bekler. Başka bir iş çalışıyorsa ya da sırada bekliyorsa o modele dokunmaz.
- **Öykü denetimi** anlatımı gerçek sahne metninden yeniden okur. Tekrar olarak işaretlenen çekimlerde peş peşe gelen iki hareketin bitişini karşılaştırır. Açılış kareleri bu karşılaştırmaya karışmaz.

- **Öykü kurgusunda** kısa bir cümle bittiğinde üretilen hareket kendi hızında tamamlanabilir. İlk taslakta planlanan hareket ve bitiş, seslendirmeyle birlikte çekim planına aktarılır.

- **Yeni video → Öykü** akışında, sahneye sığmayan cümleler kısaltılırken konuşma süresi yeniden ölçülür. **Codex ile planla** seçeneği her sahne için kısa bir anlatım da hazırlar. Bir sahnedeki anlatım sorunu için diğer sahnelerin metni korunur.
- **Öykü kontrolü** bir olayın eksik olduğuna karar vermeden önce son sahnedeki sonucu da inceler. İstekle çeliştiği düşünülen ayrıntıları tüm sahneler üzerinden tekrar denetler.

## 16 Aralık 2026 · Windows 0.2.99 önizlemesi

- **Sahneye özel altyazı yorumlarında** stüdyo yeni karelerde yorum yapılan sahneye odaklanır. Konum, okunabilirlik, başlık ve görüntüyle örtüşme ayrı değerlendirilir.

- **Hareketli kesitlerde** son kurgu denetimi ateşleme anını çekimin süresine göre örnekler. Seslendirmeye bağlanan hareketlerde konuşma zamanı önceliklidir.

- **Teknik metinlerin dil kontrolünde** stüdyo önce bulguları, ardından kararı ister. Anlamı değiştirmeyen farklı söyleyişlerle bilgiyi bozan dil hatalarını ayrı değerlendirir.

- **Seslendirmede** kısa ve yüksek sesler kodlamadan önce sınırlandırılır. Böylece sesin taşması yüzünden aynı sahnelerin yeniden üretilmesi riski azalır. Stüdyo son videonun sesini de ölçer.

- **Yorumları uygula** ile yalnızca altyazıyı değiştirdiğinde stüdyo ses, görüntü, metin ve süreleri eski sürümle karşılaştırır. Bunlar aynı kaldıysa yeni ve eski karelerde altyazının konumunu, okunabilirliğini ve önemli ayrıntıları kapatıp kapatmadığını inceler.

- **Codex ile planla** teknik bir çekim için aynı istekte daha kısa bir anlatım da hazırlar. İlk metin reddedilirse stüdyo bu seçeneği yalnızca eşleşen çekimde dener. Süre, kaynak ve sayı kontrollerini yeniden çalıştırır.

- **Ateşleme kesitinde** stüdyo, supabı kıvılcımın kaynağı gibi gösteren ifadeleri seslendirmeden önce durdurur. Bujiye ilişkin bir anlatımda sahnenin kendi kaynaklarını denetler.

- **Bilgilendirici videolarda** stüdyo, kaynak özetini cihazda kısaltır. Açıklamanın başındaki adımları sırasıyla korur ve mümkün olduğunda son cümleyi tamamlar.

- **Teknik şemalarda** kurgu denetimi, aynı açıdan izlenen ardışık piston hareketlerini videodan ölçer. Farklı çekimlerde konum devamlılığı ve yön değişimi doğrulandığında bir sonraki aşamayı tekrar saymaz.

- **Codex ile planla** seçeneği teknik anlatımlarda yerleşik hareketli kesitleri tanır. Uygun bir kesit seçildiğinde yerel düzenleyici aynı çekimi ve ilk anlatımı kullanır. Görüntü ve kaynak kontrolleri her sahnede çalışır.

- **Kaynaklı anlatımlarda** reddedilen bir cümleyi düzeltirken stüdyo, sayısal bilgi içermeyen hareketli sahneleri ilgili çekim ve kaynaklardan yeniden anlatır. Kalite kontrolünün önerdiği metni yeni anlatıma kopyalamaz.

- **Teknik çizimlerde** model çekim adını ses zamanlaması alanına yazarsa stüdyo, görsel tarif de katalogla tam eşleştiğinde doğru çekimi seçer. Anlatımda geçmeyen çekim adını sesle eşleştirmeye çalışmaz.

- **Art arda gelen mekanizma çizimlerinde** stüdyo, hareket kontrolünü yapan modeli sonraki çekim için en fazla 30 saniye hazır tutar. Son çekimden sonra belleği serbest bırakır.

- **Hareketin gerçekleştiği anı ararken** stüdyo ilk kareyi başlangıç olarak ayırır. İlk kareyi sonuç diye işaretleyen bir modeli aynı görüntülerle yeniden sınar. Belirsiz bir hareketi onaylamaz.

- **Son kurgu kontrolünde** stüdyo, teknik kesitlerde hareket yönüne itiraz gelirse bitmiş videonun dokuz karesini yeniden ölçer. Eksik veya yön değiştiren bir hareket için tek yön bildirmez. Seslendirme incelemesi anlamı bozan dilbilgisi sorunlarını da arar.

- **Yayın paketindeki ana videoda** ses ve görüntü aynı anda başlar. Kısa kurgularda görüntünün iki kare geç başlamasına yol açan kodlama ayarı düzeltildi.

- **Senaryo düzeltmelerinde** stüdyo önceki ve sonraki sahnenin metnini dikkate alır. Komşu cümleyi aynen tekrarlayan önerileri geri çevirir. Teknik anlatımlarda kaynakların hangi düzenek ve çalışma koşulları için geçerli olduğunu karşılaştırır.

- **Sahne kontrolünde** stüdyo aynı klibin karelerini gruplar halinde okur. Hareket ve altyazı denetimleri aynı anları inceler. Yüksek çözünürlüklü kliplerde aynı anda daha az kare işlenir.

- **Hareket kontrolü** teknik kesitlerde kurguya geçmeden önce dokuz karede pistonun konumunu ölçer. Yön bilgisini görüntü denetimine ekler. Diğer hareketler ayrı değerlendirilir.

- **Üretim sırasında** aynı sorun farklı kelimelerle geri gelse bile stüdyo dört düzeltme boyunca ilerleme kaydetmezse durur. Ulaştığı aşamayı ve son bulguları gösterir. Bir sonraki aşamaya geçtiğinde veya sorunlu sahnelerin bir bölümünü düzelttiğinde denemeye devam eder.

- **Hareket kontrolü** sırasında model görüntüde olmayan bir kare numarası verirse stüdyo aynı kareleri bir kez daha değerlendirir. Geçerli kanıt olmadan hareketi onaylamaz.

- **Açılış kontrolü** küçük mekanizma ayrıntılarını ilk iki saniyenin beş farklı anında hem tam boy hem yakından karşılaştırır. Düzeltme sırasında reddedilen kurgu da çekim seçimine girer.

- **Yerelde üret** kısa bir öyküde ölçülen anlatım süresi hedefin altında kalırsa ilave bir sahne planlayabilir. Hareketli teknik kesitlerin süresi de çizim öncesi hesaba katılır. Yarım kalan kalite raporu, taslağı onaylamadan önce bir kez daha istenir.

- **Teknik çizimlerde** motor kesiti ve yakından gösterilen piston artık yan yana. Üst ve alt altyazılar için ayrı alan var. Stüdyo, pistonun yönünü videodaki hareketten ölçer ve itiraz edilen her hareketli sahneyi ayrıntılı karelerle inceler.

- **Teknik çizim** sırasında denetim yalnızca anlatımda sorun bulursa stüdyo önce ilgili cümleleri kendi kaynaklarıyla düzeltmeyi dener. Diğer sahneleri, seçilen çizimleri ve ölçüleri korur.

- **Teknik çizim** ile 15 veya 30 saniyelik bir anlatım hazırlarken stüdyo, seçtiği kaynaklara göre önce çekimi belirler. Hazır mekanizma çizimlerinin hareketini anlatımla karşılaştırır ve kısa kaynaklardaki işlem sırasını korur.

- **Öykü** üretirken aynı sahneler üç plan denemesinde farklı sorunlarla geri dönüyorsa stüdyo ilk isteğini temel alarak yeni bir akış deneyebilir. Hazır metinler, yüklenen görüntüler ve mevcut videolara yapılan yorumlar bu değişikliğin dışında kalır.

- **Yerel stüdyo** senaryo yazımı ve ardışık kontroller sırasında yerel modeli 30 saniyeye kadar açık tutar. Öykü denetiminde hareketin sonunda görünmesi gereken sonucu da inceler.

- **Yerel stüdyo** bir öyküde sesin çekime sığmadığını ölçtüğünde önce yalnızca uzun cümleyi kısaltıp süreyi tekrar denetler. Art arda gelen sahnelerde neyin değiştiğini karşılaştırır.

- **Teknik şema** sahnelerinde eksik hareket tarifleri çizimden önce kontrol edilir. Modelin çizim yanıtı yarım kalırsa daha sade bir çizimle bir kez daha dener.

## 13 Aralık 2026 · Windows 0.2.98 önizlemesi

- **Windows kurulum paketi** ile 0.2.96’dan yükselttiğinde eski motorun değişmemiş dosyaları kaldırılır. Düzenlediğin dosyalar korunur.

- Masaüstünde bir konu yazıp **Codex ile planla** seçeneğine tıklayabilirsin. Yalnızca onayladığın konu ve seçimler Codex’e gönderilir. Çekim planı yerel kontrollerden geçer. Codex CLI oturumu ve Ollama gerekir. **Yerelde üret** harici asistan kullanmaz.

- **Üretim hazırlığı → Grafikler** ile HyperFrames’i açarak teknik çizimleri ve ölçülü karşılaştırmaları cihazında hareketlendirebilirsin. Node.js 22.19 veya üstü ve Chrome ya da Edge gerekir. Standart grafiklere aynı yerden dönebilirsin.

## 13 Aralık 2026 · Windows 0.2.97 önizlemesi

- Masaüstünde **Bilgilendirici** türünde **Stüdyo seçsin**, **Teknik şema** veya **Belgesel** tarzını seçtiğinde görsel modelleri hazır olmasa da izinli kaynaklar ve çizimlerle çalışabilirsin. Doğrulanamayan ölçülerin hangi sahnede olduğunu görebilirsin.

- **Üretim hazırlığı → Yeni görüntü** bölümünde bilgisayarına önerilen paketi görebilir, görsel ve hareket dosyalarını ayrı indirebilirsin. İndirme öncesinde gereken alanı ve kalan dosyaları kontrol edebilirsin.

- **Üretim hazırlığı → Bileşenleri kur** adımında yalnızca masaüstünde gereken paketler kurulur. Bilgisayarını Cloud’a bağlamak için veritabanı sürücüsü indirmen gerekmez. Mevcut projelerin ve seçtiğin üretim klasörü korunur.

- Windows, öykülerde karakterin son karede kaybolduğu veya ölçeğinin değiştiği durumları ayrıca inceler. Yüzün yeri belirsizse altyazıyı kendiliğinden taşımaz. Kanalında otomatik yayın açıksa çözülemeyen şüpheler inceleme için bekler.

- Arşivden geri yüklediğinde önceki sürümün konuşma kayıtlarını ve kelime zamanlarını da kullanabilirsin. Windows sahne kaynaklarını, seçilen yorumları ve korunan sahneleri denetler. Doğrulama başarısızsa yerel kopyayı korur. Eski yedeklere sonradan eksik ses eklenmez.

- Sürüm ve güncelleme ekranında indirilen kurulumun dosya özeti ve Windows yayıncı imzası ayrı görünür. Geçersiz imzada hazırlık durur. İmzasız önizlemeler açıkça belirtilir. Taşınabilir ZIP için yalnızca arşivin özeti denetlenir.

- Yorumları uygularken korumaya aldığın sahnelerin kaynakları ve kurgu ayarları denetleniyor. Önceki ses bulunamazsa işlem yeni ses üretmeden duruyor. Kalite raporunda eski sürümler için hangi karşılaştırmaların eksik kaldığını görebilirsin.

- **Altyazı yerleşimi** yeni çalışmalarda yüz, gösterilen parça ve grafiklerin konumunu tahmin eder. Instagram ve TikTok için diğer konum uygunsa yazıyı sahne boyunca aynı yerde tutarak taşır. Açıkça istediğin konumlar ve önceki sürümdeki tercihler korunur.

- **Sahne yorumu → Ses** bölümünden atölye uğultusu, ahşap vuruşu, mandal veya kısa bir geçiş sesi isteyebilirsin. İki yeni fon müziği, mekanik ritim ve yavaş akış seçeneklerini ekler. Yalnızca anlatıcı istediğinde müzik ve efektler kapatılabilir. Paketli kayıtların bütünlüğü kullanılmadan önce kontrol edilir.

- **Taslak dosyaları → Anlatım kaydını hazırla** ile yerel konuşma çözümlemesini kurduğunda Windows, bitmiş videonun sesini senaryoyu göstermeden dinler. İsim, model kodu, sayı ve ölçüleri zamanlarıyla karşılaştırır. Eşleşmeyen sözleri dinleyebilmen için işaretler. Model eksikse kendiliğinden indirme yapmaz.

- **Senaryo kontrolü** otomatik yazılan cümleleri konuşma dili ve bilgi yoğunluğu açısından inceler. Aynı cümlede üç farklı ölçü birimi veya duraksız 26 sözcüğü aşan bir bölüm varsa o sahne tekrar yazılır. **Üretim kaydı** EMA Lightning’in okuma hızını, durakları, eylem anındaki ses düzeyini ve kanal sözlüğünün kaç kez kullanıldığını gösterir.

- Aynı yatay klibi birden fazla sahnede kullanırken dikey kadraja daha fazla ayrıntı kalır. **Üretim kaydında** her sahnenin kaynak boyutunu, kadraja giren piksel sayısını ve en yüksek büyütmeyi görebilirsin. Wikimedia Commons aramalarında daha büyük görsel istenir.

- **Stüdyo → Görsel tarz** bölümünde bilgisayarında aynı kanal, video türü ve süreyle tamamlanmış örnekleri inceleyebilirsin. Örnekli tarzın üzerine geldiğinde kullanım alanı, süre ve klibin sahne zamanı görünür. **Klibi aç** ile doğrulanmış yerel videoyu oynatıcıda açabilirsin. Tek kayıtta son üretim süresi, en az üç benzer işte tahmin gösterilir.

- **Teknik şema** tarzındaki bilgi videolarında karşılaştırma, ortak uzunluk ölçeği, dairesel boru kesiti ve yıllara göre değişim için ölçüler sahnenin doğrulanmış kaynaklarından hesaplanır. Farklı birimler, ters çaplar veya kaynağı belirsiz yıl ve değer çiftleri düzeltmeye döner. Kalite raporunda hangi sahnelerde ölçülü çizim kullanıldığını görebilirsin.

- **Sahne akışı** bölümünde her planın anlatıma katkısını görebilirsin. Windows, çekim öncesinde yazılı planı ve kurgu sonunda sessiz görüntü gözlemlerini ayrı değerlendirir. Yeni bir ayrıntı göstermeyen tekrarlar ve tek plana sıkışan ilgisiz konular için sahne numarasıyla düzeltme ister.

- **İlk iki saniye** için kalite raporuna sessiz açılış kontrolü eklendi. Yeni kurguda beş kare ses ve altyazı olmadan incelenir. Öyküde olay seçilemiyorsa veya ürün incelemesi yanlış modelle açılıyorsa düzeltme istenir. Gözlem üretim kaydında görülebilir.

- **Bilgi videosu** için Cloud’dan gelen kaynaklar seçilirken Windows izni, konuyu ve dosyanın değişip değişmediğini kontrol eder. Son iki projeden aynı dosya başka adreste karşısına çıkarsa başka bir aday dener. Internet Archive kayıtları da desteklenir.

- **Bilgilendirici projeler** için anlatımdaki sayı, ölçü birimi ve yıllar sahnenin kendi kaynaklarıyla karşılaştırılır. Uyuşmazlık varsa kurgu öncesinde düzeltme istenir. Kurgu bitince anlatım ve kaynak bağlantısı tekrar denetlenir.

- **Bilgilendirici projelerde** Windows resmî ürün veya üretici adresini Wikidata’dan arar. Bulduğu yayıncı sayfasında geçen ifadeleri kontrol eder. Dizin eşleşmesi yoksa yerel yazım modelinden sayfa adresi istemez.
- **Görüntü araması ve sahne yorumları** açıkça sürüş çekimi istediğinde fotoğrafı eler. Belirtilen model, yıl ve kaynak türü kurgu sırasında ve otomatik yayın denetiminde tekrar karşılaştırılır. Yeniden kullanılan kliplerde de istenen hareket kontrol edilir.

- **Üretim durumunda** kaç sahnenin görüntüsünün hazır olduğunu ve önceki sürümden hangi kaynakların korunduğunu görebilirsin.
- **Kalite düzeltmeleri** tekrarlanan hareket sorunlarında uygun sahneler için daha yalın bir açı ister. Aynı engel üç denemede de sürerse veya ölçülen tekrar süresi kalan zamanı aşıyorsa iş durur. Son bulgu ve durma nedeni proje ekranında görünür.

- **Kütüphane ve Üretim hazırlığı** klip izleme, mevcut medyayla kurgu ve yeni görüntü üretimi için gerekenleri ayrı gösterir. Kurulu yazım modeli varsayılan Ollama servisinde görünmezse Windows, Qwen 3.5 4B dosyalarını kontrol eder ve iş sırasında ayrı bir yerel bağlantıyla kullanabilir.
- **Mevcut medyayla üret** seçeneğinde projeye eklenmiş fotoğraf ve klipler kullanılabilir. Yalnızca altyazı veya ses düzeniyle ilgili yorumlarda sahne kaynakları korunur. Bu işler için ComfyUI ve görüntü modelleri gerekmez. Yerel yazım, ses ve video araçlarının hazır olması gerekir.

- **Yerel stüdyo** konuyu yazarken Öykü veya Bilgilendirici türünü önerir. Elle seçtiğin tür korunur. Kaynak araştırması gereken iş çevrimdışıyken sırada bekler.
- **Görüntü denetimi** altyazı eklenmeden önce her çekimden beş kareyi senaryoyu göstermeden inceler. Karakterin ölçeği sahneler arasında doğrulanamadığında yeniden inceleme ister. Hareket gerektiren açılışlarda ve zamanlanmış eylemlerde uzun donmalar daha erken yakalanır.
- **Üretim hazırlığı → Bilgisayar bilgileri** son denemenin en uzun aşamasını, tekrarların süresini, model ve medya işlemlerini, bellek ve disk ölçümlerini gösterir. Geçici dosya diskinde de boş alan kontrol edilir.
- **Üretim hazırlığı** görsel modellerin toplam boyutunu gösterir. Kalan indirme ve üretim için boş alanı ayrı kontrol eder. Süreye bağlı tahmini alan yetmiyorsa kuyruk bekler. Yayın paketi yazılmadan önce gerçek dosya boyutlarıyla yeniden denetlenir.
- **Görüntü denetimi** kaybolup geri gelen bir nesne işaretlendiğinde o anın çevresindeki dokuz kareyi inceler. Tek sorun yapay zekâyla oluşturulan bir çekimse önce yalnız o çekimin hareketini tekrar dener. Katalogdaki görselin dosya özeti ve lisans kanıtı eşleşmiyorsa otomatik paylaşım için inceleme ister.
- **Öykü denetiminde** her çekimin beklenen sonucu ile altyazısız görüntüde görülenler ayrı kaydedilir. Bir nesneye uzanmak, onu yakaladığını doğrulamaya yetmez. Önceki sahnelerle kıyafet, mekân, nesne ve tutan el karşılaştırılır. Doğrulanamayan eylem veya devamlılık otomatik paylaşımı bekletir.
- **Yerel öykülerde** hazır metin veya medya yoksa 15 saniye için 4–5, 30 saniye için 6–8 sahne seçilebilir. Görüntü hazırlanmadan önce sesli plan ölçülür. Bir replik hareketi fazla yavaşlatacaksa aynı sahne için daha kısa bir anlatım istenir. Ağır çekim isteği korunur.
- **Üretim kaydında** sahne süresi, konuşma süresi ve kaynak çekimin uzunluğu ayrı görünür. Hareket için iki farklı kare saptandığında gözlenen zaman aralığı da kaydedilir. Tek karede görülen sonuç, zamanlanmış bir eylemi otomatik yayına uygun saymaya yetmez.
- **Yerel öykü üretimi** art arda gelen senaryo kontrollerinde aynı modeli bellekte kısa süre tutarak tekrar yükleme süresini azaltır.
- **Bilgilendirici videolarda** tek bir ürün modeli ve yılı belirttiğinde senaryo bu bilgileri korur. Hazır ses veya metin kullanırsan tam ad başlıkta denetlenir. Gerçek dış çekim istediğinde, örneğin yalnız iç mekanizma için çizime izin verdiğinde, kurgu bu ayrımı gözetir. Katalogdan alınan dış çekimde ad ve yıl kaydı eşleşmelidir.
- **Fikirler** için en fazla üç öneri yerel cihazda incelenir. Araştırma gerektiğinde kısa konu ifadesiyle Wikipedia ve Wikimedia Commons taranır. Türkçe terimle görsel bulunamazsa aynı konunun İngilizce başlığı da denenir. Ürün modeli içeren sorgular genişletilmez.

## 13 Aralık 2026 · Cloud güncellemesi

- [Giriş yap](https://cuetocut.baydoganmirac.net/#giris) ve [Kayıt ol](https://cuetocut.baydoganmirac.net/#kayit) adımlarında e-postana gelen 6 haneli kodla devam edebilirsin. Kod 5 dakika geçerli. Yeni hesabın ilk doğrulamada açılır.
- Mevcut projelerin için önce **Eski kullanıcı adımla giriş yap** seçeneğini kullan. **Profil → E-posta ile girişe geç** ile adresini doğruladığında projelerin ve cihazların korunur, eski parolan ve kurtarma kodun geçersiz olur.
- E-posta ile açtığın hesabını silmek için **Profil → Veriler ve gizlilik** bölümünden ayrı bir doğrulama kodu isteyebilirsin.

## 12 Aralık 2026 · macOS 0.2.96 önizlemesi

[Mac için indir (.dmg)](https://github.com/BaydoganMirac/cuetocut/releases/download/v0.2.96-preview/CueToCut-0.2.96-macOS-arm64.dmg) · [Sürüm notları ve SHA-256 dosyaları](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.96-preview)

- **Apple Silicon işlemcili Mac** için CueToCut disk görüntüsünü aç. [Masaüstü indirmelerinde](README.md) Mac ve Windows paketleriyle ilk bağlantı adımlarını birlikte bulabilirsin.

## 12 Aralık 2026 · Windows 0.2.96 önizlemesi

[Vitrin kurulum paketi](https://github.com/BaydoganMirac/cuetocut/releases/download/v0.2.96-preview/CueToCut-Setup-0.2.96-x64.exe) · [Taşınabilir ZIP](https://github.com/BaydoganMirac/cuetocut/releases/download/v0.2.96-preview/CueToCut-Portable-0.2.96-x64.zip) · [Sürüm notları ve SHA-256 dosyaları](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.96-preview)

- **Bilgisayarını Vitrin’den bağla.** İlk açılışta **Tarayıcıdan kod al** ile [Cloud panelini](https://cuetocut.baydoganmirac.net/#bilgisayari-bagla) aç. Tek kullanımlık kodu Windows’a yapıştır. Eksik veya geçersiz bir kodu göndermeden önce görebilirsin.
- **Tarzı kapakta gör.** **Klipler** sekmesinde aynı sahnenin on yorumunu karşılaştır. Küçük görsellere tıkla veya odaktayken sağ ve sol ok tuşlarını kullan. **Bu tarzla devam et** seçiminle yerel stüdyoyu açar. Var olan taslağının tarzı sen değiştirene kadar korunur.
- **Yerel stüdyoda fikrini düzenle.** Konu alanındaki değişiklikleri geri alabilir, Tab ile tarz seçimine geçebilir ve geniş pencerede görseli taslağın yanında inceleyebilirsin. Dar pencerede **Görsel tarz** tüm örnekleri açar. Kapak geçişleri Windows’un hareket tercihine uyar.
- **Klibi incelemeye ekle.** **Klipler** sekmesinde MP4 dosyasını bırak veya **MP4 seç** ile aç. Klip adını onaylamadan önce **Kliplere dön** ile dosyayı silmeden seçimden çıkabilirsin. Tarayıcıdan izlerken Windows uygulamasını açık tut.
- **Bilgisayarını yönet.** Üretim için eksik bileşen varsa **Üretim hazırlığını aç** ile kuruluma geç. **Bilgisayarım** sekmesinde çalışma ayarlarını, depolamayı, proje arşivini, güncellemeleri ve bağlantıyı bulabilirsin.

## 12 Aralık 2026 · Cloud güncellemesi

[Vitrin’i aç](https://cuetocut.baydoganmirac.net/)

### Ana sayfa ve hesap

- [Ana sayfada](https://cuetocut.baydoganmirac.net/) konunu yaz veya bir afiş seçip **Fikir öner** düğmesine bas. 15 ya da 30 saniyeyi seç. **Fikrimi geliştir** ile üç sahnelik örnek akışı incele.
- **Giriş yap** ve **Kayıt ol** aynı sayfada açılır. Giriş yaptığında konun ve seçtiğin süre **Yeni video** formuna taşınır. İlk kez hesap açıyorsan önce kanalını oluşturursun. Üretim, formu onayladığında başlar.
- Girişten sonra proje listesinin açılmasını engelleyen hata giderildi.

### Kanal değerlendirmesi ve otomatik üretim

- Kanal değerlendirmesi → Açılışları karşılaştır bölümünde benzer konuları işleyen iki farklı projenin ilk cümlelerini, sürelerini ve ortak ölçümlerini yan yana görebilirsin. Instagram ve TikTok ayrı değerlendirilir. Karşılaştırma için aynı hesapta, yayından 72–84 saat sonra alınmış iki ölçüm gerekir. Proje adına dokunarak ilgili sürüme geçebilirsin.
- Kanal bağlantılarında Instagram yayınlarını, TikTok gelen kutusundaki taslakları ve doğrulanan paylaşımları ayrı görebilirsin. Planlı Reels için son 15 dakikada izin, cihaz ve dosya erişimi kontrol edilir. Sonucu ve varsa gereken işlemi yayın paketinde bulabilirsin.
- Kanal değerlendirmesi → Otomatik üretim’de gözetimli prova başlatabilirsin. İlk sürümü Yorumlar’da değerlendirene kadar kanal bekler. Son 10 işte 8 teslim ve 7 ilk sürüm kabulü sağlandığında karar beklemeden üretime geçmeyi sen seçersin. Instagram paylaşımı için ayrıca izin vermen gerekir.
- Kanal tercihleri → Kayıtlı tercihler’de aynı tercihin uygulandığı ilk beş ayrı projeyi inceleyebilirsin. Sahneyi açıp **Uygun** veya **Aynı sorun var** seçimiyle otomatik gözlemi değerlendirebilir, seçime tekrar basarak geri alabilirsin. Tercihi düzenlediğinde ölçüm yenilenir.
- **Fikir panosu** yazılı kaynak ve görsel adayı bulunup bulunmadığını gösterir. Otomatik seçim, benzer içerikleri ve ön denetimi geçemeyen önerileri atlar. Konuyu kendin girdiğinde seçimin korunur. Bu denetim için yeni Windows istemcisi gerekir.

### Kaynaklar ve üretim sırası

- **Yeni video → Görünüm** adımında kapak ve hareketli örnek ayrıldı. Seçili bilgisayarda denetimden geçen tarzların örnek sahnelerini cihazdan izleyebilirsin. **Tüm tarzları göster** ile diğer tarzları da açabilirsin. Örnekler bu özelliği destekleyen Windows sürümüyle tamamlanmış işlerden gelir. Herhangi bir tarzın ölçümü yoksa tahmin verilmez.
- **Kanallar → Kaynaklar** bölümünde önceki görüntüleri konu, model, görüntü ve plan türü, son kullanım tarihi ve proje sayısıyla ara. Yeni bilgi videolarında uygun kaynaklar otomatik önerilir. Son iki projede kullanılan görüntülere ara verilir. Dosya geçmişi için güncel Windows uygulaması gerekir.
- **Proje ayrıntıları → Kaynaklar** bölümünde sayısal bilgi içeren cümleyi ve kaynaktaki ifadeyi birlikte inceleyebilirsin. Zaman düğmesi ilgili sahneye gider. Yeni Windows sürümünden gelen kayıtlar yayın paketine de eklenir.
- **Proje → Görüntü araması** arama nedeniyle duran işlerde her kaynağın erişim durumunu ve Windows’un bildirebildiği sayıları gösterir. İzleme sayfası, uygun aday ve açılabilen dosya ayrı görünür. Model, yıl veya dosya türü yüzünden elenenler ayrıca belirtilir.
- **Proje ekranı** aynı bilgisayarda son 60 günde biten en az üç benzer iş varsa kalan süreyi aralık olarak gösterir. Süre aşıldığında son bildirilen aşama görünür. Duraklatma, ek süre ve bağlantı sorunlarında tahmin gizlenir.
- **Üretim sırası** yeni görüntü hazırlayamayan Windows cihazına, desteklediği dilde mevcut medyalı projeler ve yalnızca ses veya altyazı düzeni isteyen yorumlar gönderebilir. Hazırlık durumunun görünmesi için güncel Windows istemcisi gerekir.
- **Yeni video** konuya göre video türü önerir. Öneriyi değiştirebilirsin. Windows’ta başlatılan bilgilendirici projeler de aynı türle eşitlenir.

### Sahne kontrolü, revizyon ve arşiv

- Proje → Sahneler’de **Görüntüyü koru** veya **Sesi koru** ile sonraki revizyonda korunacak bölümleri seçebilirsin. Yorumlar sekmesi çakışan sahneyi gösterir. Bağlantı kesilirse aynı isteği seçimlerinle yeniden gönderebilirsin. Korunan işler için Windows uygulamasının güncel olması gerekir.
- **Proje → Ayrıntılar → Kalite raporu** bölümünden altyazının hangi sahnede taşındığını ve olası çakışmaları görebilirsin. Sahne zamanına dokunarak görüntüyü inceleyebilirsin. Çözülemeyen çakışma veya geçersiz konum ölçümü otomatik Instagram paylaşımını durdurur.
- **Proje → Ayrıntılar → Kalite raporu** bölümündeki **Dinle** düğmesi, doğrulanamayan ifadenin hemen öncesine gider. Aynı andaki ifadeler bir düğmede toplanır. Ses denetimi eksikse veya işaretli sözler varsa otomatik Instagram paylaşımı durur. Kaydı dinleyerek değerlendirebilirsin.
- **Proje → Kalite raporu → Kadrajda kalan görüntü** bölümünde hangi sahnenin büyütüldüğünü, kadraja giren piksel sayısını ve fotoğrafta ön planın boyutunu inceleyebilirsin. Sahnenin süresine dokunarak o ana gidebilirsin. Bu ölçüm yeni Windows sürümüyle hazırlanmış kayıtlarda görünür.
- **Proje → Kalite raporu** yeni Windows istemcisinin eylem, görsel devamlılık veya kaynak konusunda işaretlediği sahneleri gösterir. Denetim raporu eksikse veya inceleme gerekiyorsa otomatik Instagram paylaşımı durur. Mevcut Windows önizlemesi bu raporu göndermez.
- **Sürüm karşılaştırması** her yorumun altında değişen alanları gösterir. Aynı sahnede iki farklı yorum tek değişiklikle eşleştiğinde her iki talebi ayrı ayrı incelemeye bırakır. Açık bir görüntü veya kaynak bulgusu varsa ilgili yorumu kapatmaz. **Bu yorumu karşılaştır** iki sürümdeki aynı sahnenin ilgili saniyesine gider. O an kesilmişse önceki sürüme yönlendirir.
- Proje arşivi artık her revizyonda kullanılan yorumları ve koruma seçimlerini de saklar. Yedek alınırken kayıtlar değiştiyse veya güncelliği doğrulanmadıysa Cloud yerel dosyaları kaldırma isteğini reddeder.

### Stüdyo ve yeni video

- **Stüdyo’da sıradaki işini gör.** İlk girişte fikrini doğrudan yazabilirsin. Projen varsa kapaklar arasında gezerek yorumlara, son sürüme veya yarım kalan taslağa ulaşabilirsin.
- **Fikrini ana ekranda başlat.** Stüdyo’da bir konu yaz, aynı sahnenin on farklı yorumundan birini seç ve **Fikrimi geliştir** ile devam et. İlk kanalını oluştururken konu ve tarz korunur. Seçtiğin görünümü proje ayarlarında büyütüp inceleyebilirsin.
- **Senaryonun süreye uygunluğunu yazarken gör.** Yeni video ekranına hazır metin girdiğinde kelime sayısı, hedef süreye uygunluk ve gerekiyorsa önerilen düzeltme görünür.
- **Yeni video’da tamamladığın adıma dön.** Özeti incelerken Konu veya Görünüm adımını seçip ayarlarını değiştirebilirsin. Yaptığın diğer seçimler korunur.
- **Yarım kalan işe dön.** Stüdyo’daki **İlgini bekleyenler** bölümünden açık yorumlara, duran işlere ve taslaklara ulaşabilirsin. Yeni bir fikirden vazgeçtiğinde önceki düzenlemeni aynı sekmede sürdürebilirsin.
- **Telefonda yeni video ayarlarını tamamla.** Uzun formlarda ilerleme ve kaydetme düğmeleri ekranın altında erişilebilir kalır. İncelemede videoyu kapaktan oynatabilir, sahneye yorum bırakabilirsin.

### Proje incelemesi

- **Projeler’den bir video açıp aynı ekranda incele.** Masaüstünde videonun yanındaki, telefonda hemen altındaki **Yorumlar**, **Sahneler**, **Yayın** ve **Ayrıntılar** sekmeleri arasında geçiş yapabilirsin. Sekme değiştirirken yorum taslağın ve seçtiğin zaman aralığı korunur. Sahneler sekmesi sahne bilgisi bulunan sürümlerde görünür.
- **Sahneye veya belirli bir ana yorum bırak.** Zaman çizelgesinde bir sahne seç, **Yorum yaz** ile o saniyeyi işaretle. Sahnenin tamamı için **Sahneler** sekmesinde ilgili sahnenin **Yorum yaz** düğmesini kullan. Kurgu izleri seçtiğin sahneye göre güncellenir.
- **Sahneyi doğrudan aç.** Proje kapağından incelemeye geç. Boşluk tuşuyla oynatmayı başlat, numaralı şeritten bir sahne seç ve o sahneye yorum bırak. Geniş ekranda sahneler ve yorumlar videonun yanında açılır.
- **Üretimi takip et.** İlk sürüm hazırlanırken proje ekranından üretim sırasına geçebilirsin. **Üretim geçmişi** önceki denemeleri ve varsa hata ayrıntılarını gösterir. Projenin adını, ekibini ve arşiv tercihlerini **Proje ayarları** üzerinden yönetebilirsin.
- **Projelerine döndüğünde güncel durumu gör.** Üretim sırasından Projeler’e geçtiğinde liste hemen yenilenir. Taslağı yeniden açtığında Windows’tan eklediğin dosyaları **Konu ve kanal → Görsel, ses veya klip ekle** bölümünde görebilirsin.

### Takvim ve yayın

- **Takvimde tek bir güne odaklan.** Projeler → İçerik takvimi’nde kayıt olan bir günü seçerek o günün planını görebilirsin. Aynı güne tekrar dokunarak haftanın tamamına dön. Fikir panon boşsa doğrudan panodan fikir aramaya başlayabilirsin.
- **Üretimi ve yayını ayrı izle.** **Bilgisayarlar** sekmesinden bilgisayarın bağlantısını ve üretime hazır olup olmadığını kontrol et. **Projeler → Yayında** Instagram ve TikTok paylaşımlarını birlikte gösterir. TikTok gelen kutusundaki taslaklar bu listeye girmez.
- **Dar ekranda proje durumlarını karşılaştır.** Her projenin altında iki platformun yayın bilgilerini görebilirsin. Yönetim panelinde işlem geçmişinin tamamını tablonun içinde yatay kaydırarak okuyabilirsin.
- **Telefonda yorumları, yayın dosyalarını ve hesap ayarlarını yönet.** Kısa işlemler ekranın altında açılır. Yayın paketinde proje adını ve indirilebilir dosyaları, bildirimlerde en son gelişmeleri önce görürsün.

### Gezinme ve hesap

- **Beş bölüm arasında geçiş yap.** Stüdyo, Projeler, Üretim, Kanallar ve Bilgisayarlar ayrı sekmelerde açılır. Telefonda sekmeleri ekranın altında bulabilirsin. Bağlı bilgisayarlarını görmek için **Cihazlar**’a dokun. Tarayıcının geri tuşuyla önceki bölüme dönebilir, sayfayı yenilediğinde aynı bölümden devam edebilirsin.
- **Hesabına dön veya kayıt öncesinde tarzları incele.** Giriş penceresinden parolanı yenileyebilir, ana sayfadaki **Görsel tarzlar nasıl görünüyor?** bölümünden örnekleri karşılaştırabilirsin.
- **Profilini sağ üstten aç.** Açık, koyu veya sistem temasını önizlemelerden seç. Aynı tarayıcıda giriş, inceleme ve yardım sayfaları da bu tercihi kullanır.
- **Hesabını yönet.** Profilinden açık oturumlarını ve kurtarma kodunun durumunu görebilir, parolanı değiştirebilirsin. Hesap verilerini indirme ve hesabı silme seçenekleri **Veriler ve gizlilik** bölümünde.

## 10 Aralık 2026 · Windows 0.2.95 önizlemesi

- **Yerel klibi eklemeden önce gör.** **Klipler → MP4 seç** ile dosyayı seçtiğinde, video araçları hazırsa CueToCut ilk kareyi bilgisayarda gösterir. Klip ekleme ve yerel üretim durumu aynı ekranda ayrı bölümlerde görünür. Üst menü ikonları kliplere, stüdyoya, hazırlığa ve taslak dosyalarına ulaşmayı kolaylaştırır.

- **Windows’ta sıradaki adımı kolayca bul.** İlk açılışta tarayıcıdan bağlantı kodu alabilir ve kodu aynı ekranda doğrulayabilirsin. Bağlandıktan sonra üst menüden **Klipler**, **Yerel stüdyo**, **Üretim hazırlığı** ve **Taslak dosyaları** arasında geç. **Klipler**, dosya seçtiğinde ad alanını açar. Küçük pencerelerde klavyeyle geçilen denetimler kaydırılarak görünür kalır.

- **Yerel sırada Cloud’un onaylamadığı işi gör.** **Yerel stüdyo**, Cloud’un neden reddettiğini ilgili işin altında gösterir. Proje dosyaları korunur ve sıradaki uygun iş ilerleyebilir. Tamamlanmış klibin kaydı sırasında bağlantı kesilirse klip eşitleme sırasını korur.

- **Dosya kaydı bitene kadar güvenle kapat.** **Taslak dosyaları** ekranında dosya eklerken veya **Dosyayı onar** işlemi sürerken CueToCut sonucu bekler. İşlem tamamlanınca pencere kapanır. Bir sorun çıkarsa açıklamayı görüp aynı ekrandan yeniden deneyebilirsin.

- **Wikimedia görsellerinin izin kaydını doğrula.** Otomatik arama, görseli kendi dosya sayfasına bağlar ve lisans adını bağlantısıyla karşılaştırır. Dosyada özel bir atıf varsa o atıf **Ayrıntılar → Kaynaklar** bölümüne aktarılır. Eski bir üretime devam ederken kayıtlı Wikimedia izinleri yeniden denetlenir.

- **Kalite denetiminde takılan sahneleri gör.** Windows, duruş ve süre sınırı raporlarında üretimi engelleyen bulguları sahne numarası ve varsa ölçülen zaman aralığıyla Cloud’a iletir. Proje ekranında neden durduğunu okuyup sonraki denemeye karar verebilirsin.

- **Eksik üretim dosyasını aynı kopyadan onar.** **Taslak dosyaları** ekranında duran projeyi seçip **Dosyayı onar** ile dosyanın sağlam bir kopyasını göster. CueToCut içeriğin onaylanan dosyayla birebir eşleştiğini doğrular. Ardından Cloud’da **Yeniden dene** ile aynı projeden devam edebilirsin. Güncel Cloud dağıtımı gerekir.

Temiz kurulum, 0.2.94’ten yükseltme, geri dönüş ve geçici Cloud’a hazır klip aktarımı doğrulandı. Kurulum paketi imzasızdır. [Windows 0.2.95 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.95-preview)

## 9 Aralık 2026 · Windows 0.2.94 önizlemesi

- **Üretim durduğunda son adımları kaybetme.** Windows, son denenen üretim adımlarını kaydeder ve bağlantı geldiğinde Cloud’a iletir. Güncel Cloud panelinde proje ekranından ve **Üretim geçmişi** bölümünden okuyabilirsin.

- **Kurulu üretim araçlarını CueToCut’tan aç.** **Üretim hazırlığı**, Başlat menüsünde bulduğu Ollama ve ComfyUI için açma düğmesi gösterir. Uygulama hazır olduğunda **Yeniden denetle** ile kuruluma devam edebilirsin. Kısayol bulunamazsa kurulum bağlantısı görünür.

Temiz kurulum, 0.2.93’ten yükseltme, geri dönüş ve geçici Cloud’da mevcut klibi cihazdan izleme doğrulandı. Kurulum paketi imzasızdır. Duruş adımlarının tarayıcıda görünmesi güncel Cloud dağıtımını gerektirir. [Windows 0.2.94 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.94-preview)

## 9 Aralık 2026 · Windows 0.2.93 önizlemesi

- **Yerel stüdyoda kaldığın taslağa dön.** Windows’ta konu, kullandığın senaryo, süre, görsel tarz ve dosya seçimlerin otomatik kaydedilir. CueToCut’u yeniden açınca **Yerel stüdyo** aynı taslağı gösterir. Kuyruğa ekleme yarıda kesilirse uygulama aynı işin kaydını kontrol eder.

Çevrimdışı taslak, kapanış, kesilen dosya kopyası ve kuyruk kaydı sınandı. Temiz kurulum, 0.2.92’den yükseltme ve geri dönüş doğrulandı. Kurulum paketi imzasızdır. [Windows 0.2.93 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.93-preview)

## 8 Aralık 2026 · Windows 0.2.92 önizlemesi

- **Görsel tarzı örnek karelerden seç.** Windows’ta **Yerel stüdyo → Görsel tarz** ile aynı sahnenin on farklı tarzını karşılaştır. Bu videoya bir tarz seç, **Stüdyo seçsin** ile kararı konuya bırak veya kanalın ayarına dön. Galeri ve seçim çevrimdışı çalışır.

Temiz kurulum, 0.2.91’den yükseltme ve geri dönüş, çevrimdışı tarz seçimi ve mevcut klibi canlı panelde izleme sınandı. Kurulum paketi imzasızdır. [Windows 0.2.92 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.92-preview)

## 8 Aralık 2026 · Windows 0.2.91 önizlemesi

- **Duraklatma yeniden açılışta korunur.** Windows’ta **Üretimi duraklat**’ı seçtiğinde bu bilgisayar, CueToCut yeniden açıldığında da sıradan iş almaz. **Üretime devam et** ile sıraya dönebilirsin. Bilgisayar bağlıyken mevcut klipler Cloud’da izlenebilir.

- **Klip kaydı tamamlanınca CueToCut kapanır.** **Klip ekle** veya **Dosyayı bul** işlemi sürerken pencereyi kapatırsan CueToCut kaydın tamamlanmasını bekler. Dosya okunamazsa hata ekranda kalır ve tekrar deneyebilirsin.

Temiz kurulum, 0.2.90’dan yükseltme ve geri dönüş ile canlı panelde mevcut klibi oynatma sınandı. Kurulum paketi imzasızdır. [Windows 0.2.91 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.91-preview)

## 8 Aralık 2026 · Windows 0.2.90 önizlemesi

- **Üretim hazırlığı sürerken klip ekle.** İndirme veya kurulum devam ederken **Üretim hazırlığı → Klipler** yoluyla mevcut bir MP4 ekleyebilir ve **Cloud’da izle** ile tarayıcıda açabilirsin. İlerlemeyi görmek veya işlemi durdurmak için **Üretim hazırlığı** ekranına dön.

- **Duran görsel işlemin temizliği kendiliğinden sürer.** ComfyUI yanıt vermezse CueToCut, eski görsel işin temizliğini aynı yerel bağlantı üzerinden arka planda yeniden dener. Uygulamayı yeniden açtığında bu işlem devam eder. ComfyUI kuyruğu boşaldığında CueToCut belleğin boşaltılmasını ister.

Temiz kurulum, 0.2.89’dan yükseltme, geri dönüş, kaldırma ve mevcut klibi canlı HTTPS panelinde oynatma sınandı. Kurulum paketi imzasızdır. [Windows 0.2.90 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.90-preview)

## 8 Aralık 2026 · Windows 0.2.89 önizlemesi

- **Kurulum hatasını hazırlık ekranında gör.** Bir bileşen veya model kurulamadığında **Üretim hazırlığı** sorunu ve yeniden deneme adımını gösterir. Yeniden başlattığında kart o anki ilerlemeyi gösterir.

- **Türkçe ses modelini üretim diskinde sakla.** **Üretim hazırlığı → Türkçe ses modelini indir** seçeneği yaklaşık 35 MB’lık EMA Lightning dosyalarını **Depolama** ekranında seçtiğin diske kaydeder ve doğrular. Üretim klasörünü taşıdığında model dosyaları da taşınır. Daha önce indirdiğin model dosyaları doğrulanabiliyorsa tekrar kullanılır.

Temiz kurulum, 0.2.88’den yükseltme, önceki sürüme dönüş, kaldırma ve canlı HTTPS panelinde mevcut klibi oynatma sınandı. Kurulum paketi imzasızdır. [Windows 0.2.89 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.89-preview)

## 8 Aralık 2026 · Windows 0.2.88 önizlemesi

- **Kuruluma geçerken açık işini tamamla.** **Sürüm ve güncelleme** ekranında kurulum dosyanı doğrula ve **Kurulum için kapat**’ı seç. CueToCut yeni iş almadan süren işlemin bitmesini bekler, dosyayı tekrar kontrol eder ve klasörünü açar. Beklerken vazgeçebilirsin.

- **Üretim hazırlığını durdur.** **Üretim hazırlığı** ekranında bileşen kurulumunu veya Türkçe ses modeli indirmesini durdurup daha sonra tekrar başlatabilirsin. Hazırlık sırasında uygulamayı kapatırsan CueToCut işlem durana kadar bekler.

Temiz kurulum, 0.2.87’den yükseltme, önceki sürüme dönüş, kaldırma ve canlı HTTPS panelinde mevcut klibi oynatma sınandı. Kurulum paketi imzasızdır. [Windows 0.2.88 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.88-preview)

## 8 Aralık 2026 · Windows 0.2.87 önizlemesi

- **Bağlantı koduna uygulamadan git.** İlk açılışta **Tarayıcıdan kod al** düğmesi kod ekranını açar. Hesap açman veya giriş yapman gerekiyorsa ekran oturum açınca devam eder.

- **Arşiv hazırlanırken proje kayıtları değişirse dosyalarını koru.** **Depolama → Proje arşivi** üzerinden yer açarken, Cloud yeni yorumlar veya tercihler geldiyse işlemi durdurur. Güncel yedeği aldıktan sonra yeniden yer açabilirsin.

- **Drive ayarını tamamlayınca otomatik arşive devam et.** **Depolama → Proje arşivi** ekranında Drive’ı bağladığında veya klasörü kaydettiğinde bekleyen arşiv otomatik başlar.

Bu üç yenilik güncel Cloud dağıtımıyla etkinleşir. 0.2.86’dan yükseltme, geri dönüş, temiz kurulum, kaldırma ve canlı panelde cihaz eşleme ile mevcut klibi izleme sınandı. Kurulum paketi imzasızdır. [Windows 0.2.87 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.87-preview)

## 8 Aralık 2026 · Windows 0.2.86 önizlemesi

- **Kanalında kullandığın dosyaları tekrar seç.** **Yerel stüdyo → Kanal dosyaları** bölümünde fotoğraf, klip ve anlatım kayıtlarını kanala kaydet. Yeni projede listeden seçebilirsin. Dosya taşınırsa liste uyarı gösterir.

- **Google Görseller’den gelen Commons fotoğraflarının lisansını bul.** **Üretim hazırlığı → Görsel kaynakları** üzerinden Google Görseller bağlıysa, CueToCut sonuçtaki Commons küçük resmini veya dosya bağlantısını asıl arşiv kaydıyla eşleştirir. Kullanım izni ve atıf o dosyadan okunur. Seçimden önce fotoğrafın istenen konuyu, modeli ve yılı gösterdiği denetlenir.

Temiz kurulum, 0.2.85’ten yükseltme, geri dönüş ve kaldırma sınandı. Canlı HTTPS panelinde hesap açma, cihaz eşleme, mevcut klibi oynatma ve saniyeye yorum ekleme geçti. Kurulum paketi imzasızdır. [Windows 0.2.86 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.86-preview)

## 8 Aralık 2026 · Windows 0.2.85 önizlemesi

- **Altyazıların ekran düğmeleriyle çakışmasını denetle.** Windows, yayın videosunun örnek karelerinde altyazıların güvenli alanda kalıp kalmadığını kontrol eder. Ana videoda taşma varsa kalite düzeltmesi başlar. TikTok çıktısındaki taşma, onaylanan ana videoyu ve SRT dosyasını etkilemez.

- **Görsel üretim hazırlığı daha az bellek kullanır.** **Üretim hazırlığı**, ComfyUI’da CueToCut’un ihtiyaç duyduğu bileşenleri sorgular. Eksik model ve uyumsuz iş akışı uyarıları bu ekranda görünmeye devam eder.

0.2.84’ten yükseltme, geri dönüş, temiz kurulum, cihaz eşleme ve tarayıcıda oynatma sınandı. Kurulum dosyası imzasızdır. [Windows 0.2.85 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.85-preview)

## 8 Aralık 2026 · Windows 0.2.84 önizlemesi

- **Planlı taslağın hangi dosyaları kullanacağını gör.** Güncel Cloud’a bağlandığında **Taslak dosyaları** ekranı dosyaları listeler ve üretim planı varken düzenleme seçeneğini kapatır. Cloud’da **Planı kaldır** düğmesini seçip Windows listesini yenilediğinde dosyaları tekrar düzenleyebilirsin.

- **Gerçek görüntülerde model ve yıl eşleşmesi.** Bir projede veya sahne yorumunda belirli bir modelin gerçek görüntüsünü istediğinde, kaynak bağlantısındaki görüntü de konu ve varyant denetiminden geçer. Farklı bir model yılı elenirse CueToCut diğer açık arşivlerde aramaya devam eder.

0.2.83’ten yükseltme, geri dönüş, temiz kurulum, cihaz eşleme ve tarayıcıda oynatma sınandı. Kurulum dosyası imzasızdır. [Windows 0.2.84 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.84-preview)

## 8 Aralık 2026 · Windows 0.2.83 önizlemesi

- **Eklediğin klipleri çevrimdışı izle.** **Yerel stüdyo**, **Klip ekle** ile kaydettiğin MP4’leri uygulamayı yeniden açtığında da gösterir. Dosya taşınmışsa **Klip dosyasını bul** ile aynı MP4’ü seçip yeniden açabilirsin.

- **Yeni işin neden beklediğini Üretim hazırlığı’nda gör.** Bilgisayarın boş belleği veya çalışma diskindeki boş alan yetersizse Windows, Cloud kuyruğuyla aynı nedeni gösterir. Disk alanı için bu ekrandan **Depolamayı aç** adımına geçebilirsin.

0.2.82’den yükseltme, geri dönüş, temiz kurulum, yerelde klip açma ve tarayıcıda cihazdan oynatma sınandı. Kurulum dosyası imzasızdır. [Windows 0.2.83 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.83-preview)

## 8 Aralık 2026 · Windows 0.2.82 önizlemesi

- **Üretilen sürümün dosyası değiştiğinde oynatma uyarısı.** Windows diskteki değişiklik bilgisini okuyamadığında kayıtlı video özetini kullanır. İçerik değişmişse Cloud oynatıcı dosyaya erişilemediğini bildirir.
- **Yayın paketi ve arşiv dosyalarının doğrulanması.** Projedeki **Yayın paketi**, kalite onayından sonra içeriği değişmiş bir altyazı, kapak veya platform videosu içeren indirmeyi durdurur. Sağlam ana video izlenebilir. Aynı yayın dosyaları, **Bu bilgisayar → Depolama → Proje arşivi** ekranından alınan yedeklerde ve geri yükleme sırasında kontrol edilir.

0.2.81’den yükseltme, geri dönüş, temiz kurulum, tarayıcıda cihazdan klip oynatma ve kesintiden sonra arşiv kurtarma sınandı. Kurulum dosyası imzasızdır. [Windows 0.2.82 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.82-preview)

## 8 Aralık 2026 · Windows 0.2.81 önizlemesi

- **Kurulum beklerken daha az arka plan denetimi.** Windows, eksik üretim bileşenlerini daha seyrek kontrol eder. Kurulumu tamamladığında **Üretim hazırlığı → Yeniden denetle** ile sonucu hemen görebilirsin.

- **Güncelleme denetimi indirilebilir bir paket gösterir.** **Sürüm ve güncelleme → Güncellemeyi denetle**, son yayının doğrulama bilgileri eksikse uygun son paketi ve onun sürüm notlarını gösterir.

0.2.80’den yükseltme, geri dönüş, temiz kurulum ve cihazdan klip oynatma sınandı. Kurulum dosyası imzasızdır. [Windows 0.2.81 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.81-preview)

## 8 Aralık 2026 · Windows 0.2.80 önizlemesi

- **Taşınan klibin dosyasını yeniden bul.** **Bu bilgisayar → Dosyayı bul** ile sıradaki klibin MP4 dosyasını yeni konumundan seç. CueToCut dosyanın içeriğini doğrulayıp aynı sürümün eşitlemesine devam eder.
- **Üretim beklenmedik biçimde durduğunda son aşamayı gör.** Windows, kaydedilen ilerlemeyi ve kalite açıklamasını Cloud’a gönderir. Proje ekranında ve **Üretim geçmişi** bölümünde işin nerede durduğunu görebilirsin.

## 8 Aralık 2026 · Windows 0.2.79 önizlemesi

- **Çevrimdışı eklediğin klibi bağlantı dönünce aynı ekrandan izle.** **Bu bilgisayar → Klip ekle** sonrasında **Klip sırada** görünür. Cloud kaydı tamamlanınca aynı düğme **Cloud’da izle** olur ve ilgili sürümü açar.
- **Windows’u yeniden açtığında bekleyen klibe dön.** **Bu bilgisayar** ekranı sıradaki son klibin dosya adını ve başlığını geri getirir. Bağlantı döndüğünde o klibi aynı yerden izleyebilirsin.

## 8 Aralık 2026 · Windows 0.2.78 önizlemesi

- **Çalışan bir iş varken pencereyi güvenle kapat.** CueToCut kapanış durumunu ekranda gösterir ve çalışan üretim işleminin durmasını bekler. Yeniden açtığında iş son kayıtlı aşamadan devam edebilir.
- **Boş üretim sırası daha az bağlantı isteği kullanır.** Windows, çalışmaya hazırken boş sırayı daha seyrek kontrol eder. Bağlantı döndüğünde veya **Üretime devam et** seçildiğinde sırayı yeniden kontrol eder.
- **Arşiv doğru video sürümünü korur.** Windows’taki **Proje arşivi**, kaydedilen video içeriği dosyayla eşleşmediğinde arşivlemeyi durdurur ve yerel kopyayı korur. Aynı kontrol, başka bir bilgisayarda arşivi geri yüklerken de yapılır.

## 8 Aralık 2026 · Windows 0.2.77 önizlemesi

- **Revizyonda önceki sahnenin kaynağını koru.** Windows, yeniden kullanacağı sahne dosyasını kontrol eder. Kaynak eksikse veya içeriği değişmişse **Yorumları uygula** akışında hangi sahneyi geri yüklemen gerektiğini görürsün. Önceki video ve açık yorumların korunur.
- **Yükseltme eski çalışma zamanı dosyalarını temizler.** Kurulum 0.2.75 önizlemesinden kalan dört dosyanın içeriğini doğrular ve yeni paketin ihtiyaç duymadığı kopyaları kaldırır. Aynı adı taşıyan, içeriği farklı dosyalar korunur.

## 8 Aralık 2026 · Windows 0.2.76 önizlemesi

- **Dosya kullanımdayken güvenli güncelleme.** Kurulum, değiştireceği CueToCut dosyalarını önceden denetler. Bir dosyaya erişemiyorsa Windows’taki mevcut sürüme dokunmadan durur ve tekrar denemeden önce neyi kontrol edeceğini açıklar.
- **Bağlantı dönünce doğrulanmış sonucu eşitle.** Windows, eski bir sürümün dosyası değişirse o sürümü oynatmadan önce değişikliği yakalar ve aynı sürüm kimliğine farklı bir video kaydetmez. Tamamlanan videonun dosya özetini Cloud’a gönderir. Cloud denetimi için güncel Cloud gerekir.

## 10 Aralık 2026 · Cloud güncellemesi

Stüdyo Kütüphanesi dağıtıldı. Windows gerektiren özellikler 0.2.95 ile kullanılabilir.

- **Son izlenebilir sürümü projelerden aç.** **Projeler**, bağlı bilgisayardan izlenebilen ilk sonucu kapağı ve sürüm bilgisiyle öne çıkarır. Buradan doğrudan incelemeye veya açık yorumlara gidebilirsin. İnceleme ekranındaki sahne şeridi seçili sahneyi ve zaman aralığını gösterir.

- **Projelerini bul, taslağına dön ve sahneye yorum yaz.** Çalışma alanından **Projeler**, **Üretim sırası**, **Kanallar** ve **Bilgisayarlar** bölümlerine geçebilirsin. **Yeni video** formu konuyu, görsel tarzı ve üretim ayarlarını adım adım gösterir. Formu **Kapat** ile geçici olarak kapatıp aynı adımdan sürdürebilirsin. Proje incelemesinde videonun zaman çizelgesinden **Yorum yaz** ile seçtiğin ana not bırakabilirsin.

- **Ekip yorumlarını sayfayı yenilemeden gör.** Proje ekranındaki **Yorumlar** sekmesi açıkken ekibin eklediği veya düzenlediği yorumlar kendiliğinden görünür. Yazdığın taslak ve izlediğin saniye korunur.

- **Duran revizyonu Yorumlar’dan yeniden başlat.** Proje ekranındaki **Yorumlar** sekmesi duruş nedenini gösterir. **Aynı yorumlarla yeniden dene** önceki işi oluşturan yorumları yeniden sıraya alır. Yeni eklenen yorumları da işlemek için **Güncel yorumları uygula** seçeneğini kullanabilirsin.

- **Bir izleyici ayrıldığında cihazdan izlemeye devam et.** Proje ekranında veya inceleme bağlantısında videoyu kapatan izleyicinin aktarım hakkı hemen boşalır. Aynı bilgisayardan izleyen kişiler videoya devam edebilir ve sıradaki izleyici bağlanabilir.

- **Otomatik üretim kesildiğinde doğru işi aç.** **Kanallarım → Değerlendirme → Otomatik üretim**, bağlı bilgisayardan ilerleme bildirimi gelmediğinde bunu gösterir. **Sırada göster** ile aynı fikir veya video işine gidip durumunu inceleyebilir ve kuyruk kontrollerini kullanabilirsin.

- **Hazırlık bekleyen iş sırada kalır.** **Üretim sırası**, bilgisayarın son hazırlık durumuna göre ilerler. Disk alanı, anlatım dili veya bir üretim bileşeni eksikse aynı kuyruk kaydı korunur. Bilgisayar hazır olunca aynı işi alabilir. Fikir üretimine veya kayıtlı anlatımla video hazırlamaya hazır olan bilgisayarlar bu işleri alabilir.

- **Önceki denemenin sahne bulgularını oku.** Proje ekranı Windows’tan gelen rapordaki bulguları ayrı satırlarda gösterir. Ek süreyle devam ettiğinde ilk duruşun raporunu **Üretim geçmişi → Ek süreden önceki duruş** altında yeniden açabilirsin.

- **Yayın paketinde dosyaların ne zaman indirilebildiğini gör.** **Yayın paketi → Dosyalar**, kaynak Windows bilgisayarı çevrimdışıysa veya proje arşivdeyse gereken adımı gösterir. Bağlantı veya geri yükleme tamamlandığında dosya düğmeleri aynı pencerede açılır. Paylaşım metnindeki düzenlemeleri sürdürebilir ve **Kayıtları indir** ile Cloud’daki proje kayıtlarını alabilirsin.

- **Duran projede hangi dosyanın onarım istediğini gör.** Onaylanan yerel dosya eksikse veya değişmişse proje ekranı dosyanın adını ve onarım adımını gösterir. Duran proje yalnızca dosyaları tutan Windows bilgisayarındaki **Taslak dosyaları** ekranına eklenir. Onarım için güncel Windows paketi gerekir.

- **Üretimde kullanılacak dosyaları onayla.** **Üretim özeti → Yerel dosyalar**, taslağa bağlı görselleri, klipleri ve anlatım kaydını adıyla gösterir. Onay verirken bir dosya Windows’ta değişmişse CueToCut güncel listeyi açar ve aynı taslakta yeniden onay ister. Bu kontrol hemen başlatılan ve planlanan üretimlerde çalışır.

- **Eşleme sırasında bilgisayarının güncel bağlantısını gör.** **Bilgisayar bağla** penceresi Windows uygulaması kapanırsa ve yeniden açılırsa durumu günceller. Bağlantı kodu isteği yanıtsız kalırsa **Yeni kod al** ile aynı pencerede yeniden deneyebilirsin.

- **Yetersiz kalan düzeltmeyi yeni sürümde yeniden iste.** **Ayrıntılar → Sürüm farkları → Bu sürümde yeniden yorumla**, ilgili sahnede değişiklik bulunmuş olsa bile önceki yorumu yeni sürüme taslak olarak taşır. Metni düzenleyebilir, doğru sahneyi veya zamanı kontrol edip **Yorumları uygula** ile sonraki revizyonu başlatabilirsin. Kaynak yorumun geçmişi korunur.

- **Değişen proje kayıtlarını Drive yedeğine ekle.** **Proje seçenekleri → Otomatik arşiv** altında **Drive yedeğini güncelle**, yeni yorumları ve proje bilgilerini bağlı Windows bilgisayarından yedeğe ekleme işini sıraya alır. **Drive’a yedekle** ayarı açıkken kullanılabilir. İşlem yerel dosyaları korur.

- **Duran işte son denenen adımları gör.** Proje ekranındaki **Son denenen adımlar** bölümünde Windows’un kaydettiği aşamaları inceleyebilirsin. Yeni bir deneme başlattığında önceki rapor **Üretim geçmişi** bölümünde ve proje dışa aktarımında kalır.

- **Açık yorumları proje listesinden bul.** **Projeler → Durum → Açık yorumu olanlar**, kendi projelerini ve erişimin olan paylaşılan projeleri gösterir. Satırdaki **Açık yorumlar** bağlantısı yorumların bulunduğu en yeni sürümü açar. Bilgisayar çevrimdışıyken de yorumları okuyabilirsin.

- **Yorum düzenlerken bağlantı kesilse de kaydın durumunu gör.** Projedeki **Yorumlar → Düzenle**, yanıt gelmezse değişikliğin kaydedilip kaydedilmediğini kontrol eder. Aynı yorum başka bir oturumda değiştiyse kayıtlı metni gösterir ve senin düzenlemeni formda tutar. İkisini gördükten sonra düzenlemene devam edip kaydedebilirsin.

- **Reels planlamasında yayın izninin ne zamana kadar geçerli olduğunu gör.** **Yayın paketi → Instagram’da paylaş** seçtiğin saati kontrol eder. İzin bitişinden önce bir saat seçebilir veya Instagram hesabını yeniden bağlayabilirsin. Saati düzeltirken açıklama formda kalır ve geçersiz bir değişiklik mevcut planı değiştirmez.

- **Yorumun değiştiği anı iki sürümde izle.** Projeyi açıp **Ayrıntılar → Sürüm farkları → Bu yorumu karşılaştır** seç. Uygun revizyonlarda oynatıcılar aynı sahneyi kendi zamanlarına göre açar. **Eşleştirme** menüsünden aynı saniyeye dönebilirsin. Kısalan bir sahnede diğer sürümün karşılık gelen anı yoksa panel bunu gösterir.

- **Kullanmadığın taslağı kaldır.** **Projeler** ekranında taslağı aç, **Taslağı sil** seçeneğini genişlet ve işlemi onayla. Üretim planlanmışsa önce **Planı kaldır**’ı seç. Kaldırılan taslak Cloud’da ve Windows’un taslak listesinde görünmez.

- **Yayın hesabının durumunu proje listesinde gör.** **Projeler** ekranındaki Instagram ve TikTok sütunları, kanal veya hesap bağlantısı eksikse bunu gösterir. Bağlantıyı kontrol etmek için aynı satırdan kanalın hesap ayarlarını aç. Önceden kaydettiğin paylaşımların sürüm bağlantıları da listede kalır.

- **Yenilemeden sonra taslağı geri aç.** **Projeler → Yarım kalan taslağa dön**, aynı tarayıcı sekmesinde yazdığın konuyu, senaryoyu ve ayarları geri getirir. Kayıt onayı kesildiyse CueToCut kaydedilmiş projeyi kontrol eder. Cloud’daki taslak başka bir sekmede değişmişse düzenlemelerin ayrı bir taslakta açılır.

- **İlk videona başlamadan eksik hazırlığı gör.** İlk kullanım kartı, seçtiğin kanalın anlatım dili, telaffuz ayarları ve yayın sınırları için bilgisayarının hazır olup olmadığını gösterir. Windows’ta bir hazırlık veya güncelleme gerekiyorsa bunu taslağı açmadan da görebilirsin.

- **Revizyon sürerken mevcut videoyu bul.** **Projeler → Durum → Son sürüm izlenebilir**, yeni işi beklerken de cihazında izlenebilen projeleri bulur. Proje satırındaki **Son sürüm** bağlantısı mevcut klibi doğrudan açar. Klip bilgisayarı çevrimdışıysa satır bunu gösterir ve sürümün yorumlarına erişebilirsin.

- **Her kanal için bildirim sıklığını seç.** **Bildirimler → Kanala özel bildirimler** bölümünde bir kanalı anlık, günlük özet veya kapalı olarak ayarla. **Hesap tercihini kullan** seçeneği o kanalı varsayılan ayara döndürür.

- **Revizyonun neden beklediğini Yorumlar’da gör.** **Yorumları uygula** ile başlattığın revizyon çevrimdışı bir bilgisayarı veya hazırlığı bekliyorsa neden aynı sekmede görünür. Proje sahibi **Sırada göster** ile ilgili işe gider ve oradan bekletebilir veya devam ettirebilir.

- **İlk videodan önce bilgisayarın ne beklediğini gör.** Ana paneldeki **Üretim hazırlığını kontrol et** kartı, bağlı Windows bilgisayarının bildirdiği adımı gösterir. Ses modeli eksikse ya da üretim diskinde yer gerekiyorsa buradan öğrenebilirsin. Bu sırada taslak hazırlayabilir veya Windows’ta mevcut bir klibi ekleyebilirsin.

- **Windows bağlantısının ne zaman hazır olduğunu gör.** Kod ekranı bilgisayarın hangi hesaba bağlanacağını gösterir. Kod kabul edildikten sonra panel Windows uygulamasının çevrimiçi olmasını bekler ve bağlantı kurulduğunda bunu bildirir.

- **Drive yedeğinin proje kayıtlarını kontrol et.** Proje ekranındaki arşiv durumu, yorumlar veya yayın tercihleri değiştiğinde yedeği güncellemen gerektiğini gösterir. Arşivdeki video sürümleri **Geri yükle** ile açılabilir.

- **Drive ayarını tamamladığında arşiv sırası devam eder.** **Otomatik arşiv**, Drive uzun süre kurulmayı beklese bile Windows’un düzenli durum kontrolünü kabul eder.

- **Drive ayarı eksikse hangi bilgisayarda ne yapacağını gör.** **Proje seçenekleri → Otomatik arşiv**, projeyi tutan bilgisayarı ve eksik Drive bağlantısını veya klasör seçimini gösterir. Güncel Windows istemcisi ayar hazır olunca arşivi kendiliğinden başlatır.

- **Revizyona gidecek yorumları seç.** **Yorumlar → Yorum seç** ile yalnızca seçtiğin yorumları sıraya alabilirsin. Diğer yorumlar sonraki revizyon için açık kalır. Panel işleyecek bilgisayarı gösterir. **Yorumları uygula** tüm açık yorumları sıraya almaya devam eder.

- **Bağlantı kesilirse yorum taslağını koru.** **Yorumlar → Yorum ekle** ile yeniden denediğinde CueToCut önceki gönderimi kontrol eder. Önceki metin kaydedilmişse ikinci bir yorum oluşmaz. Düzenlediğin metin, yorum türü ve seçtiğin zaman taslakta kalır.

- **İlk videonu rehberden aç.** Video hazır olduğunda ana paneldeki **Klibi aç** düğmesi doğru sürüme götürür. Cihaz çevrimdışıysa rehber ne yapacağını söyler. İlk oynatma hesabına kaydedilir ve yeni bir tarayıcıda rehber tekrar açılmaz.

- **Kanal dosyalarını Cloud taslağına ekle.** Güncel Windows istemcisinde **Taslak dosyaları → Kanal dosyaları** ile fotoğraf, klip ve anlatım kayıtlarını tekrar seç. Dosya bu bilgisayarda kalır. Taslak başka kanala taşınırsa listeyi yenileyip o kanalın dosyalarından devam edebilirsin.

- **TikTok altyazısının nerede taştığını gör.** **Yayın görünümü → TikTok** sorunlu anı gösterir. Taşan TikTok videosu paket dışında kalırken **Yayın paketi** ana MP4’ü ve ayrı altyazıyı sunmaya devam eder.

- **Revizyon yorumunu yeni sürümde doğru konuma taşı.** **Ayrıntılar → Sürüm farkları → Bu sürümde yeniden yorumla**, sahne yeni sürümde ileri veya geri kaymışsa yorumun zamanını günceller. Konum güvenle eşleşmiyorsa notu taslakta tutar ve yeni bir saniye veya sahne seçmeni ister.

- **Otomatik arşivin neden beklediğini gör.** **Proje seçenekleri → Otomatik arşiv**, son sürümün onay beklediğini, bilgisayarın çevrimdışı olduğunu veya sürümlerin farklı bilgisayarlarda kaldığını gösterir. Onay gerektiğinde **Son sürümü incele** ile doğru sürüme geçebilirsin.

- **Sıradaki Reels gönderisinin kaydedilen açıklamasını gör.** **Yayın paketi → Instagram’da paylaş**, planla birlikte saklanan açıklamayı gösterir. Başka sekmede plan değiştiyse iptal düğmesi güncel planı ekrana getirir. Planı kontrol edip sıradan çıkarabilirsin.

- **Üretim planı kaydedilen dosyaları korur.** Taslağın üretimi planlandığında, aynı dosya listesi plan kaldırılana kadar korunur. **Taslağı düzenle → Görsel, ses veya klip ekle** alanı dosyaları değiştirmek için gereken adımı gösterir.

- **Takılan üretim planlarının nedenini gör.** **Projeler**, **Haftalık plan** ve taslak ekranı, seçilen bilgisayar kaldırıldığında veya yerel dosyalar yeniden bağlanmayı beklediğinde bunu gösterir. Uygun bir bilgisayar seçerek aynı taslağı sıraya alabilir veya yeniden planlayabilirsin.

- **Ek sürede duran işin son raporunu gör.** **15 dakika ekle ve devam et** sonrasında iş yeniden durursa proje ekranı yeni süreyi ve son aşamaları gösterir. İlk duruşun raporu **Üretim geçmişi** bölümünden açılabilir.

- **Başlamış üretim yeniden bağlantıda korunur.** Bilgisayar eski bir CueToCut sürümüyle bağlanırsa **Üretim sırası** ve proje ekranı, kanalın yayın sınırını denetleyebilmek için ne zaman güncelleme gerektiğini gösterir. Uyumlu sürüm bağlandığında aynı iş kaldığı yerden devam eder.

- **Üretimden önce bilgisayarın hazırlığını gör.** **Yeni video → Üretecek bilgisayar**, seçtiğin bilgisayarda veya otomatik seçimde işin neden bekleyeceğini gösterir. Eksik anlatım dili, telaffuz veya yayın sınırı desteğini görüp başka bir bilgisayar seçebilir ya da işi sıraya alabilirsin.

- **Revizyon raporundan kaynak yoruma dön.** **Ayrıntılar → Sürüm farkları → Kaynak yoruma git**, yorumun yazıldığı sürümü doğru oynatma konumunda açar. Raporda yorumun başlangıç ve bitiş zamanları milisaniye hassasiyetiyle görünür.

- **İlk klibini kanal açmadan izle.** Windows’ta **Klip ekle** ile bir dosya eklediğinde Cloud ana ekranındaki **Klibi aç** düğmesi seni doğrudan o klibe götürür. Bilgisayar çevrimdışıysa aynı kartta bağlantıyı nasıl kontrol edeceğini görebilirsin.

- **Paylaşım kayıtları ayrı ayrı güncellenir.** Bir sürümde **Paylaşım kaydı** açıp TikTok’u veya Instagram’ı düzenlediğinde, diğer platformda bu sırada kaydedilen paylaşım ve yayın planı korunur.

- **İlk kurulumda doğrulanabilir Windows paketine ulaş.** Giriş ve cihaz kurulumundaki indirme bağlantıları, kurulum EXE’si ve taşınabilir ZIP’i birlikte doğrulanabilen son önizlemeye gider.

- **Fark raporu eksikse yorumlarını yeniden ele al.** **Yorumları uygula** sonrasında değişiklik raporu gelmediyse yorumların açık kalır. **Ayrıntılar → Sürüm farkları** bölümünde raporun durumunu görüp aynı yorumu yeni sürümde taslağa alabilirsin.
- **Bağlantısı kaldırılan bilgisayarın klibini kaldığın yerden aç.** Proje ekranı, bilgisayarın bağlantısı kaldırıldığında açık videoyu durdurup yeniden eşleme adımını gösterir. Bilgisayar geri bağlandığında aynı sürüm, oynatma konumu ve yorum taslağı korunur.
- **Hazır kliplerini kanallarına ekle.** Windows’tan eklediğin klibi Cloud’da aç ve **Proje seçenekleri → Kanalı düzenle** ile yerini belirle. Klip ilgili kanal filtresinde görünür. Aynı sürüm bağlantısı ve inceleme yorumları korunur.
- **Projelerini kanala göre süz.** **Projeler → Kanal** ile kendi kanallarından birini seçip arama ve durum filtreleriyle birlikte kullanabilirsin. Bir projeyi açıp listeye döndüğünde seçimin korunur. **Yeni video** seçtiğin kanalla açılır.
- **Bağlantı kesilirse üretim denemesini doğrula.** Proje ekranında **Yeniden dene** veya **15 dakika ekle ve devam et** seçtikten sonra yanıt kaybolursa panel aynı isteği tekrar kontrol eder. Cloud kaydettiği denemeyi gösterir ve ikinci bir iş veya ek süre oluşturmaz.
- **Sıradaki Reels’in yayın saatini değiştir.** **Yayın paketi → Instagram’da paylaş → Yayın saatini değiştir** ile hazırlık başlamadan yeni bir saat seçebilirsin. Takvimde aynı kayıt güncellenir. Açıklama, kapak ve geç yayın için seçtiğin bekleme süresi korunur.
- **Reels planlarken bilgisayarın bağlantı durumunu gör.** **Yayın paketi → Instagram’da paylaş**, videoyu tutan bilgisayar çevrimdışıysa sıraya almadan önce uyarır. Yayın sıradayken bilgisayar yeniden bağlanırsa uyarı kalkar ve planlanan saat korunur.
- **Paylaşılan projede revizyonun neden beklediğini gör.** **Yorumları uygula** sonrasında proje ekranı ve **Projeler → Benimle paylaşılanlar** listesi, ilgili bilgisayar çevrimdışıysa bunu gösterir. Bilgisayar yeniden bağlanınca aynı revizyon sıradan devam eder.
- **Açık tarayıcı oturumlarını güncel gör.** **Hesap → Açık oturumlar** listesi pencere açıkken yenilenir. Parola değişikliği, hesap kurtarma veya oturum kapatma sonrasında ilgili tarayıcı yeniden giriş ekranına döner.
- **Ekip izinleri değişince açık proje ekranı da güncellenir.** Proje sahibi erişimini kaldırdığında panel projeyi kapatır, oynatmayı durdurur ve nedenini gösterir. Üreticiden inceleyiciye geçtiğinde üretim düğmeleri kapanır ve yorum düzenlemeye devam edebilirsin.
- **Açılamayan bildirimi aynı yerden yeniden dene.** **Bildirimler**, proje, sürüm veya durma raporu açılamazsa gerekçeyi ilgili satırda gösterir. Bağlantı açıldığında bildirim okundu olarak kaydedilir.
- **İndirdiğin Windows paketinin sürüm notlarını aç.** Hesap ekranındaki **Windows x64 önizleme notları** ve **Yenilikler → Windows** bölümündeki bağlantı, kurulum paketi ve taşınabilir ZIP ile aynı yayımlanmış sürümü açar.
- **İlk videonun neden beklediğini gör.** İlk kullanım kartı, eksik hazırlığı ve Windows’ta yapılacak adımı gösterir. **Sırada göster** düğmesi ilgili işe götürür. İşi beklettiysen kart, nereden devam edebileceğini açıklar.
- **Instagram bağlantısını kaldırdığında bekleyen Reels yayınları durur.** Cloud gönderime başlamadan bağlantıyı yeniden doğrular. Yayının sonucu belirsizse **Yayın paketi → Instagram** bölümünde hesabındaki gönderileri kontrol etmen istenir.
- **Tamamlanan sürümün kaydını koru.** Aynı sonuç bağlantı kesintisinden sonra yeniden gelirse Cloud önceki sürümü kullanır. İşin dosya özeti, boyutu veya video süresi kayıtla uyuşmazsa çelişen gönderimi reddeder.
- **Proje ekranında gördüğün denemeyi durdur.** Başka bir sekmede yeni deneme başladıysa veya üretim ek süreyle devam ettiyse eski **İşi durdur** komutu güncel işi etkilemez. Proje ekranı yenilenir ve ne olduğunu açıklar. Durdurma yanıtı kesilirse panel sonucu Cloud’dan kontrol eder.
- **Bağlantı kesilirse aynı bilgisayarı bağlamaya devam et.** Windows’a bağlantı onayı ulaşmadığında Cloud aynı cihaz kaydını döndürür. Bilgisayarlar listesinde yeni bir kayıt oluşmaz. Windows 0.2.75 ve sonraki sürümlerle çalışır.
- **Anlatım kayıtlarının neyi beklediğini gör.** Üretim sırası ve bildirimler kayıtlı sesi işleyebilen bilgisayarı tanır. Hazırlık eksikse panel Windows’ta açman gereken seçeneği gösterir. Güncel Windows istemcisi gerekir.
- **Proje ekranında videoya ve yorumlara daha hızlı ulaş.** Sürüm seçimi, karşılaştırma ve yayın paketi oynatıcının üstünde. Zaman çizelgesindeki **Yorum yaz** düğmesi bulunduğun saniyede yorum alanını açar ve yazmaya başladığın taslağı korur. Proje adı, ekip ve arşiv ayarları **Proje seçenekleri** altında.
- **Paylaşımın neden durduğunu gör.** Bir sürümün video dosyası değişirse veya Windows bilgisayarında erişilemezse Instagram ve TikTok sırasında bu durum görünür. Aynı bilgi cihazdan oynatma ve yayın paketi indirme sırasında da gösterilir.
- **Bağlantı kesilirse aynı projeye dön.** CueToCut, videoyu sıraya almadan önce taslağı kaydeder. Gönderim onayı ulaşmazsa tekrar deneyebilir veya sayfayı yenileyip aynı projeyi açabilirsin. İkinci bir üretim işi açılmaz.
- **Arşiv geri yükleme durduğunda nedeni gör.** Hedef bilgisayardaki dosyalar arşivle eşleşmezse panel dosyaların korunduğunu bildirir. Bağlı başka bir bilgisayarı seçip yeniden deneyebilirsin.
- **Revizyona alacağın yorumların kapsamını gör.** **Yorumları uygula** sıraya alınacak açık yorum sayısını gösterir. Bu yorumlar gönderim sırasında değişirse CueToCut güncel listeyi açar ve yorumları yeniden inceleyebilirsin.
- **Revizyon gönderimi kesilirse aynı isteğe dön.** Bağlantı koptuğunda kaynak sürümde **Aynı isteği yeniden gönder** görünür. Sayfayı yenilesen de CueToCut bu isteği korur ve Cloud daha önceki iş kaydını kullanır.
- **Hesabını silmeden önce verilerini incele.** **Hesap → Hesabı sil**, Cloud’da hangi kayıtların silineceğini ve Windows dosyalarıyla Drive arşivine nasıl erişebileceğini gösterir. Hesap verilerini aynı ekrandan indirebilirsin. Silme tamamlandığında açık oturumlar, cihaz bağlantıları ve inceleme bağlantıları kapanır.
- **Otomatik üretim için güncel ayarlarla çalış.** Başka bir sekmede ayarlar değişirse yazdığın konular ekranda kalır ve panel güncel ayarları yüklemeni ister. Eski bir sekme kapattığın üretimi yeniden açamaz. Üretim bilgisayarı kaldırıldıktan sonra da otomatik üretimi kapatabilirsin.
- **Altyazı kontrastının ölçüldüğü ana git.** **Yayın görünümü** altında Reels veya TikTok’u seç. Panel en düşük örneği, ölçümün okunabilirlik eşiğini geçip geçmediğini ve ilgili saniyeyi gösterir. Altyazı nedeniyle TikTok çıktısı pakete alınmadığında aynı anı ana videoda açabilirsin. Güncel Windows istemcisi gerekir.
- **Revizyonu geri yüklediğin bilgisayarda yeniden dene.** Projeyi başka bir bilgisayara geri yüklediğinde CueToCut önceki denemenin yorumlarını o bilgisayarda sıraya alır. Panel hangi bilgisayarın işi alacağını gösterir. Sonradan eklediğin yorumlar açık kalır.
- **İki sürümü karşılaştırırken kaldığın yerden devam et.** Karşılaştırılan video kesilirse iki oynatıcı da durur. Bilgisayar yeniden bağlandığında **Karşılaştırmaya devam et** aynı zamanı ve seçtiğin ses kaynağını kullanır.
- **Görüntü aramasının neden durduğunu gör.** Kaynak raporu arama sınırını, anahtar veya izin sorununu ve geçici erişim sorununu ayrı gösterir. Sorunu çözdüğünde **Kaynakları yeniden ara** aynı işi ve varsa önceki yorumlarını kullanır.
- **Yayın denemesinde öğrendiğini kanalına taşı.** Aynı hesaptaki iki sürümün eş süreli ölçümleri hazır olduğunda örnek almak istediğin sürümü seç ve sonraki işlerde neyin kullanılacağını yaz. CueToCut bu tercihi kanalın yeni fikir ve üretim isteklerine ekler. Kaynak denemeyi kanal tercihlerinden tekrar açabilirsin.
- **Cloud işletiminde saatlik geçmişi incele.** Yetkili hesaplar son 24 saatlik görünümde üretim sırasının en kalabalık anını, en uzun beklemeyi, yarıda kesilen aktarımları ve iletilen veri miktarını görebilir. Cloud yeniden başlasa da kaydedilen ölçümler açılır.
- **Taslağın üretim saatini seç.** Taslağın son adımında **Üretim başlangıcını planla** bölümünden bir gün ve saat seç. Vakti geldiğinde iş otomatik olarak üretim sırasına girer. Bilgisayar kapalıysa hazır olana kadar sırada bekler. Planı taslaktan değiştirebilir veya kaldırabilirsin.
- **Tarih değişse de bölüm numarası sabit kalır.** Bölümü takvimde başka bir güne taşıdığında seri numarası korunur. Numarayı haftalık planda, seri listesinde, taslakta ve proje ekranında görebilirsin.
- **Projeni yeniden adlandır.** **Proje seçenekleri → Adı değiştir** düğmesini kullan. Yeni ad proje listesinde ve üretim sırasında görünür. İki sekmede düzenleme yaparsan CueToCut güncel adı gösterir ve yazdığın adı saklar.
- **TikTok ölçümleri kendiliğinden güncellenir.** Ölçüm izni verdiğinde CueToCut, doğrulanmış herkese açık gönderilerin ölçümlerini yeniler. Son ölçümü **Yayın paketi → TikTok taslağı** ve kanal değerlendirmesinde görebilirsin. TikTok geçici olarak yanıt veremezse son başarılı ölçüm ekranda kalır.
- **Fikir isteğine hangi yayın ölçümlerinin eklendiğini gör.** Fikir sonuçlarında **Fikir isteğine eklenen yayın ölçümleri** bölümünden platformu, ölçüm türünü ve tarihini gör ve kaynak video sürümünü aç. Güncel Windows istemcisi, Instagram ile TikTok ölçümlerini kendi platformlarında karşılaştırır. Karşılaştırmaya yetecek ölçüm yoksa aynı bölümde görünür. İlgili platformun ölçüm izni gerekir.
- **İlk videonun sıradaki adımına dön.** İlk kullanım kartı devam eden işe, sakladığın taslağa veya duran işin nedenine götürür. Seçili bilgisayar çevrimdışıyken taslağı düzenleyebilirsin. Bilgisayar hazırlanırken **Taslak hazırla** ile konunu kaydedebilirsin.
- **Yeniden eşlemeden sonra taslak dosyalarına ve arşivine dön.** Aynı bilgisayarı yeniden bağladığında değişmemiş taslak, dosyalarıyla üretime alınabilir. Arşivi tekrar geri yüklerken önceki bilgisayar seçilir. Bu sırada başka bir bilgisayarda değiştirdiğin dosyalar ve arşiv hedefleri korunur.
- **Yeniden eşlenen bilgisayardan aynı video sürümünü izle.** Cihazı kaldırdıktan sonra aynı hesabın yeni koduyla yeniden bağla. Windows önceki bağlantıyı doğruladığında mevcut videolar aynı proje ve sürümde açılır. Cloud’da duraklatılan yerel işler, **Üretim sırası** ekranından devam ettirilene kadar bekler. Güncel Windows istemcisi gerekir.
- **Kanal tercihinin hangi yorumdan geldiğini gör.** **Ayrıntılar → Kanal tercihlerinin incelemesi** bölümünden incelenen sahneye, kaynak yoruma veya örnek sahneye git. Yeni işlerde kaydedilen kaynak bağlantısı, tercih kanal listesinden kaldırılsa da ilgili sürümde kalır.
- **TikTok denemelerinde iki sürümün üçüncü gününü karşılaştır.** **Ayrıntılar → Yayın denemeleri**, aynı hesaptaki gönderilerin yayından sonraki 72–84. saat ölçümlerini yan yana gösterir. Sonraki ölçümleri **Son ölçümler** altında açabilirsin. İki sürüm için aynı aralıkta ölçüm bulunmadığında panel en son kayıtları gösterir.
- **Kanalın TikTok yayınlarını tek yerde gör.** **Kanallarım → Değerlendirme → TikTok performansı**, son on yayın kaydını ve varsa gönderi ölçümlerini gösterir. Bir kaydı seçerek yayımlanan sürümün paketini açabilirsin.
- **TikTok yayın ölçümlerini gör.** **Kanallarım → TikTok → Ölçüm izni ver** adımından sonra **Yayın paketi → TikTok taslağı → Ölçümleri yenile** ile gönderi başına izlenme, beğeni, yorum ve paylaşım sayısını görebilirsin. Ölçüm zamanı aynı ekranda görünür. TikTok uygulamasında Display API erişimi gerekir.
- **TikTok gönderisini doğru sürümden aç.** **Yayın paketi → TikTok taslağı** altında platformun doğruladığı herkese açık gönderiler görünür. Bir taslaktan birden fazla gönderi yayımlandığında her biri kendi bağlantısıyla açılır. TikTok bağlantısı ve taslak aktarımı izni gerekir.
- **Kanal değerlendirmesinde seçilen sürümleri aç.** **Kanallarım → Değerlendirme** içinde kaydettiğin sürümleri görebilirsin. Tekrarlanan bir yorum türünü veya kalite bulgusunu açıp ilgili projelere git. **Duran işler** bölümünde kaynak ve cihaz bağlantısı gibi nedenlerle duran projelerin aşaması da görünür.
- **Üretim sırası değiştiğinde güncel durumu gör.** İş başka bir sekmede bekletilir, başka bilgisayara taşınır veya Windows işi alırsa eski komut durur. Panel sırayı yeniler ve nedenini ilgili işin altında gösterir. Güncel durum için uygun olan işlemi oradan seçebilirsin.
- **Eksik düzeltmeyi yeni sürümden sürdür.** **Ayrıntılar → Sürüm farkları** bölümünde açık kalan yorum için **Bu sürümde yeniden yorumla** seçeneğini kullan. Yorumun metni ve türü yeni sürümde taslak olarak açılır. Uygun sahne veya zaman aralığı korunur. Taslağı düzenleyip ekledikten sonra **Yorumları uygula** ile yeni sürümden devam edebilirsin.
- **Büyük hesaplarda veri indirme.** **Hesap → Hesap verilerini indir (JSON)** seçeneği, kayıtlar hazırlanırken dosyayı indirmeye başlar. Mevcut JSON dosya biçimi korunur.
- **Bekletilen iş otomatik üretim sırasını kilitlemez.** Sırada duraklatılan iş beklerken hazır bilgisayar yeni otomatik işi alabilir. Çalışan bir iş duraklatılırsa **Otomatik üretim** paneli bunu gösterir. İzleme modu ve hazırlık gibi durumlarda Windows’un bildirdiği gerçek nedeni aynı yerde görebilirsin.
- **Misafir incelemesinde kaldığın saniyeye dön.** Videonun bulunduğu bilgisayar tekrar bağlandığında inceleme sayfasında **Kaldığın yerden aç** seçeneği görünür. Yorum izni değişirse taslak ekranda kalır. Bağlantı iptal edildiğinde oynatıcı kapanır.
- **Yayın ZIP’ini güncel açıklamalarla indir.** **Yayın paketi → Yayın ZIP’ini indir** seçili sürümün ana videosunu, kapağını, altyazısını, kaynaklarını ve kaydettiğin Instagram ile TikTok açıklamalarını tek dosyada toplar. İlk üretimin ZIP’i **Proje arşivi** altında durur.
- **Bağlı sahnenin neden yenilendiğini gör.** **Ayrıntılar → Sürüm farkları**, görseli başka bir sahnenin güncel karesine göre hazırlanan sahneyi ve kaynak sahnenin numarasını gösterir.
- **Eski bildirimlere dön.** **Bildirimler** panelinde yeni ve eski sayfalar arasında gezebilir, her sayfayı ayrı ayrı okundu işaretleyebilirsin. Okunmamış sayısı, seçili kanal ve sıklık tercihine uyan eski kayıtları da kapsar. Yeni bildirimler sayaca eklenirken açık sayfa yerinde kalır.
- **Hesap kurtarmayı ilk kullanımda ayarla.** İlk kullanım kartından kurtarma kodu oluşturup kopyalayabilirsin. **Hesap → Kurtarma kodu** geçerli bir kodun olup olmadığını gösterir. Kodu kullandıktan veya parolanı değiştirdikten sonra yenisini oluşturabilirsin.
- **Müziğin hangi sahnede çaldığını gör.** İnceleme ekranında **Kurgu izleri → Müzik**, Windows 0.2.61 veya sonraki sürümlerle hazırlanan videonun müzik aralıklarını açar. Bir aralığı seçince oynatıcı o ana gider. Parça ve lisans bilgisi **Ayrıntılar → Kaynaklar** bölümünde görünür.
- **Yorumları uygulamak için neyi beklediğini gör.** Arşivdeki projede yorumların yanında **Arşiv durumunu gör** düğmesi çıkar. Geri yükleme tamamlanınca **Yorumları uygula** yeniden açılır. Bilgisayar çevrimdışıyken yorumları sıraya alabilirsin. Gönderim hatası aynı düğmenin yanında görünür.
- **Eski sürümden yeni sürüme bak.** Projede **Karşılaştır** düğmesini eski sürümde de açabilirsin. Birden fazla seçenek varsa **Karşılaştırılan sürüm** alanından diğer videoyu seç. İzlediğin saniye ve yazmakta olduğun yorum korunur.
- **Kanalın yayın sınırlarını belirle.** **Kanallarım → Tercihler** bölümünde bir kuralı **Yayın sınırı** olarak kaydet. Atanan Windows bilgisayarı bu denetimi desteklemiyorsa üretim sırasında güncelleme gerektiği görünür. Windows 0.2.57 ve sonraki sürümlerle çalışır.
- **Oturumu kapatınca cihazdan aktarım da durur.** **Hesap → Açık oturumlar** bölümünde başka bir tarayıcının oturumunu kapattığında o tarayıcıdaki video oynatma ve devam eden medya indirmeleri kesilir. Diğer açık oturumlar ve bağlı Windows bilgisayarı çalışmaya devam eder.
- **Bilgisayar bağlanınca kaldığın yerden izle.** Proje ekranı cihazın geri geldiğini sayfayı yenilemeden gösterir. **Devam et** videoyu kaydedilen konumdan açar. Sürüm değiştirirken bekleyen oynatma isteği iptal edilir.
- **Yorumun hangi revizyonda olduğunu gör.** Kaynak sürümdeki yorumlar, revizyonun sırada olduğunu, başladığını veya neden durduğunu gösterir. Yeni sürüm hazır olduğunda yorumdan ilgili sonuca git. Değişiklikle eşleşmeyen yorum açık kalır ve iş sonradan başlatılsa da açık inceleme ekranı güncellenir.
- **Üretim sırasındaki işi neyin beklettiğini gör.** Kuyruk ve proje ekranı, atanan bilgisayarın bağlantısını, seçilen anlatım dilini ve eksik hazırlığı gösterir. Hazır anlatım kaydı olan işin durumu bu kaydı dikkate alır. **Bilgisayarı değiştir** penceresi seçtiğin cihaz hazır olduğunda güncellenir. Fikir üretimi ve video hazırlığı kendi durumlarıyla görünür.
- **Bölümlerini ve sosyal yayınlarını aynı takvimde gör.** **Takvim → Haftalık plan** bölümünde tarihli taslakları, planlanan Reels yayınlarını, TikTok teslimlerini ve paylaşım kayıtlarını takip et. Haftayı veya kanalı seç ve yayın satırından ilgili sürümü aç. Bölüm tarihlerini **Seriler** görünümünden yönetebilirsin.
- **Güncel Windows paketine panelden ulaş.** Giriş ekranı, ilk kullanım rehberi ve **Yenilikler**, yayımlanan son önizlemenin kurulum ve taşınabilir dosyalarını açar. İki paket de hazır olduğunda indirme bağlantıları kendiliğinden güncellenir.
- **Yorum taslağın yenilemeden sonra açık kalır.** Aynı sekmede projeye döndüğünde yorumun metni, türü ve sahnesi veya zaman aralığı geri gelir. Gönderim sırasında bağlantı kesilirse **Yorum ekle** ile tekrar dene. Cloud aynı gönderimi tek kez kaydeder.
- **Hızlı geçen altyazıya yorum yaz.** **Yayın görünümü → Altyazı okuma hızı** altında metni ve zaman aralığını gör. **Yorum yaz** doğru aralıkta bir taslak açar. Düzenleyip eklediğinde yorum normal revizyon akışına girer.
- **Reels ve TikTok görünümlerini ekibinle incele.** İnceleyiciler ve üreticiler **Yayın görünümü** bölümünde platform videosunu, ekran kılavuzunu ve seçilen kapağı açabilir. Kapak seçimini ve yayın işlemlerini proje sahibi yönetir.
- **Projende bir ekiple çalış.** **Proje ekibi** bölümünde bir CueToCut kullanıcısına inceleyici veya üretici rolü ver. İnceleyici videoyu izleyip kendi yorumlarını düzenler. Üretici ayrıca yorumları uygular ve işi atanmış bilgisayarda yeniden dener. Proje sahibi üyeleri ve yayın işlemlerini yönetir. Ekip üyeleri projeyi **Projeler → Benimle paylaşılanlar** altında bulur.
- **TikTok teslimini bildirimlerden takip et.** Gelen kutusuna ulaşan taslak, doğrulanan yayın ve işlem gerektiren aktarım ayrı bildirimler olarak görünür. **TikTok ayrıntısını aç** tam o sürümün yayın paketine gider. Bildirimde aktarımın durma nedeni varsa gösterilir. Her aktarım denemesinde aynı sonuç bir kez kaydedilir.
- **Otomatik üretim durduğunda iki nedeni de gör.** Arka arkaya iki otomatik iş durursa **Bildirimler → Durma raporunu aç** üzerinden her iki çalışmanın takıldığı aşamayı ve gerekçesini incele. Kanalı **Otomatik üretim → Otomatik üretimi yeniden başlat** ile açabilirsin. Rapor yeniden başlattıktan sonra da kayıtlı kalır.
- **Projelerden hangi sürümün paylaşıldığını gör.** Instagram ve TikTok sütunları kayıtlı paylaşımın ve devam eden yayın işleminin sürümünü ayrı gösterir. Yayın için seçtiğin sürümü aynı satırdan açabilir, **Önceki sürümü paylaşıldı** filtresiyle son sürümü henüz paylaşılmamış projeleri bulabilirsin. Kullanıcının iptal ettiği işler **İptal edildi** olarak görünür.
- **Marka ve model adlarının okunuşunu belirle.** **Kanallarım → Düzenle → Telaffuz** bölümünde yazılışı, okunuşu ve dili kaydet. Başlayan iş kendi okunuşlarını saklar. Atanan bilgisayarda güncelleme gerekiyorsa proje bunu gösterir.
- **Yenilikleri Cloud panelinde oku.** Giriş ekranındaki **Yenilikler** bağlantısı ve **Hesap → CueToCut’ta yenilikler**, paneldeki değişikliklere, yayımlanmış Windows sürümlerine ve sıradaki geliştirmelerin ayrıntılarına ulaşmanı sağlar.
- **Revizyon geldiğinde incelemeye kaldığın yerden devam et.** Yeni sürüm hazırsa panel haber verir. **Yeni sürümü aç** ile istediğin zaman geçebilirsin. Aynı sekmede önceki sürüme döndüğünde yazdığın yorumun metni, türü ve zaman aralığı geri gelir.
- **Son fikir isteğine başka bir tarayıcıdan dön.** Aynı hesapla **Yeni video** ekranını açıp kanalı seç. **Fikir bul**, kanalın son isteğindeki konuları, varsa ortak fikri ve tamamlanamayan önerilerin nedenini gösterir. Buradan önerileri panoya kaydedip üretim sırasına alabilirsin. Yeni istekler Cloud güncellemesiyle hatırlanır.
- **İndirmeden önce bilgisayarını kontrol et.** Kayıt ekranında **Bilgisayarım hazır mı?** bölümünü aç. Windows paketi, ekran kartı ve model indirmeleri için gerekenleri gör.
- **TikTok paketi eksikse nedenini gör.** **Yayın paketi** ve TikTok önizlemesi, videonun hazırlık, görüntü, ses veya kapak denetiminde nerede takıldığını gösterir. Onaylanan ana video ve altyazı indirilebilir. Windows 0.2.50 yayımlandı. Panel güncellemesi Cloud dağıtımını bekliyor.
- **Önceki üretim denemelerini aç.** Projede **Üretim geçmişi** bölümünde son 20 denemenin durumunu, durma nedenini ve kaydedilen adımları gör. Ek süreyle devam ettiğinde ilk duruş raporu da burada kalır. Bir deneme video ürettiyse aynı yerden sürümü açabilirsin. Proje kayıtlarını indirirken geçmiş de ZIP’e eklenir.
- **Windows’u bağladıktan sonra sıradaki adımı gör.** İlk kullanım rehberi, bilgisayar çevrimdışıysa CueToCut’u açmanı söylüyor ve kanalının anlatım dili için hazırlık gerekip gerekmediğini gösteriyor. Taslağın veya başlamış bir projen varsa onu doğrudan açabilirsin. İlk klibin geldiğinde projeler ekranında görünür.
- **Projeler ekranında TikTok taslaklarını takip et.** TikTok sütunundan aktarımın durumunu gör ve ilgili video sürümünü aç. Aktarılan, TikTok gelen kutusuna ulaşan ve kontrol gerektiren projeleri filtreleyebilirsin. Projenin daha önce yayımlanan bir sürümü varsa tabloda görünür.
- **Hazır videoyu TikTok taslağına gönder.** **Yayın paketi → TikTok taslağı** bölümünde videoyu izle, hedef hesabı kontrol et ve gönder. Video bağlı Windows bilgisayarından aktarılır. CueToCut, TikTok gelen kutusuna ne zaman ulaştığını gösterir. Düzenlemeyi ve paylaşımı TikTok’ta tamamlarsın. Canlı TikTok taslak izni bekliyor.
- **TikTok hesabını kanalına bağla.** **Kanallarım → TikTok** üzerinden bağlı profili ve bağlantı durumunu gör. Erişimi CueToCut’tan veya TikTok’un bağlı uygulamalar ayarından kaldırabilirsin. Bu bağlantı profil okuma izniyle çalışır. Canlı TikTok kurulumu bekliyor.
- **Kanalında hangi sürümün inceleme beklediğini gör.** **Kanallarım → Değerlendirme** yeni revizyonları ve açık yorumları sürüm numarasıyla gösterir. Bir satırdan ilgili sürüme geçebilirsin. Karşılaştırıp eski sürümde kalmayı seçtiğinde yeni sürüm inceleme listesinden çıkar.
- **İlk yanıtı bekleyen aktarımları gör.** Yetkili operatörler **Hesap → Cloud işletimi** ekranında Windows bilgisayarından yanıt bekleyen video ve dosya isteklerini etkin aktarım olarak görür. İstek tamamlandığında veya bağlantı kapandığında sayaç güncellenir.
- **Videodan Reels veya TikTok kapağını seç.** **Yayın görünümü** ekranında bir kareye gidip **Bu kareyi kapak yap** düğmesine bas. Kapak o platformun önizlemesine ve ZIP dosyasına girer. İki platformun kapağı ayrı seçilir ve önerilen kapağa dönülebilir. Windows 0.2.48 gerekir.
- **Yayın görünümünde platform çıktısını izle.** TikTok’u seçtiğinde varsa paketteki video ve kapak açılır. Reels görünümü profil kapağını gösterir. Geçiş sırasında izlediğin saniye korunur. TikTok dosyası olmayan sürümlerde panel kılavuzun ana videoda gösterildiğini belirtir.
- **Reels ve TikTok paylaşım metnini düzenle.** **Yayın paketi** ekranında istediğin platformun metnini seçip **Düzenle**. Kaydettiğin metin o sürümün platform ZIP’ine ve proje dışa aktarımına eklenir. Kaynak atıfları korunur. **Önerilen metne dön** ile CueToCut’un hazırladığı metni geri alabilirsin.
- **Klip bağlantısını açık Cloud sekmesinde aç.** Windows’tan kopyaladığın bağlantı ilgili proje ve sürüme gider. Tarayıcıda geri ve ileri giderek açtığın bağlantılara dönebilirsin. Sürüm bulunamazsa panel bunu gösterir.
- **Paylaşılan videoya zaman damgalı yorum al.** **İncelemeye aç** ekranında bağlantıya izleme ve yorum izni ver. Misafir videonun bir anına yorum bırakabilir. Yorumu seçili sürümde **Dış inceleme** etiketiyle gör ve istersen **Revizyona ekle**. Bekleyen yorumlar Cloud güncellemesi ve yedekten geri yükleme sırasında korunur. Bağlantının yorum iznini sonradan değiştirebilir veya bağlantıyı iptal edebilirsin.
- **Kanal tercihlerinin sürümde nasıl göründüğünü incele.** Videonun **Ayrıntılar → Kanal tercihlerinin incelemesi** bölümünde üretim sırasında geçerli olan tercihi, ilgili sahneyi ve inceleme notunu gör. Tercih sonradan değişse veya silinse de sürümün kaydı korunur. Yeni Windows paketi inceleme sonucunu Cloud’a iletir.
- **Tahmini kalan süreyi gör.** Proje ekranı, aynı bilgisayarda tamamlanan benzer işler üzerinden yaklaşık kaç dakika kaldığını gösterir. İş beklenenden uzun sürerse panel bunu belirtir. Duraklatıldığında veya bilgisayardan güncel bilgi gelmediğinde son ölçülen süre görünür.
- **Gerçek görüntü araması durduğunda kaynakları gör.** Başarısız işin proje ekranında **Görüntü araması** bölümünü aç. Hangi sahnede durduğunu, hangi kaynakların tarandığını ve hangi bağlantıların eksik olduğunu incele. Panel eksik bağlantıları Windows’ta nereden açabileceğini gösterir. Revizyon durursa önceki sürüm ve yorumları projede kalır. Rapor, yeni Windows paketiyle birlikte çalışır.
- **Otomatik üretim bilgisayarını değiştir.** Kanalın otomatik üretim ayarlarında başka bir bilgisayar seçtiğinde başlamamış işler aynı projeyle yeni bilgisayara geçer. Devam eden çalışmanın hangi bilgisayarda sürdüğünü panel gösterir.
- **Otomatik üretimin neden beklediğini gör.** **Kanallarım → Değerlendirme → Otomatik üretim** çalışma saatini, günlük sınırı, bilgisayar bağlantısını veya eksik Windows hazırlığını gösterir. Bugün kaç otomatik çalışma başlatıldığını ve duraklatılmış işe nereden devam edeceğini aynı ekranda görebilirsin.
- **Panodaki fikri takvime ekle.** **Fikir panosu → Takvimde planla** ile fikri kendi kanalındaki bir seriye tarihli taslak olarak kaydet. Seri yoksa aynı ekranda oluştur. Taslağı panodan veya takvimden açıp üretime hazır olduğunda sıraya alabilirsin.
- **Yayın gerekçesini kanal tercihi olarak kaydet.** Projede **Yayın seçiminin gerekçesi** bölümünü aç. Sonraki fikir ve videolarda kullanmak istediğin notu düzenleyip kanala ekle. Kayıtlı tercihten kaynak video sürümüne dönebilirsin.
- **Kanal tercihleriyle fikir bul.** Kanalına kaydettiğin açılış, anlatım ve tempo tercihleri yeni fikir isteklerine de eklenir. Sonuçta **Fikir isteğine eklenen tercihler** bölümünden o işte hangi notların kullanıma sunulduğunu görebilirsin. Bir tercihi düzenlediğinde sonraki istekler güncel metni alır.
- **Eski projelerde arşiv ayarları.** Arşiv ayarlarını kütüphanenin daha eski sayfalarından açtığın projelerde de kaydedebilirsin. Geri yükleme bilgisayarı çevrimdışıysa panel, bağlantı döndüğünde işlemin devam edeceğini gösterir.
- **Üretim sırasında bilgisayar bağlantısını takip et.** Projeler ve Üretim sırası, işi alan bilgisayar çevrimdışı olduğunda bunu gösterir. Bilgisayar bağlıyken son ilerleme bildirimi gecikirse proje ekranı son aşamayı ve süre ölçümünü gösterir. Yeni bildirim geldiğinde aynı işin durumu güncellenir.
- **Örnek klibe yorum bırak.** Windows bilgisayarını bağlamadan bir klibi oynat, istediğin saniyede yorum yaz ve yorumdan aynı ana dön. Bilgisayar hazırlanırken kanalını oluşturabilir, alıştırmayı sonradan **Projeler → Örnek klibi incele** üzerinden yeniden açabilirsin.
- **Üretim sırası seçilen dili dikkate alır.** CueToCut, Türkçe ve İngilizce işleri o dil için hazır bilgisayara verir. Bekleyen projede hangi dilin hazırlanması gerektiğini görebilirsin. Otomatik bilgisayar seçimi Windows 0.2.40 ile dil hazırlığını kullanır.
- **Geçmiş projelerden kaynak seç.** **Kanallarım → Kaynaklar** bölümünde önceki sürümlerde kullanılan arşiv görsellerini bul. Kaynağı, izin kaydını ve kullanıldığı sürümü aç. Seçtiğin görseller sonraki bilgilendirici videolarda aday olur. Windows 0.2.40, kullanmadan önce izinlerini ve konuya uygunluklarını tekrar denetler.
- **Üretimde geçen süreyi gör.** Proje ekranı, Windows 0.2.40’tan gelen son süre ölçümünü ve işin süre sınırını gösterir. İş bittiğinde toplam süre görünür.
- **Parolanı hesap ayarlarından değiştir.** **Hesap → Parolayı değiştir** bölümünde mevcut parolanla yeni bir parola kaydet. Bu tarayıcıda çalışmaya devam edebilirsin. Diğer tarayıcı oturumları kapanır ve önceki kurtarma kodu geçersiz olur. Bağlı Windows bilgisayarları iş almaya devam eder.
- **Örnek gönderiden kanal tercihi öner.** Windows 0.2.40 fikir kartında örneğe dayanan bir anlatım önerisi oluşturduğunda **Tercihi incele** ile öneriyi ve kaynak metni aç. İstersen düzenleyip kanal tercihlerine kaydet.
- **Kanalını örnek gönderilerle tanıt.** Kanal ayarlarına beğendiğin anlatım metinlerinden veya gönderi açıklamalarından en fazla üç örnek ekle. CueToCut bunları yeni fikirlerin ve videoların üslubu için kullanır. Bir iş başladıktan sonra kullanılan örnekleri projeden okuyabilirsin.
- **Proje bildirimlerini tek yerde gör.** Bir video hazır olduğunda veya üretim durduğunda **Bildirimler** üzerinden ilgili projeye git. Bildirimleri kanal bazında filtrele, günlük özete geçir veya kapat.
- **Instagram yayın bildirimleri.** Yeni Reels yayımlandığında, yayın durduğunda veya sonucu kontrol etmek gerektiğinde **Bildirimler** bölümünde görünür. Bildirim ilgili sürümün yayın ayrıntısını açar. Kanal ve günlük özet tercihlerin yayın bildirimleri için de geçerli.
- **Instagram yayın durumunu projelerden takip et.** Planlanan saati, onay bekleyen ve duran yayınları proje listesinde gör. Bekleyen veya işlem gerektiren yayınları süz. Duruma tıkladığında ilgili sürümün yayın ayrıntıları açılır.
- **Planlı Reels için son yayın saati.** Planladığın yayının gecikmesine 15 dakika, 1 saat veya 4 saat izin ver. Süre dolarsa henüz gönderilmemiş yayın durur. Açıklaman saklanır ve yeni bir saat seçebilirsin. Instagram hesabının bağlı olması gerekir.
- **Yorumu geri çek.** Vazgeçtiğin bir yorum sonraki revizyonlara ve baştan denemelere girmez. Yorum geçmişte okunabilir ve geri çekme işlemini geri alabilirsin.
- **Revizyondan önce yorum düzenleme.** Yorumun metnini, türünü, sahnesini veya zaman aralığını düzeltebilirsin. Revizyona alınan yorumlar iş ve sürüm geçmişinde kendi metniyle saklanır.
- **Sürüm karşılaştırmasında ses seçimi.** İki sürüm aynı saniyede ilerlerken dinleyeceğin sürümü seç. Kaynak sürüm listede görünmeyecek kadar eski olsa da açılabilir. Cihaz çevrimdışıysa karşılaştırmayı aynı ekrandan yeniden deneyebilirsin.
- **Bildirim merkezi.** Hazır videoları, yeni revizyonları ve bekleyen işleri tek yerden takip et. Bildirimden ilgili sürümü aç. Bildirimler için tüm kanalları veya tek kanalı seçebilir, günlük özeti açabilirsin.
- **Tüm proje kütüphanesinde arama.** Eski projeleri ad, kanal, seri veya bilgisayar üzerinden bul. Listeyi arşiv ve Instagram ya da TikTok paylaşım durumuna göre süz. Bir projeden döndüğünde araman ve bulunduğun sayfa korunur.
- **Bekleyen iş için bilgisayarı değiştir.** Üretim sırasında başka bir bağlı Windows bilgisayarı seçebilir veya uygun bilgisayar seçimini CueToCut’a bırakabilirsin. Proje, iş ve varsa bekletme durumu korunur. Yerel dosyaya bağlı işler kendi bilgisayarında kalır.
- **Hazır metin için süre kontrolü.** Üretim özeti, senaryonun altyazı için en az kaç saniye gerektirdiğini gösterir. 15 saniye yetersizse uygun metinlerde tek adımda 30 saniyeye geçebilirsin. Metni düzenleyebilir veya taslak olarak saklayabilirsin.
- **Yorumların revizyon sonucu.** **Sürüm farkları** hangi yorumlar için ilgili sahnelerde değişiklik bulunduğunu gösterir. Kısmi sonuçlar ve yeniden incelenecek yorumlar kaynak sürümde açık kalır. Oradan yeni bir revizyon başlatabilirsin.
- **Ölçümleriyle kalite raporu.** Yeni sürümlerde **Ayrıntılar → Kalite raporu** ses düzeyi, altyazı zamanlaması ve diğer teknik kontrollerin sonuçlarını gösterir. Eksik ses veya okunamayan video, ilgili kontrolün gerekçesiyle görünür. Ölçümler Windows 0.2.37 ve sonraki sürümlerden gelir.
- **Bilgisayarın son bağlantısı.** Çevrimdışı bir bilgisayarın Cloud’a en son ne zaman bağlandığını **Bilgisayarlarım** bölümünde görebilirsin. Bağlantıyı kaldırmadan önce panel, izleme ve üretim işlerine etkisini gösterir.
- **Otomatik bilgisayar seçimi.** Yeni bir videoyu **Otomatik** seçeneğiyle sıraya al. İşi ilk uygun ve hazır Windows bilgisayarı alır. Taslağa eklediğin dosyalar belirli bir bilgisayardaysa üretim o bilgisayarda yapılır.
- **Hazırlık durumu.** Yeni video ekranı, Windows’un neden işi beklettiğini ve üretime hazır olduğunda sıranın nasıl ilerleyeceğini gösterir.
- **Yayın denemeleri.** Aynı projeden iki sürümün girişini, kapağını veya anlatımını karşılaştır. Instagram ölçümleri bağlandıysa iki sürümün sonuçlarını aynı ekranda incele.
- **Fikirlerde Instagram sonuçları.** Bağlı kanalda yeterli yayın verisi olduğunda fikir önerileri, kanalın izlenme, izleme süresi veya etkileşim hedefini kullanabilir. Instagram hesabı bağlantısı kurulum gerektirir.
- **Yoğun cihazda yeniden deneme.** Bir bilgisayarın eşzamanlı aktarım kapasitesi dolduğunda Cloud durumu açıklar ve tekrar deneme seçeneği sunar.
- **Hizmet durumu.** Etkin aksamalar ve planlı bakım panelde görünür. Hizmet durumunu ve duyuru geçmişini giriş yapmadan açabilirsin.
- **Cloud işletimi.** Yetkili operatörler iş kuyruğundaki gecikmeleri ve medya aktarım durumunu tek ekranda görebilir.
- **Cloud sürüm ve yedek doğrulaması.** Dağıtım provası, güncelleme ve geri dönüş sırasında hesapların, yorumların ve bekleyen işlerin korunmasını sınar. Yedek ayrı bir veritabanına yüklenir. Cihaz tekrar bağlandığında klibin açıldığı ve güncel açıklamaların yayın ZIP’inde yer aldığı doğrulanır.
- **Meta üzerinden hesap seçimi.** Meta’nın hesap seçim ekranında seçtiğin profesyonel Instagram hesabı ilgili CueToCut kanalına bağlanır. Canlı bağlantı için Meta kurulumu da gerekiyor.

## Cloud · Instagram bağlantısı gereken özellikler

Instagram hesabının canlı bağlantısı kurulum bekliyor. Yayın ve ölçüm işlemleri bağlantı açıldığında kullanılabilir.

- **Reels’i formda gördüğün hesaba sırala.** **Yayın paketi → Instagram’da paylaş** hedef hesabı formda gösterir. Bağlantı değişirse yayın durur. Açık formdaki açıklama ve seçilen saat korunur. Güncel hesabı kontrol edip yeniden sıraya alabilirsin. Cloud dağıtımı bekliyor.
- **Reels açıklamasındaki kaynak atıfları korunur.** **Yayın paketi → Instagram’da paylaş** ekranında gerekli atıflar eksikse yayın sıraya girmez. Düzenlediğin metin ekranda kalır ve hangi kısmı geri eklemen gerektiği görünür. Cloud dağıtımı bekliyor.
- **Cloud sürümü geri alındığında son yayın saati korunur.** Süresi dolan Reels durur ve açıklaman saklanır. Hâlâ süresi olan yayın, son saati uygulayabilen Cloud sürümü geri gelene kadar bekler. Durumu **Yayın ayrıntıları** ekranında görüp yeni bir saat seçebilirsin. Cloud dağıtımı bekliyor.
- **Cloud sürümü geri alındığında Reels kapağı korunur.** Seçtiğin kapakla sıraya alınmış yayın, güncel Cloud sürümü geri gelene kadar bekler. Bekleme nedeni **Yayın ayrıntıları** ekranında görünür. Yayın süresi hâlâ geçerliyse kayıtlı kareyle devam eder. Cloud dağıtımı bekliyor.
- **Seçtiğin kapağı Reels yayınına taşı.** **Yayın paketi → Instagram’da paylaş** ekranı kullanılacak kapak karesini gösterir. Yayın sıraya girince o kare yayın kaydına bağlanır. Başka bir sekmede kapak değişirse form güncel kareyi gösterip yeniden onay ister.
- **Profesyonel hesabı bağla.** **Kanallarım → Instagram** üzerinden bağlı hesabı ve yayın izinlerini gör. Bağlantıyı aynı ekrandan kaldırabilirsin.
- **Reels’i sıraya al.** **Yayın paketi → Instagram’da paylaş** bölümünde açıklamayı düzenle ve hemen veya seçtiğin saatte yayınla. Bekleyen bir yayını iptal edebilirsin. Video, bağlı Windows bilgisayarı üzerinden aktarılır.
- **Kanal için otomatik paylaşım.** Kanalda ayrıca izin verdiğinde, bu ayardan sonra başlatılan ve kalite kontrolünden geçen otomatik üretimler yayın sırasına alınır. Ayarı kapatmak, henüz gönderilmemiş otomatik yayınları durdurur.
- **Yayımlanmış Reels’i projeye bağla.** Instagram’da daha önce yayımladığın gönderiyi ilgili CueToCut sürümüyle eşleştir. Gönderinin durumunu ve ölçümlerini proje içinde takip et.
- **Instagram sonuçlarını gör.** Instagram’ın paylaştığı izlenme, etkileşim ve izleme süresi ölçümlerini yayınlanan sürümde incele.
- **Instagram bağlantı ve veri kontrolleri.** Instagram’da CueToCut erişimini kaldırdığında bağlantı kapanır. Instagram üzerinden veri silme başvurusu gönderdiğinde silme durumunu takip edebilirsin. CueToCut projelerin hesabında kalır.

## 7 Aralık 2026 · Windows 0.2.75 önizlemesi

- **Hareketli çekimin ortasındaki donmayı yakala.** CueToCut, hareket durup uzun bir aradan sonra yeniden başladığında ilgili sahneyi ve zaman aralığını kalite raporunda gösterir. Yeniden üretilebilen çekimi aynı planla tekrar dener.
- **Cihaz bağlantısına aynı kodla devam et.** İnternet, bilgisayarı bağlarken kesilirse CueToCut bağlantıyı tekrar dener. Uygulamayı yeniden açtığında yarım kalan kod ekrana gelir. Kodun süresi dolmadıysa **Cihazı bağla** ile aynı kaydı tamamlayabilirsin. Güncel Cloud dağıtımı gerekir.

0.2.74’ten yükseltme, geri alma, temiz kurulum, kaldırma ve taşınabilir açılış doğrulandı. GitHub’dan indirilen iki paketin SHA-256 özetleri eşleşti. Kurulum dosyası imzasızdır. [Windows 0.2.75 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.75-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47916216878)

## 7 Aralık 2026 · Windows 0.2.74 önizlemesi

- **Video araçları kurulumuna kaldığın yerden devam et.** İnternet kesilirse veya indirmeyi durdurursan aynı üretim diskinde **Video araçlarını kur** seçeneğini yeniden aç. CueToCut kalan alanı kontrol eder ve tamamlanan arşivi doğruladıktan sonra kurar.
- **Kendi anlatım kaydını kullan.** **Taslak dosyaları → Anlatım kaydını hazırla** adımından sonra hazır üretim araçları kayıtlı sesle çalışabilir. CueToCut modeli indirmeden önce hedef diskte yer açılması gerekip gerekmediğini gösterir. Konuşma çözümlemesi yarıda kalırsa sonraki deneme altyazı zamanlarını yeniden çıkarır.
- **Her klibi doğru sürümle incele.** Eklediğin dosyanın içeriği değişirse eski sürüm o dosyayı oynatmaz. İçeriği aynı kalan dosyayı yeniden seçersen yorumlarınla birlikte önceki sürüme dönersin. Üretim klasörü taşındığında içeriği doğrulanan kopya aynı sürümden açılır.
- **Yayın dosyalarını teslimden önce doğrula.** CueToCut yeni sürümün videosunu, altyazısını, kapaklarını ve platform dosyalarını denetler. Kalite kontrolünden sonra değişen bir dosya cihazdan aktarılmaz.

Temiz kurulum, önceki yayımlanan 0.2.72’den yükseltme, geri alma, kaldırma ve taşınabilir açılış geçti. Kurulum dosyası imzasızdır. [Windows 0.2.74 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.74-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47905532796)

## 7 Aralık 2026 · Windows 0.2.72 önizlemesi

- **Arşivden dönen dosyalar yeniden doğrulanır.** Geri yükleme onayı kesilirse CueToCut bir sonraki denemede bilgisayardaki dosyaların içeriğini kontrol eder. Arşivle eşleşmeyen dosyalar korunur.
- **Üretim hazırlığında ekran kartını doğrula.** CueToCut, görsel üretim aracının kullandığı ekran kartını doğrulayamazsa **Üretim hazırlığı** ekranında yeniden denetleme adımını gösterir. Model indirme adımı ve sıradaki video işleri doğrulamadan sonra açılır. Hazır klipleri izlemeye devam edebilirsin.

Temiz kurulum, 0.2.71’den yükseltme, geri dönüş, kaldırma ve taşınabilir açılış geçti. GitHub’dan indirilen iki dosyanın SHA-256 özetleri eşleşti. Kurulum dosyası imzasızdır. [Windows 0.2.72 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.72-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47884799571)

## 7 Aralık 2026 · Windows 0.2.71 önizlemesi

- **Üretime hazırlanmak için sıradaki adımı gör.** Windows, eksik video aracı veya model olduğunda yapabileceğin işlemi **Üretim hazırlığı** ekranının üstünde gösterir. Diskte yer açman gerekiyorsa bu adımı öne alır. Hazırlık açıklaması Cloud’da bilgisayar durumunda ve bekleyen video işinde de görünür.
- **Cloud bağlantısı geri geldiğinde kliplerini yeniden aç.** CueToCut, oynatma bağlantısı geçici olarak kapanırsa ilk denemeyi iki saniye sonra yapar. Kesinti uzadığında denemeleri seyrekleştirir ve Cloud döndüğünde kayıtlı cihazıyla yeniden bağlanır.
- **Reels ve TikTok altyazı kontrastını ölç.** Windows, her platform için en düşük kontrast ölçümünü zamanıyla birlikte kaydeder. Tarayıcıda ölçümün yapıldığı ana gitmek için sıradaki Cloud güncellemesi gerekir.

Temiz kurulum, 0.2.70’ten yükseltme, geri dönüş, kaldırma, taşınabilir açılış ve yayımlanan iki dosyanın SHA-256 doğrulaması geçti. Kurulum dosyası imzasızdır. [Windows 0.2.71 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.71-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47871338774)

## 7 Aralık 2026 · Windows 0.2.70 önizlemesi

- **Görsel model indirmesinden önce diski ve klasörü gör.** CueToCut, ComfyUI uygun bir klasör bildirdiğinde doğrudan onay ekranını açar. İndirme boyutunu ve boş alanı burada görürsün. ComfyUI seçtiğin farklı konumu bildirmediyse uyarı indirmeden önce görünür.
- **Yarım model indirmelerinden yer aç.** **Depolama → Yarım indirmeleri yönet** ile son model klasöründeki yarım indirmelerin boyutunu gör. Bir klasörü seçip vazgeçtiğin indirmelerin geçici dosyalarını onaylayarak silebilirsin.

Temiz kurulum, 0.2.69’dan yükseltme, geri dönüş, kaldırma, taşınabilir açılış ve yayımlanan iki dosyanın SHA-256 doğrulaması geçti. Kurulum dosyası imzasızdır. [Windows 0.2.70 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.70-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47858446146)

## 7 Aralık 2026 · Windows 0.2.69 önizlemesi

- **Geçici kaynak kesintisinden toparlan.** Google Görseller ve YouTube araması kısa süreli bir bağlantı veya sağlayıcı hatasında bir kez yeniden denenir. CueToCut kota veya yetki sorunu olan bağlantıda isteği durdurur.
- **Taşıma kesilirse dosyaları yeniden doğrula.** CueToCut kurtarma sırasında dosya içeriğini yeniden okur. Yeni klasördeki dosyalar doğrulamadan sonra değişirse önceki kopyayı korur.

Temiz kurulum, 0.2.68’den yükseltme, geri dönüş, kaldırma, taşınabilir açılış ve yayımlanan iki dosyanın SHA-256 doğrulaması geçti. Kurulum dosyası imzasızdır. [Windows 0.2.69 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.69-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47850408678)

## 7 Aralık 2026 · Windows 0.2.68 önizlemesi

- **Üretim klasörünü başka bir diske taşı.** **Depolama → Klasörü taşı** ile yeni konumu seç. CueToCut projelerini, sıradaki işlerini ve klasördeki üretim araçlarını doğrulayarak taşır. Var olan video sürümleri Cloud’da aynı bağlantıdan açılır.
- **Kesintiden sonra kaldığın yerden devam et.** Doğrulanmış kopyanın son geçişi kesilirse iki disk bağlıyken CueToCut’u yeniden aç. Uygulama yeni kopyayı yeniden doğrular ve önceki dosyaları saklar.

Temiz kurulum, 0.2.67’den yükseltme, geri dönüş, kaldırma ve taşınabilir açılış sınandı. Kurulum dosyası imzasızdır. [Windows 0.2.68 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.68-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47843301263)

## 7 Aralık 2026 · Windows 0.2.67 önizlemesi

- **Birden fazla bilgisayar hazırsa işi otomatik dağıt.** CueToCut, aynı işe uygun ve sırayı kontrol eden bilgisayarlar arasında boş ekran kartı belleği daha fazla olanı tercih eder.
- **TikTok ve Instagram sonuçlarından yeni fikirler geliştir.** CueToCut, yeterli geçmiş ölçüm olduğunda yayın sonuçlarını platformlarına göre karşılaştırır ve bunları yeni konu, giriş veya anlatım önerilerinde kullanır.

Bu iki özellik yeni Cloud dağıtımıyla açılacak. Yayın verileri için ilgili platformun ölçüm izni gerekir. Temiz kurulum, 0.2.66’dan yükseltme, geri dönüş ve taşınabilir açılış sınandı. Yayımlanan EXE ve ZIP’in SHA-256 değerleri doğrulandı. Kurulum dosyası imzasızdır. [Windows 0.2.67 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.67-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47832535922)

## 7 Aralık 2026 · Windows 0.2.66 önizlemesi

- **Bir klibin Cloud’a neden ulaşmadığını gör.** **Yerel stüdyo** listesinde klibi seçtiğinde ona ait eşitleme açıklaması görünür. Başka bir iş eşitlense veya CueToCut’u yeniden açsan da açıklama korunur. Klip bilgisayarından izlenebilir. Cloud aynı kaydı kabul ettiğinde uyarı kalkar.
- **Yeniden bağlandığında önceki yerel sırana dön.** **Yeniden bağla** ile aynı hesabın yeni kodunu girdiğinde ve önceki eşleme kaydı bu bilgisayardaysa kliplerin ve yerel işlerin tekrar açılır. Bu akış cihaz yenilemeyi destekleyen Cloud sürümünü gerektirir. Canlı Cloud dağıtımı bekliyor.

Temiz kurulum, 0.2.65’ten yükseltme, geri dönüş ve taşınabilir açılış sınandı. Yayımlanan EXE ve ZIP’in SHA-256 değerleri doğrulandı. İndirilen taşınabilir paket ayrı bir çalışma klasöründe bağımsız açılış sınamasını geçti. Kurulum dosyası imzasızdır. [0.2.66 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.66-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47821530112)

## 7 Aralık 2026 · Windows 0.2.65 önizlemesi

- **Yeni üretim araçlarını seçtiğin diske kur.** **Üretim diski seç** ile bir disk belirlediğinde, **Üretim hazırlığı** sırasında CueToCut’ın kurduğu Python, video araçları ve üretim bileşenleri o diski kullanır. Çalışan araçlar yeniden kullanılır.
- **Bağlantısı kaldırılan bilgisayarı yeniden bağla.** Cloud bir bilgisayarın eski bağlantısını kapattığında Windows nedeni gösterir. **Yeniden bağla** ile yeni kodu gireceğin ekrana geçebilirsin. Geçici ağ kesintilerinde CueToCut bağlantıyı kendisi yeniden dener.

Temiz kurulum, 0.2.64’ten yükseltme, geri dönüş ve taşınabilir açılış sınandı. İndirilebilir EXE ve ZIP’in SHA-256 değerleri doğrulandı. Yayımlanan taşınabilir paket, kesinti sonrasında mevcut klibi Cloud’a eşitledi ve klip tarayıcıda açıldı. Kurulum dosyası imzasızdır. [0.2.65 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.65-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47804067480)

## Windows 0.2.64 önizlemesi

- **Arşiv onayı sırasında değişen dosyalar korunur.** **Arşivle ve yer aç**, silmeden önce yerel dosyaları doğrulanmış yedekle yeniden karşılaştırır. Değişen kopyayı aynı bilgisayarda saklar. Korunan kopyalara **Depolama → Proje arşivi → Yerel dosyaları aç** üzerinden ulaşabilirsin.
- **Windows yeniden açıldığında biten klibin üretim süresi korunur.** Klip hazır olduktan sonra CueToCut kapanırsa bağlantı döndüğünde mevcut sürüm, ölçülen üretim süresiyle Cloud’a eşitlenir.

Temiz kurulum, 0.2.63’ten yükseltme, geri dönüş ve taşınabilir açılış sınandı. İndirilebilir EXE ve ZIP’in SHA-256 değerleri doğrulandı. Yayımlanan taşınabilir paket, hazır klibi üretim süresiyle Cloud’a teslim etti ve yarım kalmış arşiv onayından sonra klibi açtı. Kurulum dosyası imzasızdır. [0.2.64 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.64-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47795447059)

## Windows 0.2.63 önizlemesi

- **Windows hazırlığında sıradaki adımı aç.** **Üretim hazırlığı** biten adımdan sonraki gereksinime geçer. Bir anlatım dili hazırsa diğer dil isteğe bağlı görünür. Bellek ve ekran kartı bilgileri **Bilgisayar bilgileri** düğmesinden açılır.
- **Bağlı sahneler güncel görüntüyle hazırlanır.** Revizyonda bir illüstrasyonun dayandığı kare değişirse bağlı illüstrasyon yeniden hazırlanır. Aynı görüntüyü kullanan sahneler korunur.

Temiz kurulum, 0.2.62’den yükseltme, önceki sürüme dönüş ve taşınabilir paketin açılışı sınandı. İki paketin yayımlanan SHA-256 değerleri doğrulandı. Kurulum dosyası imzasızdır. [0.2.63 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.63-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47789900546)

## 7 Aralık 2026 · Windows 0.2.62 önizlemesi

- **Windows paketini uygulama içinden indir ve doğrula.** **Sürüm ve güncelleme → İndir ve doğrula** ile paketi seçtiğin klasöre kaydet. CueToCut dosyayı yayımlanan paketle karşılaştırır. **Önceki sürümü bul** geri dönüş için uygun önizlemeyi gösterir.
- **Cloud geciktiğinde Windows daha hafif çalışır.** CueToCut, durum bildirimini aralıklı yeniden gönderirken normal hazırlık denetimi aralığını korur. Cloud bağlantısı geri geldiğinde veya **Yeniden denetle** seçildiğinde güncel durumu kontrol eder.

Temiz kurulum, 0.2.61’den yükseltme, önceki sürüme dönüş ve taşınabilir paketin açılışı Windows ortamında sınandı. İki paket de oturum açmadan indirildi ve SHA-256 değerleri doğrulandı. Kurulum dosyası imzasızdır. [0.2.62 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.62-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47781996358)

## 7 Aralık 2026 · Windows 0.2.61 önizlemesi

- **Sahneye uygun müzik anlatımın altına eklenir.** CueToCut sakin bir parça, merak uyandıran bir parça veya sessizlik seçer. Müzik sahneler arasında yumuşak geçer. **Yorumlar → Ses** ile ilgili sahnenin müziğini değiştirmesini veya kaldırmasını isteyebilirsin. Kullanılan parçanın lisansı ve kaynağı yayın paketine eklenir.
- **Sahnenin sonundaki uzun donma yakalanır.** Hareket beklenen bir sahne, son karesi uzun süre sabit kalırsa kalite kontrolünden geçmez. Sorunlu sahne ve zaman aralığı üretim durumunda görüntü bulgusu olarak görünür. CueToCut yeniden üretebildiği çekimi tekrar dener.

Temiz kurulum, 0.2.60’tan yükseltme, önceki sürüme dönüş ve 0.2.61’i yeniden kurma Windows ortamında sınandı. İki paket de oturum açmadan indirildi ve SHA-256 değerleri doğrulandı. Kurulum dosyası imzasızdır. [0.2.61 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.61-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47775580481)

## 7 Aralık 2026 · Windows 0.2.60 önizlemesi

- **Comfy Desktop farklı bir bağlantıyla açıldığında da bulunur.** **Üretim hazırlığı → Yeniden denetle**, çalışan tek Comfy Desktop kurulumu varsayılan adres dışında açılmışsa bağlantıyı tanır. Windows hazırlık denetimi ve üretim aynı bağlantıyı kullanır.
- **Görsel modellerin klasörü hazır gelir.** **Üretim hazırlığı → Görsel ve hareket → Görsel modellerini indir**, ComfyUI’nin kullandığı ortak model klasörü biliniyorsa pencereyi orada açar. Klasörü değiştirebilir, indirme miktarını ve boş disk alanını gördükten sonra onaylayabilirsin.
- **Yazım modeli indirmesini durdur ve yeniden başlat.** **Üretim hazırlığı → Konu ve senaryo**, indirme ilerlerken **İndirmeyi durdur** düğmesini gösterir. Hazır olduğunda aynı adımdan tekrar başlatabilirsin. Model, Ollama listesinde göründüğünde hazır olarak işaretlenir.

Temiz kurulum, 0.2.59’dan yükseltme, önceki sürüme dönüş ve 0.2.60’ı yeniden kurma Windows ortamında sınandı. İki paket de oturum açmadan indirildi ve SHA-256 değerleri doğrulandı. Ayrı bir Ollama ortamında küçük bir modelin indirilmesi, durdurulması ve yeniden denenmesi sınandı. Kurulum dosyası imzasızdır. [0.2.60 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.60-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47768175492)

## 7 Aralık 2026 · Windows 0.2.59 önizlemesi

- **Python’u Windows uygulamasından hazırla.** **Üretim hazırlığı → Python’u kur**, üretim ortamı için gereken Python’u indirip doğrular ve CueToCut’un kendi klasöründe hazırlar. Bilgisayarda uygun bir Python zaten varsa CueToCut onu kullanabilir.
- **Üretim bileşenleri kendi ortamında doğrulanır.** **Bileşenleri kur** işlemi, gerekli paketleri CueToCut’un ortamına kurar ve paketler birbiriyle uyumluysa tamamlanır.
- **ComfyUI açılınca hazırlığı güncelle.** **Üretim hazırlığı → Yeniden denetle**, açık ComfyUI ve ComfyUI Desktop uygulamalarının varsayılan yerel bağlantılarını tanır. Hazırlık denetimi ve üretim aynı bağlantıyı kullanır.

Temiz kurulum, 0.2.58’den yükseltme, önceki sürüme dönüş ve 0.2.59’u yeniden kurma GitHub’ın Windows ortamında sınandı. Yayımlanan EXE ve ZIP’in SHA-256 değerleri doğrulandı. Yayımlanan pakette Python ve üretim bileşenleri hazırlandı, cihazdan mevcut bir klip oynatıldı. Windows’ta gerçek ComfyUI 0.47.0 bağlantısı, işlemci modu uyarısı ve eksik model listesi doğrulandı. Kurulum dosyası imzasızdır. [0.2.59 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.59-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47762070682)

## 7 Aralık 2026 · Windows 0.2.58 önizlemesi

- **Video araçlarını Windows uygulamasından kur.** **Üretim hazırlığı → Video araçları → Video araçlarını kur**, FFmpeg ve FFprobe’u indirip doğrular. İlerlemeyi görebilir, indirmeyi durdurabilir veya kendi video araçlarının klasörünü seçebilirsin.
- **Yeni işleri bilgisayar boşta olduğunda başlat.** **Bu bilgisayar → Çalışma ayarları → Yalnızca bilgisayar boşta olduğunda** seçeneği, yeni fikir ve video işlerini klavye ve fare beş dakika kullanılmadığında başlatır. Başlamış işler tamamlanır. Önceki klipleri izlemeye devam edebilirsin.

Temiz kurulum, 0.2.57’den yükseltme, önceki sürüme dönüş ve 0.2.58’i yeniden kurma GitHub’ın Windows ortamında sınandı. Yayımlanan EXE ve ZIP’in SHA-256 değerleri doğrulandı. Taşınabilir pakette video araçları kurulumu ve mevcut klibin Cloud’dan oynatılması sınandı. Kurulum dosyası imzasızdır. [0.2.58 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.58-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47758178656)

## 7 Aralık 2026 · Windows 0.2.57 önizlemesi

- **Depolamadan doğru projeyi arşive aç.** **Depolama** ekranı, saklanan eski yerel kopyaların alanını **Korunan** sütununda gösterir. Projeyi seçip **Proje arşivi** ile doğrudan ilgili kaydı aç. **Arşivle ve yer aç** ekranında yedek doğrulandığında yaklaşık ne kadar alan açılacağını gör.
- **Kanal sınırları teslimden önce denetlenir.** Windows, kayıtlı hedef kitleyi ve **Yayın sınırı** olarak işaretlenen tercihleri senaryoda ve bitmiş sahnelerde kontrol eder. Bir sınırın aşıldığı sahne gerekçesiyle birlikte gösterilir. Sınır doğrulanamazsa video hazır sayılmaz. Sonucu **Ayrıntılar → Kalite raporu** içinde okumak için Cloud güncellemesi gerekir.

Temiz kurulum, 0.2.56’dan yükseltme, önceki sürüme dönüş ve 0.2.57’yi yeniden kurma GitHub’ın Windows ortamında sınandı. Kurulum ve taşınabilir paketlerin SHA-256 değerleri doğrulandı. Kurulum dosyası imzasızdır. [0.2.57 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.57-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47755060979)

## 7 Aralık 2026 · Windows 0.2.56 önizlemesi

- **Altyazı kontrastı video üzerinde ölçülür.** CueToCut, yeni videolarda altyazının harf ve zemin renklerini seçili karelerden kontrol eder. Ana video denetimden geçmezse düşük kontrastın görüldüğü zaman üretim kaydına girer. Sorun TikTok çıktısındaysa ana video korunur ve TikTok dosyası yayın paketine alınmaz. Ölçümü destekleyen Cloud panelinde **Ayrıntılar → Kalite raporu** bölümünden okuyabilirsin.
- **Cloud’a eşitlenen video kalite kaydıyla karşılaştırılır.** Ana video, kalite kontrolünden hemen sonra oluşturulan kayıtla karşılaştırılır. Dosya değişmişse veya artık okunamıyorsa proje **Video doğrulanamadı** durumunu gösterir. Üretim dosyaları bilgisayarda saklanır.

Kurulum, bağımsız açılış ve kaldırma Windows sınamasından geçti. Kurulum EXE’si ve taşınabilir ZIP oturum açmadan indirilip SHA-256 değerleri doğrulandı. Kurulum dosyası imzasızdır. [0.2.56 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.56-preview) · [Paket sınaması](https://github.com/BaydoganMirac/cuetocut/actions/runs/47749301002)

## 7 Aralık 2026 · Windows 0.2.55 önizlemesi

- **Drive’dan geri yüklerken önceki yerel dosyalar korunur.** Yarım kalan bir yer açma işleminden dosya kalmışsa Windows doğrulanmış yedeği projeye geri yükler ve önceki dosyaları ayrı tutar. **Proje arşivi → Yerel dosyaları aç** ile bu dosyalara ulaş.
- **Üretim dosyalarının konumunu ilk kurulumda seç.** **Bilgisayarını bağla → Üretim diski seç** ile projelerin ve üretim kuyruğun için bir klasör seç. Eşlemeden sonra **Depolama**, bu klasörün yolunu ve diskin boş alanını gösterir. Disk çıkarılırsa üretim bekler ve disk geri geldiğinde sıra yeniden kontrol edilir. Başka bir diskteki hazır klipler oynatılmaya devam eder. Mevcut üretim klasörleri bulundukları yerde kalır.

Kurulum EXE’si ve taşınabilir ZIP yayımlandı. İki paketin SHA-256 değerleri oturum açmadan doğrulandı. Kurulum dosyası imzasızdır. [0.2.55 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.55-preview)

## 7 Aralık 2026 · Windows 0.2.54 önizlemesi

- **İndirdiğin Windows paketini doğrula.** **Sürüm ve güncelleme → Güncellemeyi denetle → Paketi indir**, kurulum veya taşınabilir sürümüne uygun dosyayı açar. İndirme bitince **İndirilen dosyayı doğrula** ile dosyanın yayımlanan paketle aynı olduğunu gör. Eksik veya değişmiş dosyayı yeniden indirebilirsin.

Kurulum dosyası ve taşınabilir paket oturum açmadan indirilebilir. Kurulum dosyası imzasızdır. [0.2.54 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.54-preview)

## 7 Aralık 2026 · Windows 0.2.53 önizlemesi

- **Kanalın seçtiği okunuşu yerel anlatımda kullan.** Cloud’daki okunuşlar, işin diline göre Türkçe veya İngilizce anlatıma uygulanır. Windows, daha önce eşitlediği kanal ayarını çevrimdışıyken de kullanabilir. Senaryo, altyazı ve kullanıcı ses kaydı korunur. Kanal ayarının açılması için Cloud dağıtımı gerekir.
- **Windows sürüm notlarını uygulamada oku.** **Sürüm ve güncelleme → Güncellemeyi denetle**, bilgisayarına uygun önizlemede nelerin değiştiğini gösterir. **Tüm yenilikleri gör** bağlantısı ayrıntılı günlüğü açar.
- **Teknik birimleri anlatımda açık oku.** Türkçe ve İngilizce seslendirme, sayıya bağlı `N·m`, `rpm`, `hp`, `kW`, `kWh`, `km/h`, `°C` ve `°F` birimlerini diline uygun biçimde okur. Altyazı özgün gösterimi kullanır ve sayıyı birimiyle aynı kartta tutar.

Taşınabilir paket geçici PostgreSQL’e bağlandı ve mevcut klibi oynattı. Türkçe EMA Lightning ve İngilizce Windows sesinde okunuşlar sınandı. Kurulum dosyası imzasızdır. [0.2.53 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.53-preview)

## 7 Aralık 2026 · Windows 0.2.52 önizlemesi

- **Arşiv onayı kesilirse yerel kopyayı koru.** **Arşivle ve yer aç** sırasında Cloud onayı gelmezse CueToCut doğrulanmış yerel kopyayı korur. Uygulamayı yeniden açtığında ve bağlantı kurulduğunda Cloud’daki proje durumu eşitlenir. Mevcut klibi bilgisayarından izlemeye devam edebilirsin.

Taşınabilir paket, arşiv onayı sırasında kapanma ve Drive hedefi erişilemezken mevcut klibi yeniden açma sınamasından geçti. Kurulum dosyası imzasızdır. [0.2.52 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.52-preview)

## 7 Aralık 2026 · Windows 0.2.51 önizlemesi

- **Hazır klibi çevrimdışıyken sıraya al.** Eşlenmiş Windows bilgisayarında **Klip ekle** ile MP4’ü seç. CueToCut uygulamayı yeniden açtığında klibi hatırlar ve bağlantı gelince Cloud’daki **Projeler** listesine ekler. Bekleyen klipleri Windows ekranında görebilirsin. Video bilgisayarında kalır ve izlerken aktarılır.

Taşınabilir paket, kesintiden sonra tek proje kaydı ve mevcut klibin oynatılmasıyla sınandı. Bu önizlemenin kurulum dosyası imzasızdır. [0.2.51 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.51-preview)

## 7 Aralık 2026 · Windows 0.2.50 önizlemesi

Kurulum dosyası, taşınabilir ZIP ve sağlama dosyaları GitHub’dan oturumsuz indirilip doğrulandı. Taşınabilir paket geçici PostgreSQL Cloud’a bağlandı ve mevcut bir klibi aktardı. Kurulum dosyası imzasız. Temiz Windows hesabında kurulum sınaması ve canlı Cloud dağıtımı bekliyor. [0.2.50 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.50-preview)

- **TikTok videosu ve kapakları teslimden önce doğrulanır.** CueToCut, videoyu görüntü ve sesle baştan sona okumayı dener. Reels ve TikTok kapaklarının boyutlarını kontrol eder. Sorunlu TikTok dosyaları pakete girmez.

## 7 Aralık 2026 · Windows 0.2.49 önizlemesi

Düşük disk alanı, yarıda kesilen indirme ve iki Windows cihazı arasında geri yükleme sınandı. GitHub’daki kurulum dosyası ve taşınabilir ZIP’in SHA-256 özetleri doğrulandı. Kurulum dosyası imzasız. Temiz Windows hesabında kurulum ve kişisel Google Drive hesabıyla geri yükleme sınaması bekliyor. [0.2.49 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.49-preview)

- **Arşivden geri yüklerken daha az disk alanı kullan.** **Depolama → Proje arşivi → Geri yükle**, dosyaları doğrulayarak bilgisayarına açar. Ayrı bir geçici ZIP kopyası için alan gerekmez. Eksik, değişmiş veya bozuk arşivler projeye eklenmez.

## 6 Aralık 2026 · Windows 0.2.48 önizlemesi

Taşınabilir paket ile mevcut klipten kapak alma, 0.2.47’ye dönüp yeniden 0.2.48’i açma ve kayıtlı kapağı geri getirme sınandı. Canlı panelle eşleşen Cloud kaynağında klip izleme, yorum ve revizyon sırası doğrulandı. EXE ve ZIP’in SHA-256 özetleri doğrulandı. Kurulum dosyası imzasız. Kapak seçiminin panelde açılması için Cloud dağıtımı bekliyor. [0.2.48 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.48-preview)

- **Kapak karesini bilgisayarındaki videodan al.** Windows, Cloud’da seçtiğin saniyeyi Reels için 3:4, TikTok için 9:16 kapak olarak hazırlar. Kapak seçmek için videoyu cihazdan açabilmen ve video araçlarının hazır olması gerekir.

## 6 Aralık 2026 · Windows 0.2.47 önizlemesi

Model kurulumunda durdurma, uygulamayı yeniden açma ve kaldığı bayttan devam küçük yerel dosyalarla sınandı. Taşınabilir 0.2.46’ya dönülüp 0.2.47 yeniden açıldığında model klasörü ve yerel kuyruk korundu. GitHub’daki dosyaların SHA-256 özetleri doğrulandı. Kurulum dosyası imzasız. Temiz Windows hesabında kurulum ve gerçek modellerle indirme sınaması bekliyor. [0.2.47 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.47-preview)

- **Model klasörün sonraki açılışta hatırlanır.** **Üretim hazırlığı → Görsel ve hareket** bölümünde indirmeyi yeniden açtığında klasör seçici son onayladığın konumdan başlar. İstersen başka klasör seçebilirsin.
- **Model indirmesine aynı klasörden devam et.** **Üretim hazırlığı → Görsel ve hareket** bölümünde yeniden denediğinde CueToCut tamamlanmış dosyaları doğrulayıp kullanır. İndirme sunucusu desteklediğinde yarım dosya kaydedilen yerden devam eder. Doğrulama sırasında da **İndirmeyi durdur** çalışır.

## 6 Aralık 2026 · Windows 0.2.46 önizlemesi

Taşınabilir 0.2.46’da öne alınan işin önce çalışması, bekletilen işin 0.2.45’e dönüşte de beklemesi ve iptal edilen işin Cloud’a gitmemesi sınandı. 0.2.46’ya dönüldüğünde devam ettirilen iş tamamlandı ve aynı bilgisayardaki mevcut klip tarayıcıdan oynatıldı. GitHub’daki kurulum dosyası ve taşınabilir ZIP’in SHA-256 özeti doğrulandı. Kurulum dosyası imzasız. Temiz Windows hesabında kurulum sınaması bekliyor. [0.2.46 önizlemesi](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.46-preview)

- **Bir işi beklet, diğerleri ilerlesin.** **Yerel stüdyo** ekranında başlamamış bir işi seçip **Beklet** düğmesine bas. Windows yeniden açılsa da iş beklemede kalır. **Devam et** ile önceki sırasına döner.
- **Bekleyen yerel işi öne al.** **Yerel stüdyo** ekranında işi seçip **Öne al** düğmesine bas. İş diğer bekleyenlerin önüne geçer. Öncelik çevrimdışıyken kaydedilir ve Windows yeniden açıldığında korunur.
- **Bekleyen yerel işi sıradan çıkar.** **Yerel stüdyo** ekranında başlamamış bir işi seç ve **Sıradan çıkar** düğmesine bas. Bu seçenek çevrimdışıyken de çalışır. Eklediğin kaynak dosyalar bilgisayarında kalır.

- **Hazır senaryonu çevrimdışıyken kullan.** **Yerel stüdyo → Hazır senaryom var** ile metni yapıştır ve süresini seç. Metin hedef süreye sığmazsa Windows gereken en kısa altyazı süresini gösterir. Bağlantı döndüğünde senaryoyu Cloud’daki projede de okuyabilirsin.
- **Yerel stüdyoya birden fazla dosya ekle.** Farklı klasörlerden toplam altı dosyaya kadar görsel, video ve bir anlatım kaydı seç. Dosyalar bu bilgisayarda kalır ve aynı projenin revizyonunda yeniden kullanılabilir.
- **Çevrimdışıyken tamamladığın klipleri tekrar aç.** Yerel stüdyoda ürettiğin klipler Cloud’a eşitlendikten sonra da listede kalır. Klibi seçip **Klibi bu bilgisayarda izle** ile açabilirsin. Sıradaki işlerin ve eşitleme bekleyen kliplerin durumunu aynı ekranda görürsün.

- **ComfyUI’nin video için hangi ekran kartını kullandığını gör.** **Üretim hazırlığı → Görsel ve hareket** bölümünde etkin ekran kartı ve varsa boş ekran kartı belleği görünür. ComfyUI işlemci modunda çalışıyorsa video işi bekler ve hazırlık ekranı düzeltme adımını gösterir. Fikir modeli hazırsa fikir işleri devam eder.
- **Kanal tercihlerini biten videoyla karşılaştır.** İnceleme, tercih için gözlemlediği sahneyi ve farkı kaydeder. Elindeki kareler ve anlatım yeterli olmadığında sonucu **Doğrulanamadı** olarak gösterir. Kayıt, sürümün taşınabilir proje çıktısına da eklenir.
- **Görsel kaynaklarını Windows’tan bağla.** **Üretim hazırlığı → Görsel kaynakları** bölümünde Google Görseller veya YouTube erişimini doğrula ve yönet. Anahtarlar şifreli olarak bu bilgisayarda saklanır. Açık arşivler bağlantı kurmadan da çalışır.
- **YouTube’da otomatik aday araması.** YouTube bağlantısı açıksa CueToCut aranan konu için Creative Commons olarak işaretlenmiş video adaylarını ve güncel lisans etiketlerini sorgular. Projede kullanılacak görüntünün izinli dosya kaynağı ayrıca doğrulanır.
- **Görüntü araması sonucunu Cloud’a gönder.** Gerekli gerçek görüntü doğrulanamadığında Windows, ilgili sahneyi ve kaynakların durumunu kaydeder. Sonraki Cloud güncellemesi bu raporu proje ekranında gösterir.
- **Gerçek görüntü aramasında yeni açık arşiv bağlantısı.** İstemci doğrudan aramada uygun görüntü bulamazsa Wikidata’daki konu kaydından Wikimedia Commons dosyalarına geçer. Dosyayı kullanmadan önce lisans ve atıf bilgisini arşivden doğrular.

- **Cloud sürüm uyumunu gör.** Windows uygulaması bağlanacağı Cloud sürümünü denetler. Güncelleme gerektiğinde hangi tarafı güncelleyeceğini gösterir. Uyumlu Cloud geri geldiğinde kayıtlı cihaz bağlantısıyla devam eder ve yerel klipleri tekrar izleyebilirsin.
- **Geri yükleme sonucunu bağlantı döndüğünde eşitle.** Dosyalar doğrulanıp bilgisayara geri geldiğinde CueToCut yerel kaydı kullanarak Cloud’a sonucu bildirir. Yedeği yeniden indirmesi gerekmez. Yedek doğrulanamadığında veya yerel dosyalar eksik olduğunda Cloud ilgili nedeni gösterir.

- **Video araçlarının klasörünü seç.** **Üretim hazırlığı → Video araçları** bölümünde açtığın FFmpeg paketinin klasörünü seç. CueToCut FFmpeg ve FFprobe’u denetler ve seçimini sonraki açılışlar için saklar.
- **Kurulu Python’u bul.** **Üretim hazırlığı → Yeniden denetle** Windows’a kayıtlı uygun Python’u bulur. Python’u kurduktan sonra CueToCut’u açık tutup üretim bileşenleri adımına geçebilirsin.
- **Türkçe ve İngilizce anlatımı ayrı hazırla.** **Üretim hazırlığı** iki dilin durumunu ayrı gösterir. Türkçe için EMA Lightning, İngilizce için Windows’ta kurulu İngilizce ses kullanılır. İngilizce ses eksikse ilgili ayarı bu ekrandan açabilirsin.
- **Duraklatınca kalan süre korunur.** Windows’ta duraklattığın iş, devam ettiğinde kalan süresini korur. Bağlantı geri geldiğinde tamamlanan işin süre ölçümü projeye aktarılır.
- **Duraklatılan işi daha güvenli sürdür.** CueToCut, önceki görsel işlem durana kadar yeni bir deneme başlatmaz. Bekleme nedenini üretim durumunda gösterir ve geçici dosyaları işi durduktan sonra temizler. ComfyUI boşsa model belleğini serbest bırakmasını ister.
- **Altyazı öncesi hareket denetimi.** Hareket beklenen çekimler altyazı ve geçiş eklenmeden incelenir. Yeni üretilen bir çekim sabit kaldığında CueToCut önce o sahnenin hareketini yeniden dener. En uzun sabit aralıkları **Kalite raporu** bölümünde görebilirsin.
- **Uygulama içinden sürüm denetimi.** **Sürüm ve güncelleme** ekranında kullandığın sürümü gör. Yeni önizleme bulunduğunda GitHub’daki sürüm sayfasını açıp kurulum paketini veya taşınabilir ZIP’i seç.
- **Açık uygulamada kurulum koruması.** CueToCut kullanımdayken kurulum sihirbazı mevcut uygulama dosyalarına dokunmadan durur. Çalışan iş bittiğinde uygulamayı kapatıp kurulumu yeniden başlatabilirsin.

## 6 Aralık 2026 · Windows 0.2.38 önizlemesi

- **Model indirmeden önce ComfyUI kontrolü.** Üretim hazırlığı, ComfyUI sürümünün görsel ve hareket iş akışlarını destekleyip desteklemediğini gösterir. Bir güncelleme gerekiyorsa kurulum kılavuzuna doğrudan gidebilirsin. Yazım modeli hazırsa fikir işleri devam edebilir.

[Windows 0.2.38 önizlemesini indir](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.38-preview)

## 6 Aralık 2026 · Windows 0.2.37 önizlemesi

- **Teknik kalite ölçümleri.** Windows ses düzeyini, altyazı zamanlamasını ve diğer teknik denetim sonuçlarını her sürümle kaydeder. Eksik ses veya okunamayan medya, durma gerekçesiyle görünür.
- **Altyazı revizyonları.** Altyazının metni veya zamanlaması değiştiğinde Windows bunu sahne farkı olarak kaydeder.

Ölçümlü rapor ve yorum bazında revizyon ekranı ilgili Cloud güncellemesi dağıtıldığında açılır. [Windows 0.2.37 önizlemesini indir](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.37-preview)

## 6 Aralık 2026 · Windows 0.2.36 önizlemesi

- **Oturum açınca başlat.** Kurulu uygulama, bu seçeneği açtığında Windows oturumu ile simge durumunda başlar.
- **Yalnızca izleme.** Hazır kliplere tarayıcıdan erişirken yeni fikir ve video işlerini sırada beklet.
- **Üretim için kaynak kontrolü.** CueToCut yeni işi başlatmadan önce kullanılabilir bellek ve boş disk alanını denetler. Bilgisayar hazır olduğunda sıra devam eder.

[Windows 0.2.36 önizlemesini indir](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.36-preview)

## 6 Aralık 2026 · Windows 0.2.35 önizlemesi

- Reels videoları Instagram’a uygun video ayarlarıyla kodlanıyor.
- Uyumlu Cloud güncellemesiyle kanalın Instagram sonuçları yeni video fikirlerine yön verebilir.

[Windows 0.2.35 önizlemesini indir](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.35-preview)

## 5 Aralık 2026 · Cloud ve Windows 0.2.34 önizlemesi

- **Fikir bul ve fikir panosu.** Yakın tarihli projeler ve kaydedilmiş konular fikir ararken kullanılabilir. Mevcut bir projeye benzeyen fikirde ilgili projeyi görebilirsin. Beğendiğin fikirleri panoya alıp daha sonra projeye dönüştürebilirsin.
- **Kaynaklar.** İnceleme ekranı sahneye ait kayıtlı kaynak, lisans ve atıfları gösterir.
- **Kanal bazında üretim.** Uygun bilgisayarı, çalışma saatlerini ve günlük üretim sınırını seçebilirsin.
- **Reels ve TikTok paketleri.** Video, kapak, altyazı ve gönderi metnini seçtiğin platform için alabilirsin.
- **Yayın görünümü.** Reels ve TikTok’ta altyazının hangi alanda görüneceğini ve kapağın nasıl kırpılacağını önizle. Hızlı akan altyazıdan ilgili saniyeye git.

[Windows 0.2.34 sürüm notları](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.34-preview)

## Önceki önizlemeler

- **0.2.33.** Yeni videolarda altyazı okunabilirlik kontrolü, daha güvenli metin yerleşimi ve hazır senaryoyu düzenleyerek yeniden deneme. [Sürüm notları](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.33-preview)
- **0.2.32.** Arşiv ayarları açılmış çalışma alanlarında Windows üzerinden Google Drive’a bağlanma. [Sürüm notları](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.32-preview)
- **0.2.31.** Doğrulanmış proje arşivini hesabına bağlı başka bir Windows bilgisayarında açma. [Sürüm notları](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.31-preview)
- **0.2.30.** Proje dosyalarını doğrulanmış arşive alarak bilgisayarda yer açma. [Sürüm notları](https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.30-preview)

[Tüm Windows önizlemeleri ve sürüm notları](https://github.com/BaydoganMirac/cuetocut/releases)
