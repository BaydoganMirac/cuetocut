# CueToCut kısa video yönetimi

Bir videoyu iki kez izleyerek değerlendirebiliriz. İlkinde sesi kapatıp neyin değiştiğini tarif ederiz. İkincisinde ekrana bakmadan hikâyeyi dinleriz. Her iki anlatım da aynı sonuca götürmeli. CueToCut bu iki değerlendirmeyi ayrı adımlarda yapar.

## Konudan yayına

[Reels kancası ve dil seçenekleri](reels-hooks.md) ilk görüntünün, ilk cümlenin ve sonucun birlikte nasıl denetlendiğini açıklar.

Yeni Hybrid veya Cloud AI bilgilendirici işlerinde **Stüdyo seçsin** sahneleri eldeki kaynaklara ve cihazda doğrulanmış araçlara göre planlar. Birbirini izleyen sahneler renkleri, öznenin kimliğini ve önceki çekimin son durumunu paylaşır. Kamera, derinlik, malzeme ve zaman gösterimi farklı teknikler gerektirebilir. Planlayıcı uygun gördüğünde aynı yöntemi birden çok çekimde kullanır.

1. **Kaynaklar** için uzun yayınların ilgili bölümleri taranır. Sürüş konularında [New York DMV motosiklet rehberi](https://dmv.ny.gov/book/export/html/14381) ve [Highway Code](https://www.gov.uk/guidance/the-highway-code/general-rules-techniques-and-advice-for-all-drivers-and-riders-103-to-158) de seçilebilir. Model yalnızca kayıtlı rehberi ve arama ifadelerini seçer. Motor gerçek sayfa metninden alıntı çıkarır, adresi ve içeriğin özet değerini saklar. Birim ve bağlam denetimi sürer. Konu için kanıt bulunamazsa üretim durabilir.
2. **Anlatım** önce kaynaklarla karşılaştırılır. Kaynak taramasından önceki otomatik taslak, düzeltilmiş cümlelerin üzerine yazılmaz. Sentezlenen sesin süresi hareketin kare sayısını belirler. Takvim yıllarını karşılaştıran bir grafik ile iki olay arasındaki süre ayrı işlenir. Grafikler açıksa canlı sayaç gerektiren basit çizimler için web animasyonu kullanılabilir.
3. **Görüntü** kontrolünde dokuz örnek kare üzerinden hareket, kenarlarda açılan boşluklar ve katman sorunları incelenir. HTML sahnesinde belirgin bir çizim kusuru görülürse motor önce JavaScript'i ve kare sayısını koruyan dar kapsamlı bir HTML/CSS düzeltmesi ister. Kod yeniden doğrulanır ve çekim tekrar incelenir. Başarısızsa standart yeniden çekim kuralları uygulanır. Görüntü incelemesi örneklemeye dayanır.
4. **Altyazı** için beş yazısız karede yüz, hareketli özne, göstergeler ve grubun ön ve arka üyeleri aranır. Motor iki platformun ortak güvenli alanında sahne boyunca sabit bir yer seçer. Kontrast ve zamanlama çıktı üzerinden denetlenir. Açık yerleşim istekleri önceliklidir.
5. **Yerel inceleme** için desteklenen programlı çekimlerin bulunduğu sürümün video dosyasının yanında `sahneler.html` açılabilir. Video ve altyazıyı aynı dizinde tut. Zaman çizelgesinden bir çekime geçince o çekimin kaynak kodu metin olarak görüntülenir. İnceleme sayfası yayın ZIP'ine girmez.

Gerçek kabul testi için üretim ortamında `python -B tests/film_pilot.py C:\CueToCutPilot "Motosikletle grup sürüşünde dikkat edilmesi gereken 5 şey" --seconds 30 --style auto` çalıştırılabilir. Bu işlem yapılandırılmış Codex hesabını, kaynak erişimini, yerel EMA sesini ve hazır grafik araçlarını kullanır. Model çağrıları kotaya tabidir. Çevrimdışı regresyon testleri `python -B -m unittest tests.test_unattended` ile çalışır.

## Üretim araçlarından aldığımız dersler

| Kaynak | Gözlem | CueToCut’ta karşılığı |
| --- | --- | --- |
| [Video Director](https://github.com/SallyRS/video-director) | Görsel yönü birkaç kareyle belirleyip hareketi tam çıktıdan önce sınar. | Sanat yönetimi iki açılış fikrini karşılaştırır. Özgün 3B animasyonda her çekim, kısa yön değişikliklerini de kapsayan dokuz anda görüntülenir. |
| [Motion Explainer](https://github.com/Marwanenoudouar10/motion-explainer) ve [Vox Explainer](https://github.com/per-simmons/vox-explainer-skill) | Sesin süresi, görüntü vurguları ve çekimler arasındaki bağlantı birlikte planlanır. | Anlatım tek parça dinlenir. Her cümleye görsel bir karşılık verilir. Desteklenen yerel işlerde ses ve altyazı süresi çizim öncesinde kontrol edilir. |
| [Blender eğitim videosu becerisi](https://github.com/sunxiayi/make-blender-education-video-skill) | Kaynak kontrolü ve temsilî kare incelemesi maliyetli işlemlerden önce gelir. | Bilgi videolarında her çekim bir kaynağa bağlıdır. Denetçi kareleri, söylenenleri ve kaynakları birlikte görür. |
| [Blender Procedural Animation](https://github.com/remi-kailli/blender-procedural-animation-skill) | Malzeme, eklem, poz ve hareketin ağırlığı ayrı tasarım kararlarıdır. | Ortak model bir kez kurulur. Kamera, hareket ve ortak parça düzeltmeleri farklı kapsamda uygulanır. |
| [Remotion Skills](https://github.com/remotion-dev/skills) ve [kareler arası değer hesabı](https://www.remotion.dev/docs/interpolate) | Hareket belirli bir karede yeniden hesaplanabilir. | Blender aynı zaman değerini hem önizlemede hem son çekimde kullanır. Önceki konumlar dünya koordinatlarında örneklenir. |
| [HyperFrames](https://github.com/heygen-com/hyperframes) | Zaman çizelgesi, doğrulama ve işleme ayrı adımlar olarak sınanabilir. | Modelin çıktısı sınırlı sahne verisi olarak kontrol edilir. Özel web çekimlerinde izinli JavaScript ayrıca denetlenir. |

Bu projeler yöntemleri karşılaştırmak için incelendi. Kullanıcıdan bu depoları kurması veya farklı bir sağlayıcıya geçmesi beklenmez. Örnek videolar farklı bütçeler, hazır varlıklar ve insan düzenlemeleri içerebilir. Aynı koşullarda ölçülmüş bir model sıralaması yok.

## Karma çekimler ve web animasyonu

### Otomatik yönetmen

Yeni, kaynaklı ve hareketli bilgi videolarında **Stüdyo seçsin** veya **Teknik şema** ile konu yazmak yeterlidir. Yönetmen her sahnede hangi iddianın nasıl gösterileceğini seçer. Aynı yöntem gerekiyorsa arka arkaya kullanabilir. Aşağıdaki seçimler örnektir.

| Sahnenin amacı | Uygun yöntem |
| --- | --- |
| Belirli bir kişi, ürün veya gerçek olayı göstermek | Doğrulanmış arşiv görüntüsü |
| Sayı ve ölçekleri karşılaştırmak | Ölçülü çizim |
| Bir işleyişi etiket ve oklarla açıklamak | HTML, CSS, SVG ve sınırlı JavaScript |
| Konum, derinlik veya parçaların ilişkisini göstermek | Basit Three.js sahnesi veya özgün Three.js kodu |
| Işığın yayılmasını, akışı veya yüzeydeki değişimi göstermek | WebGL 2 için özgün GLSL kodu |
| Ayrıntılı bir mekanizmayı hareket ettirmek | Uygun hazır mekanizma veya Codex ile özel Blender modeli |

[Çekim planı](../cuetocut/engine/film_look.py) her çekim için seçim gerekçesini, bitiş durumunu, önceki durumu ve sonraki açılışı saklar. Filmin ortak renkleri, ana nesnesi ve hareket yönü tüm çekimlere taşınır. Teknik çizim ve Three.js aynı renk tablosunu kullanır. HTML tasarımında arka plan ve vurgu kodları kontrol edilir. Uygun geçişlerde önceki üretimin sonuna yakın bir kare de sağlayıcıya iletilir. Gerçek görüntülerin doğal renkleri korunur. Son kurgu denetimi, açıklanamayan konum değişikliklerini ve kimlik uyuşmazlıklarını inceler.

**Konuya özel kod** · [Yönetmen](../cuetocut/engine/editorial.py) her çekimin hareketine ve cihazın özelliklerine göre yöntem seçer. [Sahne yazarı](../cuetocut/engine/code_scene.py) doğrulanmış alıntıları, sahne hedefini, renkleri ve seslendirme süresini alır. WebGL için piksel rengini hesaplayan bir GLSL işlevi yazar. Three.js için nesneleri, malzemeleri, kamerayı ve hareketi oluşturan JavaScript yazar. Örneğin bir kanadın kesitini noktalardan kurup dönen bir göbeğe bağlayabilir. Aynı yöntemle kesintisiz süren çekimler tek programı paylaşır. Programın zamanı toplam kare sayısına, tek çekimin zamanı kendi süresine göre ilerler.

**Çalışma sınırları** · [Grafik oynatıcı](../cuetocut/engine/assets/hyperframes/program.js) üretilen JavaScript’in sözdizimi ağacını izinli işlemlerle yorumlar. En fazla 450 nesne, 180 geometri, 180 malzeme ve 300.000 üçgen kullanılır. GLSL tarafında döngü sınırları sabittir. Dosya, dış model, doku, ağ ve tarayıcı nesnelerine erişim yoktur. Kaynak kodu çalışma klasöründe çekimin yanındaki JSON dosyasında kalır. Sahne kaydı program türünü ve JSON dosyasının SHA-256 özetini içerir.

[Basit Three.js çizimi](../cuetocut/engine/assets/hyperframes/stage.js) en fazla 36 hazır geometrik parçayı birleştirir. Grafik desteği üretim öncesinde sınanır. WebGL 2 çalışıyor ve Three.js kurulu değilse yönetmen yine özel GLSL yazabilir.

### Teknik seçimini belirtmek

Yönetmen web tasarımında `ease` ve `mix` ile hareketi zamanlar. `camera` ile ayrıntıya yaklaşabilir, `shade` ve `glow` ile hacim ve ışık verebilir. Devam çekiminde önceki HTML, CSS ve hareket kodu varsa son kareyle birlikte tasarım referansı olarak kullanılır. Yeni kod aynı izin listesiyle doğrulanır.

Yeni projelerde teknikleri yönetmenin seçmesi için yalnızca konuyu yaz. Özellikle bir yöntem istiyorsan konuya `WebGL` veya `Three.js kodu` ekleyebilirsin. Eski projelerde kayıtlı [Ay tutulması çekimleri](../cuetocut/engine/planetarium.py) açılabilir. Yeni planlarda konuya göre hazır tutulma çekimi seçilmez.

Yeni otomatik kurguda EMA kelime verisi ve okuma süresi uygunsa altyazı kartları kısa öbeklere ayrılır. Ölçü ve telaffuz grupları korunur. Yönetmen film boyunca `drift` müziği seçerse [stereo eşlik](../cuetocut/engine/sound.py) akorları gerçek kesmelere göre değiştirir. Son H.264 dosyasındaki görüntü zamanları ve çözülen AAC sesi her sahnede temiz anlatımla karşılaştırılır. Eşleşme bulunamazsa veya fark bir kareyi aşarsa video teslim edilmez.

[Üretim hazırlığı → Grafikler](../DEVELOPMENT.md#yerel-üretim) açıkken Codex, Claude veya Gemini ile hazırlanan yeni kaynaklı bilgi videolarında yönetmen, çizim ve arşiv çekimleri arasına özel bir web animasyonu ekleyebilir. Codex ile karma 3B istendiğinde en az bir 3B ve bir başka görüntü yöntemi doğrulanır. Basit mekanizma kütüphanesi uygunsa oradaki çekim seçilebilir. Birden fazla özgün 3B çekim varsa ortak modelin numaraları ile filmdeki sahne numaraları ayrı tutulur. Ara grafik boyunca modelin son pozu korunur.

- **Süre ve çözünürlük** — Her çekimin konumu ve seslendirmeden ölçülen kare sayısı `direction.json` dosyasına kaydedilir. Tarayıcı 720 × 1280 tasarım alanını 1,5 piksel oranıyla çizer. Yeni otomatik filmlerde web veya Three.js varsa kurgu 1080 × 1920 ve 24 kare/sn olur. Diğer çekimler bu alana sığdırılır. Tek web çekimi 2–240 kare olabilir. Süre bilgisi yoksa 96 kare kullanılır.
- **Tasarım.** [Web çekimi](../cuetocut/engine/web_scene.py) izinli HTML ve SVG öğeleri, statik CSS ve kareye göre hareket hesaplayan JavaScript üretir. `style`, `attr` ve `text` çağrıları sahnedeki öğelere uygulanır. Matematik, koşul ve sabit sınırlı döngüler desteklenir. Her kare temiz başlangıç durumundan hesaplanır. Harici kütüphane, dosya, ağ isteği, zamanlayıcı ve genel DOM erişimi desteklenmez.
- **İşleme.** Standart teknik çizimler mevcut HyperFrames şablonunu kullanır. Özel animasyonlarda [çekim programı](../cuetocut/engine/assets/hyperframes/scene.mjs) aynı paketteki Acorn ve Puppeteer ile çalışır. Acorn izin verilen ifadeleri denetler. Model kodu yalnız geçici tarayıcı profilindeki ayrı, çevrimdışı ve kısıtlı çerçevede çalışır. FFmpeg kareleri birleştirir. Bu yol yeni bir Node paketi veya üretken model kurmaz.
- **Denetim** — Önce başlangıç, orta ve son kare denenir. Ardından tüm kareler çizilir. Hatalı kare, öğe ve komut bilgisi aynı sağlayıcıya düzeltme için gider. Doğrulanmış bir SVG varsa son denemede sayısal hareket aralıklarıyla onarılabilir. Özel çekim başarısız olursa önce sadece bu çekim tekrarlanır. Gerekirse normal plan düzeltme sınırları uygulanır. Kare sayısı, boyut, hareket ve içerik kontrolleri korunur.
- **Kapsam.** Farklı yöntemler ardışık çekimlerde birleşir. Aynı karede 3B nesne üzerine otomatik takipli web katmanı, dışarıdan 3B model indirme ve sınırsız kullanıcı kodu çalıştırma bu sürümün kapsamı dışındadır.

## Kurulumla gelen beceriler

1. [Çekim planı](../cuetocut/engine/assets/skills/cuetocut-storyboard/SKILL.md) bir açılış görüntüsü, duyulabilir bir vurgu ve okunabilir bir sonuç kurar. Kesme anında izleyicinin takip ettiği ayrıntı korunur.
2. [Sanat yönetimi](../cuetocut/engine/assets/skills/cuetocut-art-direction/SKILL.md) telefonda algılanan silueti, ışığı, vurguyu ve altyazıya ayrılan alanı planlar. Bu iki beceri ortak anlatım planına girer.
3. [3B model](../cuetocut/engine/assets/skills/cuetocut-rig/SKILL.md) görünür yüzeyi, desteği, bağlantıyı ve gerekirse hareketin izleneceği noktayı kurar.
4. [Hareket ve kamera](../cuetocut/engine/assets/skills/cuetocut-blocking/SKILL.md) her çekimin hareketini ve karşılaştırma noktasını seçer. İz gerekiyorsa Blender seçilen noktanın geçmiş konumlarını gösterir. Açısal değişimi göstermek için aynı noktadan çıkan iki çizgi kullanılabilir. Kesikli çizgi referansı, düz çizgi hareketli parçanın yönünü gösterir. Uzun hareketlerde ışık ana parçayı izler. Görsel göstergeler tek başına bir fizik simülasyonu sayılmaz.
5. [Yönetmen](../cuetocut/engine/assets/skills/cuetocut-directing/SKILL.md) izleyicinin sorusuyla açılış görüntüsünü ve son sahneyi ilişkilendirir. Anlatımda bir bağlantı eksikse önce o cümleyi, komşu cümleleri ve kaynaklarını birlikte değerlendirir.
6. [Animasyon](../cuetocut/engine/assets/skills/cuetocut-animation/SKILL.md) bütün çekimleri aynı zaman çizelgesinde kurar. Kesmede konum, dönüş ve boyut korunur. Aydınlatma, yüzeyler ve modelin kesiti film boyunca ortaktır.
7. [Görüntü denetimi](../cuetocut/engine/assets/skills/cuetocut-screening/SKILL.md) açıklamayı ve kaynakları Blender’ın çizdiği karelerle karşılaştırır. Kritik yönde belirsizlik veya gizli temas kalırsa çekim reddedilir.

## Yakın planlar ve hareket

Mekânı olan bir anlatıda yönetmen önce kimin neye ulaşmaya çalıştığını ve sonuçta neyin değiştiğini belirler. Özgün 3B çekimlerde ana modelin yanında sabit bir çevre kurulabilir. Ön ve arka planlar için en fazla 20 ek parça ayrılır. Çevre kameraya bağlanmaz. Yönlü ışık ve ufuk farklı bakışlarda aynı yere aittir. Bir ayrıntının yakın planına geçildikten sonra geniş açıya dönmek, izleyicinin hareketin sonucunu aynı yerde görmesini sağlar.

Bu yöntem, sayısal ölçülerden oluşturulmuş stilize modeller kullanır. Hazır karakter kütüphanesi, insan hareketi yakalama veya gerçek dünyadan taranmış mekân içermez. Her görüntü denetimden geçse bile eğitim amaçlı bir canlandırmanın gerçek olayın bütün fiziksel koşullarını temsil ettiği varsayılamaz.

Bir parçanın biçimi boyunca eni ve derinliği değişiyorsa Blender gövdeyi farklı elips kesitlerinden kurabilir. Parçanın yan görünüşü, mat yüzeyin dokusu ve parlak kaplaması da ayrı tanımlanabilir. Hareketli iki parçayı birleştiren bir çubuğun uçları iki bağlantı noktasını izleyebilir. Bu bağlantı tek başına eklem sınırlarını, kuvvetleri veya gerçek bir mekanizmanın dayanımını hesaplamaz.

Denetçi her çekimde odak parçasını ve varsa karşılaştırma yüzeyini arar. Parça hiçbir örnekte görünmüyorsa, yönetmen çekimin başında, ortasında ve sonunda görünen diğer yüzeylerin adlarını alır. Yeniden seçilen yüzeyin anlatılan olayı gösterip göstermediğini görsel denetim belirler. Otomatik taslak bu denetimden geçemezse sistem ilk isteğe ve doğrulanmış kaynaklara dönerek çekim sırasını yeniden kurabilir. Kullanıcının verdiği metin ve ses kayıtları bu yeniden planlamanın dışında kalır.

## Konudan teslimata

Cloud proje ve kuyruk kayıtlarını tutar. Bilgisayarda Codex Hybrid etkinse istemci dosyasız bilgi videosu isteğini alır. Çekim planı, kaynak araştırması, metin ve seslendirme tamamlanınca [yönetim modülü](../cuetocut/engine/studio.py) her çekim için anlatımı, görüntü yöntemini ve varsa gerçek seslendirmeden ölçülen kare sayısını kaydeder. Plan, önizleme ve reddedilen denemeler cihazdaki proje çalışma alanında kalır.

| Karar | Uygulama |
| --- | --- |
| Kullanıcının eklediği dosya veya zorunlu gerçek görüntü | Öncelikle dosya ve kullanım koşulları kontrol edilir. Bir modelle zorunlu görüntünün yerine geçilemez. |
| Hareketli çizim | Önceki çizim, renk ve hareket yönü yeni çekime taşınır. Katmanlar ana hareket, takip ve sonuç için farklı anlarda hareket edebilir. HyperFrames kuruluysa yerel tarayıcıda, standart çizimde FFmpeg ile işlenir. |
| Özgün 3B animasyon | Bilgi videosunda otomatik veya teknik tarz ve açık bir 3B isteği gerekir. Codex modelin parçalarını, kesitlerini ve hareketlerini tanımlar. [Zaman çizelgesi](../cuetocut/engine/timeline.py) sayısal sınırları, eklemleri ve kesme anlarını doğrular. Blender yalnızca istemciyle gelen çizim programını çalıştırır. |
| Kurgu | Konuşma, altyazı, müzik ve efektler sahnelerin zamanlarına yerleştirilir. Son videodaki hareket kaynak çekimle karşılaştırılır. Denetimlerden sonra cihaz dosya özetlerini doğrular ve panelde oynatmaya açar. |

Bu akışta her görev için ayrı bir model oturumu açılmaz. Örneğin ışık, malzeme ve şekil tek tasarımda hazırlanır. Kaynak, ses ve çizim değişmediyse onaylanmış çalışmalar tekrar kullanılabilir. Çekim değiştiğinde ilgili kareler yeniden incelenir. Bir fizik motoru veya profesyonel güvenlik doğrulaması gerektiren iddialarda bu inceleme tek başına yeterli değildir.

## Otomatik sınama

Geliştirme ortamında `python -B tests/film_pilot.py D:/Pilot "Bir mekanizma nasıl açılır? 3B animasyonla anlat."` komutu tek bir konuyu gerçek üretim işçisine gönderir. İstenirse ikinci ve sonraki konular ayrı argüman olarak eklenir. Test internete ve oturum açılmış Codex hesabına erişir, hesap kotasını kullanır. Yerel EMA Lightning, FFmpeg ve 3B istekleri için Blender hazır olmalıdır. `--model` ile model seçilir. Ayrı bir test klasörü kullanın.

Komut hazırlanan videoyu sesle birlikte baştan sona çözer, dosya özetlerini ve denetim kayıtlarını okur, 3B çekimlerin sürekliliğini kontrol eder. Sonuç aynı iş klasöründeki `pilot.json` dosyasına yazılır. Bu komutun kapsamı masaüstü işçisidir. Sunucu kuyruğu ve oynatma bağlantısı ayrıca sınanır.

İşçi meşgulse pilot aynı işi sınırlı sayıda yeniden dener. Kendi güvenilir test klasöründeki yarım işi `python -B tests/film_pilot.py <job.json> --resume` ile sürdürebilirsin. Tamamlanmış dosyaları yeniden üretmeden denetlemek için `--verify` kullan.

## Tekrar maliyetini sınırlamak

Uzun bir parça kadrajdan geçerken merkezi çok uzakta kalabilir. Kamera önce parçanın uzun eksenini görüntü alanıyla kesiştirir. Kesişim boyunca örneklenen ışınların hangi yüzeye çarptığını ölçer. Önünde başka bir cisim varsa arkadaki yüzey görünür sayılmaz. Bu ölçüm kamera seçimine yardım eder. Bir nesnenin görünmesi, anlatılan değişimin doğru olduğunu tek başına göstermez.

Bir 3B tasarım en fazla dört farklı görüntü denetiminden geçer. Aynı görüntü tekrar dönerse yeniden inceleme istenmez. Kamera düzeltmesinden sonra aynı sahne yine kapanıyorsa hareketin sahnede nasıl gösterildiği yeniden ele alınır. Paylaşılan parçalar değiştiğinde bütün çekimler tekrar incelenir. Son hata Cloud’a iletilir. Yeni bir üretim talebi ayrı bir denemedir.

Yeni 3B akışında denetçi her çekimden dokuz kare görür. Başlangıç, bitiş ve üç çeyrek noktası sabittir. Diğer dört kare için hareket eğrilerindeki yön değişimleri ve sabit kareler arasına düşen uç konumlar önceliklidir. Bu anlar kamera görüşü kontrolünde de kullanılır. Denetçiye karelerin zamanları verilir. Çok kısa bir etkileşim yine de bu sınırlı örneklerin arasına düşebilir.

## Uçtan uca denemeler

19 Aralık 2026 tarihinde, geliştirme sırasında Windows üzerinde GPT-6.3 Astra, EMA Lightning ve FFmpeg ile yapılan denemelerde başlangıç girdisi bir konu ve 15 saniyelik dikey bilgi videosu ayarıydı. Kullanıcı metni, görseli, elle hazırlanmış sahne veya düzenlenmiş çıktı kullanılmadı. Kayıtlar aynı geliştirme turunun farklı aşamalarına aittir.

| Konu | Görüntü | Teslim süresi | Çıktı | Doğrulama |
| --- | --- | --- | --- | --- |
| Güneş tutulması | HyperFrames, dört sahne | 10 dk 7 sn | 13,61 sn | Masaüstü işçisi, 20 kalite kontrolü ve yayın dosyaları |
| Her sıçramada azalan yükseklik | Blender, dört sahne | 9 dk 18 sn | 12,31 sn | Yerel Cloud kuyruğu, 20 kalite kontrolü ve oynatıcı |
| Sesin havada yayılması | HyperFrames, dört sahne | 10 dk 15 sn | 13,52 sn | Yerel Cloud kuyruğu, 20 kalite kontrolü ve oynatıcı |

3B denemesinde ilk iki anlatım reddedildi. Üçüncü anlatım geçti. Dördüncü çekim iki kez otomatik düzeltildi. İlk denemede kullanılan beş kareli denetimin kısa yön değişimlerini kaçırdığı görüldü. Dokuz kareli denetim aynı sahne verisi üzerinde ayrıca sınandı.

Sesin yayılması denemesinde son çizim ilk kare denetiminde reddedildi. Sistem ilk üç çekimi koruyup sonuncusunu yeniden çizdi. Üç denemede de video ve ses baştan sona çözüldü, yayın dosyaları ve SHA-256 değerleri denetlendi. Test kaydı duruyorsa `python -B tests/film_pilot.py --verify D:/Pilot/.../job.json` komutuna gerçek iş dosyasının yolunu vererek aynı çıktıyı model çağırmadan tekrar sınayabilirsin.

Yerel Cloud sınaması geçici hesap, cihaz eşlemesi, gerçek HTTP ve oynatma bağlantısı ile bellekte çalışan bir test deposu kullandı. Oynatıcının istediği 4.096 bayt, cihazdaki dosyayla karşılaştırıldı. Üretim sunucusundaki hesaplara test projesi eklenmedi. Bu ölçümler tüm konuların aynı sürede veya aynı kalitede tamamlanacağını göstermez.

## Kaliteyi ölçmek

Konuyu, kaynakları, modeli ve anlatımı sabit tutarak önceki sürümle karşılaştır. Her çekim için şu soruları ayrı kaydet.

- Sessiz izleyince hangi nesnenin hangi yöne gittiği ve neyin sabit kaldığı belli mi?
- Bir önceki çekimin bıraktığı soruya cevap veriyor mu? Benzer açılı iki çekim farklı bilgi veriyor mu?
- Altyazı geldiğinde hareket, temas noktası ve sonuç okunabiliyor mu?
- Anlatımdaki olgu ve yön, kaynaktan ve görüntüden ayrı ayrı doğrulanabiliyor mu?
- İlk denetim, düzeltmeler, son işleme ve teslim kaç saniye sürdü? Kaç çağrı tekrarlandı?

Beş karelik bir önizleme ses eşlemesini, tüm ara kareleri veya cihazdan oynatmayı doğrulamaz. Bunlar için son video ve panel teslimi ayrıca sınanır.

## Windows önizlemesinde gözlenen sonuçlar

### WebGL ve Three.js · 20 Aralık 2026

Üç denemede model toplam yedi program yazdı. Windows paketindeki grafik motoru on çekimin her birinden altı kareyi aynı kodlarla yeniden işledi. Videolar 1080 × 1920 ve 24 kare/sn olarak kodlandı.

| Konu | Verilen bilgi | Sonuç |
| --- | --- | --- |
| Kutup ışıkları | Türkçe konu, otomatik kaynak araması ve 15 saniye hedefi | Yönetmen dört çekimde WebGL seçti. Dört ayrı GLSL programı, EMA seslendirmesi, altyazılar ve yayın paketi üretildi. 386 karelik film 21 denetimi geçti. Kaynak sesle son sesteki en büyük zaman farkı 0,2 ms ölçüldü. |
| Pikap | Konu ve [kartuşun çalışma ilkesi](https://ortofon.com/blogs/news/understanding-vinyl-cartridges) | Yönetmen Three.js seçti. İlk üç çekim aynı iğneyi ve oluğu tek programla canlandırdı. Hoparlör için ikinci program üretildi. Sessiz önizleme 12 saniye sürdü. |
| Rüzgâr türbini | [Kaynak](https://www.energy.gov/articles/how-wind-turbine-works), iki çekim tarifi ve Three.js tercihi | Model kanat profilini ve hava akımını tek programda oluşturdu. İki çekimin kaynak kodu aynıydı. Sessiz önizleme 5,5 saniye sürdü. |

Kutup ışıkları denemesi ilk senaryo incelemelerinde durdu. Metin bütünlüğü düzeltildikten sonra aynı iş sürdürüldü. İş kaydında toplam 41 model çağrısı ve 18 dakika 41 saniye var. Bu ölçüm ilk denemeleri de kapsar. Pikap ve türbin denemeleri yalnızca görüntü üretimini sınar.

### Blender · 19 Aralık 2026

19 Aralık 2026 tarihli geliştirme denemelerinde GPT-6.3 Astra ve Blender kullanıldı. Süreler tek bir bilgisayardaki gözlemlerdir. Modelin yanıtı, sahnenin karmaşıklığı ve ekran kartı süreyi değiştirir.

| Otomatik sınama | Gözlem |
| --- | --- |
| Menteşeli kutu | İki çekim ilk incelemede kabul edildi. Model ve denetim toplam 52 saniye sürdü. |
| Açılır güneş paneli | Işık yönüyle ilgili iki düzeltmeden sonra üçüncü incelemede kabul edildi. Toplam süre 107 saniyeydi. |
| Yatay sürgü | İki çekim ilk incelemede kabul edildi. Toplam süre 60 saniyeydi. |
| Küçük açıların ve aynı anda hareket eden parçaların bulunduğu altı çekim | İlk denetim yaklaşık iki dakikada başladı. Bir deneme 312 saniyede kabul edildi. Son düzeltmeyi birden fazla kadrajla yeniden deneyen testte denetçi bazı hareketleri hâlâ okunaksız buldu. |

İlk üç düzenek kontrollü hareket tariflerini sınar. Son denemede de önceden kaydedilen anlatım ve kaynaklar kullanıldı. Bu sonuçlar farklı konularda aynı kaliteyi garanti etmez. Özellikle birbirini örten parçalar ve küçük yön değişimleri için sonuç değişken kalıyor.
