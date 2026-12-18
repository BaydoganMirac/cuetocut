# CueToCut kısa video yönetimi

Bir videoyu iki kez izleyerek değerlendirebiliriz. İlkinde sesi kapatıp neyin değiştiğini tarif ederiz. İkincisinde ekrana bakmadan hikâyeyi dinleriz. Her iki anlatım da aynı sonuca götürmeli. CueToCut bu iki değerlendirmeyi ayrı adımlarda yapar.

## Üretim araçlarından aldığımız dersler

| Kaynak | Gözlem | CueToCut’ta karşılığı |
| --- | --- | --- |
| [Video Director](https://github.com/SallyRS/video-director) | Görsel yönü birkaç kareyle belirleyip hareketi tam çıktıdan önce sınar. | Sanat yönetimi iki açılış fikrini zihinde karşılaştırır. Seçilen 3B model beş anda görüntülenir. İki ayrı video üretilmez. |
| [Motion Explainer](https://github.com/Marwanenoudouar10/motion-explainer) ve [Vox Explainer](https://github.com/per-simmons/vox-explainer-skill) | Sesin süresi, görüntü vurguları ve çekimler arasındaki bağlantı birlikte planlanır. | Anlatım tek parça dinlenir. Her cümleye görsel bir karşılık verilir. Desteklenen yerel işlerde ses ve altyazı süresi çizim öncesinde kontrol edilir. |
| [Blender eğitim videosu becerisi](https://github.com/sunxiayi/make-blender-education-video-skill) | Kaynak kontrolü ve temsilî kare incelemesi maliyetli işlemlerden önce gelir. | Bilgi videolarında her çekim bir kaynağa bağlıdır. Denetçi kareleri, söylenenleri ve kaynakları birlikte görür. |
| [Blender Procedural Animation](https://github.com/remi-kailli/blender-procedural-animation-skill) | Malzeme, eklem, poz ve hareketin ağırlığı ayrı tasarım kararlarıdır. | Ortak model bir kez kurulur. Kamera, hareket ve ortak parça düzeltmeleri farklı kapsamda uygulanır. |
| [Remotion Skills](https://github.com/remotion-dev/skills) ve [kareler arası değer hesabı](https://www.remotion.dev/docs/interpolate) | Hareket belirli bir karede yeniden hesaplanabilir. | Blender aynı zaman değerini hem önizlemede hem son çekimde kullanır. Önceki konumlar dünya koordinatlarında örneklenir. |
| [HyperFrames](https://github.com/heygen-com/hyperframes) | Zaman çizelgesi, doğrulama ve işleme ayrı adımlar olarak sınanabilir. | Modelin çıktısı sınırlı sahne verisi olarak kontrol edilir. Kod çalıştırma yetkisi modele verilmez. |

Bu projeler yöntemleri karşılaştırmak için incelendi. Kullanıcıdan bu depoları kurması veya farklı bir sağlayıcıya geçmesi beklenmez. Örnek videolar farklı bütçeler, hazır varlıklar ve insan düzenlemeleri içerebilir. Aynı koşullarda ölçülmüş bir model sıralaması yok.

## Kurulumla gelen beceriler

1. [Çekim planı](../cuetocut/engine/assets/skills/cuetocut-storyboard/SKILL.md) bir açılış görüntüsü, duyulabilir bir vurgu ve okunabilir bir sonuç kurar. Kesme anında izleyicinin takip ettiği ayrıntı korunur.
2. [Sanat yönetimi](../cuetocut/engine/assets/skills/cuetocut-art-direction/SKILL.md) telefonda algılanan silueti, ışığı, vurguyu ve altyazıya ayrılan alanı planlar. Bu iki beceri ortak anlatım planına girer.
3. [3B model](../cuetocut/engine/assets/skills/cuetocut-rig/SKILL.md) görünür yüzeyi, desteği, bağlantıyı ve gerekirse hareketin izleneceği noktayı kurar.
4. [Hareket ve kamera](../cuetocut/engine/assets/skills/cuetocut-blocking/SKILL.md) her çekimin hareketini ve karşılaştırma noktasını seçer. İz gerekiyorsa Blender seçilen noktanın geçmiş konumlarını gösterir. Açısal değişimi göstermek için aynı noktadan çıkan iki çizgi kullanılabilir. Kesikli çizgi referansı, düz çizgi hareketli parçanın yönünü gösterir. Uzun hareketlerde ışık ana parçayı izler. Görsel göstergeler tek başına bir fizik simülasyonu sayılmaz.
5. [Kamera seçimi](../cuetocut/engine/assets/skills/cuetocut-coverage/SKILL.md) son turda yine takılan çekimler için aynı hareketin beş kadrajını karşılaştırabilir. Bütün seçimleri tek istekte yapar. Seçimden sonra kamera kendiliğinden tekrar çevrilmez.
6. [Görüntü denetimi](../cuetocut/engine/assets/skills/cuetocut-screening/SKILL.md) her çekimde başlangıcı, üç ara anı ve sonu okur. Modelin çizim tarifini doğru kabul etmeden görüntüyü anlatımla karşılaştırır. Kritik yönde belirsizlik veya gizli temas kalırsa çekim reddedilir.

## Tekrar maliyetini sınırlamak

Uzun bir parça kadrajdan geçerken merkezi çok uzakta kalabilir. Kamera önce parçanın uzun eksenini görüntü alanıyla kesiştirir. Kesişim boyunca örneklenen ışınların hangi yüzeye çarptığını ölçer. Önünde başka bir cisim varsa arkadaki yüzey görünür sayılmaz. Bu ölçüm kamera seçimine yardım eder. Bir nesnenin görünmesi, anlatılan değişimin doğru olduğunu tek başına göstermez.

Bir 3B tasarım en fazla dört farklı görüntü denetiminden geçer. Aynı görüntü tekrar dönerse yeniden inceleme istenmez. Kamera düzeltmesinden sonra aynı sahne yine kapanıyorsa hareketin sahnede nasıl gösterildiği yeniden ele alınır. Paylaşılan parçalar değiştiğinde bütün çekimler tekrar incelenir. Son hata Cloud’a iletilir. Yeni bir üretim talebi ayrı bir denemedir.

## Kaliteyi ölçmek

Konuyu, kaynakları, modeli ve anlatımı sabit tutarak önceki sürümle karşılaştır. Her çekim için şu soruları ayrı kaydet.

- Sessiz izleyince hangi nesnenin hangi yöne gittiği ve neyin sabit kaldığı belli mi?
- Bir önceki çekimin bıraktığı soruya cevap veriyor mu? Benzer açılı iki çekim farklı bilgi veriyor mu?
- Altyazı geldiğinde hareket, temas noktası ve sonuç okunabiliyor mu?
- Anlatımdaki olgu ve yön, kaynaktan ve görüntüden ayrı ayrı doğrulanabiliyor mu?
- İlk denetim, düzeltmeler, son işleme ve teslim kaç saniye sürdü? Kaç çağrı tekrarlandı?

Beş karelik bir önizleme ses eşlemesini, tüm ara kareleri veya cihazdan oynatmayı doğrulamaz. Bunlar için son video ve panel teslimi ayrıca sınanır.

## Windows önizlemesinde gözlenen sonuçlar

19 Aralık 2026 tarihli geliştirme denemelerinde GPT-6.3 Astra ve Blender kullanıldı. Süreler tek bir bilgisayardaki gözlemlerdir. Modelin yanıtı, sahnenin karmaşıklığı ve ekran kartı süreyi değiştirir.

| Otomatik sınama | Gözlem |
| --- | --- |
| Menteşeli kutu | İki çekim ilk incelemede kabul edildi. Model ve denetim toplam 52 saniye sürdü. |
| Açılır güneş paneli | Işık yönüyle ilgili iki düzeltmeden sonra üçüncü incelemede kabul edildi. Toplam süre 107 saniyeydi. |
| Yatay sürgü | İki çekim ilk incelemede kabul edildi. Toplam süre 60 saniyeydi. |
| Küçük açıların ve aynı anda hareket eden parçaların bulunduğu altı çekim | İlk denetim yaklaşık iki dakikada başladı. Bir deneme 312 saniyede kabul edildi. Son düzeltmeyi birden fazla kadrajla yeniden deneyen testte denetçi bazı hareketleri hâlâ okunaksız buldu. |

İlk üç düzenek kontrollü hareket tariflerini sınar. Son denemede de önceden kaydedilen anlatım ve kaynaklar kullanıldı. Bu sonuçlar farklı konularda aynı kaliteyi garanti etmez. Özellikle birbirini örten parçalar ve küçük yön değişimleri için sonuç değişken kalıyor.
