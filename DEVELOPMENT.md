# CueToCut · Windows kurulumu ve geliştirme

Windows kurulum paketini kullanıyorsan [yerel üretim adımlarına](#yerel-üretim) geç. [Masaüstü indirmeleri](README.md) sayfasında Mac ve Windows paketlerini bulabilirsin.

## Windows’ta kaynak koddan çalıştırma

1. Windows'ta Python 3.12 veya daha yeni bir sürümle `CueToCut.cmd` dosyasını aç.
2. Cloud adresini yaz, **Cloud panelini aç** düğmesine bas ve tarayıcıda hesabını oluştur.
3. Panelde **Cihaz bağla** ile aldığın kodu Windows istemcisine yaz. Kod tek kullanımlık ve beş dakika geçerli.
4. **MP4 seç**, **Klip ekle**, sonra **Cloud’da izle**. Klibi Cloud panelindeki **Projeler** listesinde de bulabilirsin. İzlemek için Windows istemcisini açık tut.

İstemci sürüm kaydını Cloud’a eşitler. Dosyayı ancak oynatma sırasında 512 KiB'a kadar parçalarla okur. Cloud hesabınla aynı tarayıcı oturumunu kullan. İstemci cihaz bağlantısını `%LOCALAPPDATA%\CueToCut` altında Windows DPAPI ile korur. Cihaz erişimi Cloud panelindeki **Bilgisayarlarım** alanından kaldırılır.

Dağıtımda `CUETOCUT_CLOUD_URL` ile başlangıç Cloud adresi verilebilir. HTTPS gerekir. Yerel geliştirmede geri döngü adreslerinde HTTP kullanılabilir.

## Yerel üretim

### Windows’ta üretim yöntemi

**Yerel stüdyo** ekranında **Yerel ▾** düğmesini aç. Yöntem ve sağlayıcı seçimini yaptıktan sonra **Yöntemi seç** düğmesine bas. Başlatmadan önce hangi verilerin nereye gönderileceğini görebilirsin. Yöntem seçimi masaüstünden başlattığın yeni iş için geçerlidir. Cloud’dan gelen işlere ve yorumlara dış sağlayıcı izni verilmez.

| Yöntem | Senaryo ve kare denetimi | Seslendirme |
| --- | --- | --- |
| Yerel | Ollama. Bazı görsel tarzlar için ComfyUI gerekir. | Türkçe EMA Lightning, İngilizce Windows sesi veya iki dilde de kişisel VoxCPM2 |
| Hybrid | Codex, Claude veya Gemini | Türkçe EMA Lightning ya da Pocket, İngilizce Windows sesi veya iki dilde de kişisel VoxCPM2 |
| Cloud AI | Codex, Claude veya Gemini | Gemini TTS. Ses için ayrıca Gemini API erişimi gerekir. |

Hybrid ve Cloud AI için **Bilgilendirici** türünü seç, dosya veya hazır metin eklemeden konuyu yaz. **Stüdyo seçsin**, **Teknik şema** ve **Belgesel** desteklenir. Bu iki yöntemde Ollama ve ComfyUI aranmaz. Öykü ve hazır dosya işlerinde Yerel’i kullan. Her üç yöntemde de bilgisayarın açık kalmalı. Python üretim bileşenleri, FFmpeg ve FFprobe gerekir. Kaynak taraması, üç boyutlu çekimler, kurgu ve dosyaların saklanması cihazda yapılır. Bu nedenle Cloud AI da cihazın işlem gücünü kullanır.

**Codex** için [CLI oturumunu aç](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan). Hybrid akışında çekim planı, senaryo, kaynak değerlendirmesi ve kare denetimi için birden fazla çağrı yapılır. Plan limitleri geçerlidir.

**Yerel stüdyo → Yerel ▾ → Hybrid → Türkçe anlatıcı** menüsünde varsayılan EMA kelime zamanlarını da üretir. [Pocket TTS Turkish](https://huggingface.co/wite-tech/pocket-tts-turkish) için **Tok erkek** veya **Yumuşak kadın** seçebilirsin. İkisi de ilk üretimde aynı yaklaşık 440 MB model dosyalarını Hugging Face önbelleğinde hazırlar. Ses bilgisayarında üretilir. Pocket altyazıları cümle süresi ve metin uzunluğuna göre böler. Yeni işler için **Yöntemi seç** ile kaydet. Başlatılmış işlerde anlatıcı korunur. Cloud AI seslendirmesinde Gemini kullanılır.

Windows 0.2.105 ve üzerinde **Yerel stüdyo → Yerel ▾ → Codex modeli** listesinden hesabında erişimin olan modeli seçip **Yöntemi seç** ile kaydet. Daha önce Hybrid’i seçtiysen menü **Hybrid · Codex ▾** olarak görünür. Kullanılabilen modelleri Codex CLI içinde `/model` ile kontrol edebilirsin. CueToCut’taki liste hesap izinlerini sorgulamaz.

**Codex varsayılanı** seçeneği, bilgisayardaki Codex komut satırının kişisel ayarları okumadan belirlediği modeli kullanır. Belirli bir model seçildiğinde 3B tasarım ve sahne düzeltmeleri yüksek düşünme düzeyinde çalışır. Bu işlem daha uzun sürebilir. Modeli değiştirmek başka bir uygulamanın ayarlarını etkilemez.

### Konudan hikâyeye ve son kareye

Yeni otomatik kurgularda `rhythm-2` altyazıyı satır genişliğinde bir zeminle gösterir. Söz bittiğinde zemin de kalkar. Numaralı bölüm başlıkları ve eski kurgular kendi bant düzenini korur.

Tek çekim düzeltmesinde bağımsız bir sonraki planın aynı kodu, kaynakları ve çekim talimatları doğrulanırsa motor o çekimi tekrar kullanabilir. Kesintisiz devam çekiminde önceki görüntü yine birebir eşleşmelidir. Son film yeniden değerlendirilir. Three.js sahnelerinde `mesh.fitSegment(x1,y1,z1,x2,y2,z2)` birim yükseklikteki parçayı üst grubun koordinatlarında iki uç arasına yerleştirir.

Neden ve nasıl sorularında ikinci okuma, denetçinin yorumuna eklediği gerekçeyi seyircinin gerçekten duyup duymadığını sınar. Yanıt için bir cümle ya da art arda iki cümle alıntılanır. Alıntılar metinde birebir bulunmalıdır. Dinleyicinin aradaki adımı kendisinin eklemesi gerekiyorsa plan ses kaydı öncesinde yeniden yazıma döner.

Windows 0.2.126 yerel önizlemesinde konu vererek Yerel veya Hybrid üretimi başlat. Yönetmen ilk sözün izleyicide uyandırdığı beklentiyi, akışı değiştiren olayı, karşılığını ve son görüntüyü birlikte planlar. Liste, öğretici video ve kurmaca için farklı sonuçlar seçebilir. Döngü veya açık son istiyorsan bunu konuya ekleyebilirsin.

Otomatik bilgi videolarında metin denetçisi ara cümleleri sırayla alıntılar ve her birinin anlatıya katkısını kaydeder. Kopukluk veya tekrar bulursa önce ilgili söz düzeltilebilir. Konudan uzaklaşan bir ayrıntıda plan yeniden ele alınır. Bu denetim sırayla bağımsız maddeler sunan liste isteklerini kapsamıyor. Çekim planı, dinleyicinin saptadığı dönüm noktasına onun gerekçesini taşır. Web ve Three.js ile hazırlanan kapanışlarda yönetmen, uygun olduğunda hemen önceki görüntüyle birlikte aynı üretimin ilk grafik çekiminden bir kare de alır. Konuşma akışı ve görsel devamlılık konusunda son karar modelin değerlendirmesine bağlıdır.

**Yerel stüdyo → Reels senaryosu** ekranında yeni taslaklar **Giriş**, **Gelişme** ve **Sonuç** halinde görünür. **Dönüm noktası** notu, hangi sahnenin gidişatı nasıl değiştirdiğini açıklar. **Senaryoyu kopyala** düğmesi yalnızca seslendirilecek metni alır. Önizleme `tr`, `es-MX`, `ja`, `ar` ve `zh-Hant-TW` gibi dil kodlarını kabul eder. Metnin niteliği seçilen modelin dil becerisine bağlıdır. Cloud üzerinden uçtan uca üretimde cihazın bildirdiği Türkçe ve İngilizce seçenekleri geçerlidir.

1. Metin denetçisi yalnızca söylenenleri ve konuyu okur. Gelişmedeki kritik cümleyi ve son sözü metinle karşılaştırır. Bir sayı açıklanıp anlamı havada kaldıysa veya olayın sonucu duyulmuyorsa senaryo yeniden ele alınır. Kısa videoda yanıt ve etkisi aynı cümlede verilebilir. Kullanıcının sağladığı metin, ses ve revizyonlar otomatik hikâye yazımından ayrı tutulur.
2. VoxCPM2 sahne duygusunu ve sabit ses örneğini korur. Kapanış tonu son konuşma parçasına uygulanır. Motor temiz kaydın ses düzeyini 10 ms aralıklarla ölçer. Yeni hikâyelerde süre sınırları içinde net cevap için yaklaşık 1,15 sn, düşünceli bitiş için 1,42 sn, vurucu bitiş için 0,48 sn ve açık son için 0,90 sn görüntü payı hedefler. Döngüye ek bekleme koymaz. İlk iki türde son sözden sonra 0,55 sn bile yer kalmazsa plan yeniden süre kontrolüne girer.
3. VoxCPM2 altyazılarında aynı cümlede bitişik iki kartın geçişi, okunma süresi elveriyorsa yakındaki belirgin duraklamaya taşınır. Bu, kelime düzeyinde zorunlu hizalama yapmaz. Elle belirtilmiş altyazı grupları korunur.
4. Son kontrol, çıktıdaki açılışı ve son kareyi birlikte inceler. Görsel sonuç eksikse çekim, anlatım konudan saptıysa hikâye yeniden ele alınır. Üretim kaydındaki **Kapanış** satırında son görüntünün açıklamasıyla ölçülebilen son konuşma payı bulunur.

Yerel kontroller için `python -B -m unittest tests.test_story_direction tests.test_reels tests.test_storytelling` çalıştırılabilir. Yeni ses modeli indirmek gerekmez. Mevcut model oturumuyla gerçek dil denemeleri için `tests/reel_pilot.py` hesap kotası kullanır.

**0.2.119 denemesi** · “Suya batırılan bir kalem neden kırılmış gibi görünür?” konusuyla 15 sn hedefli dikey Hybrid işinde model dört WebGL sahnesi seçti. VoxCPM2, aynı sentetik Duru örneğiyle sırasıyla meraklı, meraklı, nötr ve sıcak tonlar kullandı. Üretimden sonra metin, ses, görüntü ve SRT değiştirilmedi. 360 karelik MP4'te son söz yaklaşık 14,19 sn'de bitti. Son kare 15,02 sn'ye kadar göründü. Altı kartın metni anlatımla eşleşti. Bunlar tek bir üretimin ölçümleridir. Aynı konu için `es-MX`, `ja` ve `ar` denemeleri yalnızca senaryo ve son görüntü planını kapsadı.

### Görsel tarz ve çekim planı

Stüdyoda 18 tarz ve otomatik seçim bulunur. İzometrik maket, Teknik ozalit, Piksel sanatı,
Çizgi roman, Suluboya, Kâğıt diorama, Neon kontur ve Karakalem de aynı deniz feneri
üzerinden karşılaştırılabilir. Kapaklar çizim
örneğidir. Üretilen filmin görüntüsü konuya, donanıma ve seçilen motora göre değişir.

Hybrid ve Cloud'da bu sekiz tarzı bilgilendirici türünde, yalnızca konu vererek seçebilirsin.
Hareketli özel çizimler için Grafikler'i etkinleştir. İzometrik maket Three.js'i, diğer
yedi tarz WebGL'i destekleyen cihazları tercih eder. Kaynak görüntüler, sayısal
karşılaştırmalar ve zorunlu mekanizma çekimleri kendi yöntemlerini korur.

Otomatik yönetmen, kesintisiz eylemleri bir arada tutar. Yeni bilgiye geçince genel
görünüm, ayrıntı ya da farklı bir bakış açısı seçer. Sonuçta açılıştaki nesneye döner.
Konuya “tek plan” veya “sabit kamera” yazmak otomatik açı değişikliklerini kapatır.
Çekim kararı direction.json içinde ve ilgili sahnenin camera_plan alanında kayıtlıdır.

Cloud önizlemesi uygun tarzları önerir. Konuya özel Blender çekimi dışında “Stüdyo seçsin”
tercihi işçiye otomatik olarak ulaşır. Hareketli Hybrid anlatımında model, mevcut motorların
desteklediği tarzlar arasından seçer ve gerekçesini story.style_reason içinde tutar.
Her özgün çekimin staging alanında mekân, görsel amaç, yardımcı öğe ve kamera hareketi yer alır.
Bir iç yapı için kesit, bir benzetme için görsel benzerlik, bir sonuç için başlangıca dönüş
planlanabilir. Model konuya uygun olanları kullanır. Kesintisiz bir çekimde kamera hareketi
aynı kurulum içinde devam edebilir. Bir görsel inceleme zaman aşımında bir kez yeniden
denenir. Sabit süre verilmiş çağrılar ve sahne kodu üretimi bu denemenin dışındadır.

### Kendi sesim

Windows önizlemesinde **Yerel stüdyo → Üretim yöntemi → Yerel veya Hybrid → Kendi sesim** yolunu izle. Yöntem penceresini geçerli yöntemin yanındaki ▾ düğmesi açar.

**Motor seç…** düğmesiyle önceden kurduğun **chatterbox-v3** veya [vox-full](docs/vox-full.md) klasörünü bağla. **Ayır** standart Vulkan paketine döner. Aşağıdaki ilk adım standart paket içindir.

**Chatterbox Multilingual V3** yerel CUDA ortamında çalışır. Aynı üst dizinde iki güvenilir klasör gerekir. `chatterbox-v3` içindeki `packages` (chatterbox-tts 0.1.7), `weights` (V3), `tmp` ve `hf` dizinleri mevcut olmalı. `vox-full` Python ortamını, faster-whisper-small modelini ve ses eşleştiricisini sağlar. Chatterbox seçiliyken VoxCPM2 ağırlıkları yüklenmez. Bu klasörlerdeki kod çalıştırıldığı için yalnızca güvendiğin kurulumları seç. Kurulum dosyası modelleri içermez.

Yönetmen kısa bölümler için aynı ses örneğiyle üç okuma üretir. Metin eşleşmesine öncelik verir. Soru, vurgu, anlatıcının tınısı, perde değişimi ve kapanışa göre seçim yapar. Yalnız sessiz aralıklarda ek durak bırakır. Eşleşmeyen ikiliyi ayrı ayrı dener ve doğrulama yine başarısızsa üretimi durdurur. Önizleme ve kurgu doğrulanmış dosyaları paylaşır. [Chatterbox](https://huggingface.co/ResembleAI/chatterbox) filigranı açık kalır.

1. Üretim bileşenlerini ve FFmpeg’i hazırla. **Paketi indir** yaklaşık 3,63 GB indirir. Dosyalar üretim diskinde tutulur. **Doğrula** görünüyorsa paket zaten bulundu. Windows x64 ve Vulkan destekli bir ekran kartı gerekir. Test sistemi 8 GB RTX 3070 kullandı.
2. Kendine ait 5–30 saniyelik temiz, müziksiz bir kayıt seç. Tek kişi konuşsun. WAV, MP3, M4A, OGG, FLAC ve WebM kabul edilir. Kayıt iznini onayla ve **Ses dosyası seç** düğmesine bas.
3. **Sesimi dene** aynı sesle bir soru ve ardından sıcak bir cümle üretir. **Sesimi kullan** ile kişisel sesi yeni Yerel ve Hybrid işlerinde etkinleştir. **Yöntemi seç** ile üretim yöntemini kaydet. Türkçe ve İngilizce kanallarda konu girmek yeterlidir. Kişisel ses etkinken Hybrid menüsündeki hazır ses tercihin saklanır.
4. **Kullanmayı bırak** yeni üretimler için hazır seslere döner. **Kaldır** şifreli örneği de siler. Kaynak dosyan, önceden oluşturulmuş konuşma kayıtları ve videoların korunur. Sıraya alınmış bir iş eski örneği gerektirir. Örnek değişirse aynı kaydı geri yükle veya yeni iş başlat.

Referans, eşleşen kitaplık için Windows DPAPI ile saklanır. Üretim sırasında geçici bir WAV oluşturulur. İşlem sonunda temizlenir. Kişisel ses örneği senaryo modeline, Cloud’a veya arşive eklenmez. Videoda üretilen konuşma duyulur. Cloud’dan gelen işlerde ve Cloud AI yönteminde kişisel ses kullanılmaz. Projeye anlatım dosyası eklersen o dosya kullanılır. Ses örneğini proje medyası olarak ekleme.

Mevcut senaryo modeli her sahne için bir söyleyiş seçer. Etiketler konuşma metnine eklenmez. [VoxCPM2](https://huggingface.co/ggml-org/VoxCPM2-GGUF) (Apache 2.0) ve [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal/tts.md#voxcpm2) yerelde çalışır. Seslendirme için API ücreti yoktur. Hybrid sağlayıcısının kendi ücretleri ve kullanım limitleri geçerlidir. Yalnızca yerel modeller için Yerel’i ve Ollama’yı seç.

Chatterbox, her işte tek bir orijinal ses referansını kullanır. Yönetmen cümleleri tek tek ve art arda dinleyerek ses eşleşmesini denetler. Beş geniş frekans bandında ölçtüğü farkı azaltmak için yeterince uzun kayıtlara en fazla 2 dB dengeleme uygular. Konuşmanın hızını ve perdesini değiştirmez. Sahne kaydındaki `performance[].direction` alanında düzeltme öncesi ve sonrası frekans dağılımı farkı, uygulanan kazanç ve varsa durak süresi bulunur. Bu fark algısal bir kalite puanı değildir.

### Ses tutarlılığını sınama

Windows 0.2.120 önizlemesinde yönetmen her cümleyi orijinal örnekle üretir. Referans ve üretim tohumu film boyunca sabit kalır. Sahnenin duygusunu senaryo modeli seçer. Yerel motor, her okumayı hem referansla hem de seçilmiş bir önceki kayıtla karşılaştırır. Yeterli bir ilk okumada ek üretim yapılmaz. Ses karakteri fazla değişirse aynı duygunun daha ölçülü yorumları denenir. En fazla üç denemeden geçerli olanlar arasında en uygun kayıt seçilir. Kayıt için uygun bir yorum bulunamazsa üretim durur.

**Ses tutarlılığı** kontrolü seçilen kayıtların en düşük referans benzerliğini ve ardışık konuşma parçalarında ölçülebilen en büyük ortanca perde farkını gösterir. WeSpeaker ekibinin [ResNet34-LM modeli](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) değiştirilmeden kullanılır. Modeller ve ses vektörleri masaüstü arayüzüne yüklenmez. Ölçüm değerleri yerel üretim kaydında `scenes[].performance` altında bulunur. Vektörler bu kayda girmez.

Motor ses rengi karşılaştırmasında kosinüs benzerliği kullanır. Referans eşiği 1,6 saniyeden kısa kayıtlarda 0,32, diğerlerinde 0,45'tir. İki okumanın birbirine benzerliği, ortanca perde, bir önceki bitişle yeni girişin perde aralığı ve seviye değişimi de değerlendirilir. Perde güvenilir biçimde ölçülemezse o değer atlanır. Cümle genelinde ses seviyesi en çok 6 dB azaltılabilir veya 5 dB artırılabilir. Perdeye sonradan müdahale edilmez. Bunlar deneysel kurgu ölçütleridir. Telaffuz, duygu veya birebir benzerlik garantisi vermez. Kimlik doğrulamak için kullanılmaz.

İlk sesleme, süre tahmini ve kurgu ortak önbelleği kullanır. Yeni kayıtlarda önceki konuşma parçasının anahtarı da hesaba katılır. Kilitli bir sahne, öncesindeki cümle değişse bile korunan kaydını kullanır. Önceki sürümlerin kilitli kayıtları eski anahtarla açılır. Kelime başlangıçları tahminidir. Çevrimdışı denetimler için `python -B -m unittest tests.test_performance tests.test_voxcpm tests.test_story_direction` çalıştırılabilir.

Paket seçimli yüklenir. Sabit sürümler ve SHA-256 özetleri `cuetocut/engine/vox_assets.py` dosyasındadır. Önceden indirilmiş bir paket için yerel istemci verisinin yanındaki `voxcpm2-runtime.json` dosyasında `models` iki GGUF’ın, `tools` llama-tts.exe’nin, `match` ONNX dosyasının bulunduğu mutlak dizinlerdir. Denetimler aynı özetleri kullanır. `python -B -m unittest discover -s tests -p test_voxcpm.py` ek model indirmeden yönlendirme, kayıt kilidi, gizlilik ve yeniden deneme davranışını sınar.

**0.2.120 denemesi** · “Mısır tanesi patlayınca neden beyaza dönüşür?” konusuyla yapılan Türkçe Hybrid üretiminde model üç Three.js çekimi ve bir WebGL çekimi seçti. Duru'nun dört okumasında sırasıyla 203, 198, 225 ve 200 Hz ortanca perde ölçüldü. Üçüncü cümle için üç yorumdan ikincisi kullanıldı. Açılış görseli reddedildiğinde ses kayıtları korundu. Son videoda altı altyazı kartı vardı. En büyük sahneler arası ortanca perde farkı 2,28 yarım ses, son cümleden sonraki görüntü payı 0,87 saniyeydi. Bunlar bu cihaza ve denemeye ait gözlemlerdir.

### Dış sağlayıcılar ve Cloud işleri

**Cloud’dan gelen bilgilendirici konular için Codex Hybrid kullan** açıksa seçim yeni işleri alan bilgisayarda uygulanır. Yerel işler sıraya alındığında, Cloud işleri bilgisayarda başladığında seçim sabitlenir. Otomatik düzeltme sırasında başka modele geçilmez. Seçilen modele erişemiyorsan seçimi değiştirip Cloud’da **Yeniden dene** ile yeni bir üretim başlat.

**Claude ve Gemini** deneysel bağlantılardır. Yöntem penceresinde sağlayıcıyı seçip **Anahtar ekle** ile kendi API anahtarını kaydet. Windows anahtarı kullanıcı hesabın altında şifreler. **Kaldır** yalnızca cihazdaki kaydı siler. Alternatif olarak `ANTHROPIC_API_KEY` veya `GEMINI_API_KEY` ortam değişkenlerini kullanabilirsin. Kayıtlı anahtar önceliklidir. Bir anahtarı kaydetmek, model erişimini doğrulamaz. Sağlayıcı, otomatik düzeltmeler ve yeniden denemeler için de ücret alabilir. [Claude API](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) · [Gemini API fiyatları](https://ai.google.dev/gemini-api/docs/pricing) · [Gemini seslendirme](https://ai.google.dev/gemini-api/docs/speech-generation)

Konu, kaynak alıntıları, anlatım ve inceleme kareleri doğrudan seçilen sağlayıcıya gönderilir. Cloud AI’da Gemini ayrıca seslendirme metnini ve gerekirse ad veya ölçü içeren kısa ses kesitlerini alır. Anahtarlar proje kaydına veya CueToCut Cloud’a gönderilmez. Sağlayıcı yanıt vermezse iş başka hesaba veya yerel modele aktarılmaz.

**Üç boyutlu teknik anlatım** için [Blender 4.5 LTS](https://www.blender.org/download/lts/4-5/) sürümünü kurup CueToCut’ı yeniden aç. Windows’ta **Bilgilendirici** türünü ve **Teknik şema** tarzını seç. Örneğin “İki dişli birbirini nasıl döndürür?” diye sor. İstemci, kaynaklarla uyumlu bir hareket seçerse üretim sırasında **Blender ile 3B çekim** görünür. Blender’ı ayrıca açman gerekmez.

Kütüphanede birbirine geçen iki dişli, basit sarkaç, krank ve biyel ile dört zamanlı benzinli motorun kesiti var. Bunlar öğretici genel modellerdir. Belirli bir ürünün gerçek görüntüsünü istediğinde lisanslı medya araması kullanılır. Blender çekimleri ComfyUI kullanmaz. Başka sahneler, seçilen yönteme göre ek modeller gerektirebilir.

İstemci Blender’ı sistem yolunda veya Windows’un standart Blender Foundation klasöründe arar. Taşınabilir kurulumda **Üretim hazırlığı → Grafikler → Blender seç…** ile güvendiğin `blender.exe` dosyasını göster. Sürüm denetimi başarılı olunca seçim hem hazırlık hem üretim için kaydedilir. **Otomatik ara** bu seçimi kaldırır. Elle seçim yoksa `CUETOCUT_BLENDER` ortam değişkeni otomatik aramadan önce gelir. Blender yalnızca paket içindeki sahne kodunu çalıştırır.

**Cloud işleri için Codex Hybrid** masaüstünde ayrı bir izin gerektirir. 15, 30, 45 veya 60 saniyelik bilgilendirici konularda Stüdyo seçsin, Teknik şema ve Belgesel ile kullanılabilir. Ses dili, Codex CLI ve Blender desteği ayrıca bildirilir. Güncel sunucu bu kuyruğu destekliyorsa istemci sadece uyumlu işleri alır. Dosya, hazır metin veya revizyon içeren projeler bu izni kullanmaz. Konu, yayın sınırları, kaynak alıntıları, senaryo ve denetim kareleri Codex’e iletilir. Hesap kullanım limitleri geçerlidir.

**Konuya özel 3B** için Stüdyo seçsin veya Teknik şema ile konuna “3B” ekle. İstemci önce ortak modelin eklemlerini ve sayısal sınırlarını kontrol eder. Her çekim için hareketli bir yüzey ve gerekirse bir karşılaştırma noktası belirlenir. Blender görüş açılarını ölçer ve beş kare hazırlar. Görsel denetimden geçmiş model, sesle eşleşen tam çekimler için kullanılır. Denetim başarısız olduğunda 2B çekime geçilmez. [Yöntem, araştırma ve testler](docs/3d-direction.md).

Aşağıdaki tek çağrı seçeneği, yerel üretimde sadece ilk planı Codex’e hazırlatmak içindir.

**Codex ile planla** yalnızca masaüstünde açıkça seçilen, dosyasız bir konu için çalışır. Cihazdaki Codex CLI oturumu kullanılır. İstek konu, süre, dil, tür, tarz ve sabit yönetmen kurallarını içerir. İstemci çalışma klasörünü ayırır, komut araçlarını kapatır, yapılandırılmış yanıtı doğrular ve yerel sıraya ekler. Olağan proje eşitlemesi ayrıca devam eder. İstemci kendi başına tekrar Codex çağrısı yapmaz. Planlama için hesap limitleri geçerlidir. Kontroller ve sahne düzenleme Ollama ile yapılır. [Planlama kuralları](cuetocut/engine/assets/cuetocut-director/SKILL.md).

**Üretim hazırlığı → Remotion** ile 0.2.122’den itibaren [yerel Remotion projesini](docs/remotion.md) kurabilir veya bağlayabilirsin. Etkinse hareketli teknik çizimler ve ölçü grafikleri önce bu projede üretilir.

**Üretim hazırlığı → Grafikler** isteğe bağlı HyperFrames 0.10.42 desteğini açar. Node.js 22.19+ ile npm ve Chrome veya Edge gerekir. Kurulum sürümleri ve dosya bütünlükleri sabitlenmiştir. Teknik çizim için yalnızca doğrulanmış geometriler ve yazılar yerel şablona verilir. Her iki grafik paketi de kapalıyken standart çizim motoru kullanılır. HyperFrames açıkken süre, boyut veya hareket kontrolü başarısız olursa ilgili sahne bildirilir. Hazırlık ekranından kapatmak kurulu paketi silmez.

**Windows 0.2.123 yerel önizlemesi** · **Üretim hazırlığı → Grafikler** içinde **Kur veya aç** ile standart kurulumu etkinleştir. Önceden kurulu bir CueToCut HyperFrames klasörü varsa **Klasörü bağla…** ile `package.json`, `package-lock.json` ve `node_modules` içeren kök klasörü seç. Yalnızca güvendiğin bir kurulumu seç. İstemci paket tanımlarını ve temel bağımlılıkların sürümlerini karşılaştırır. Bağlanan klasöre paket eklemez. Mevcut `three-r180` dosyaları doğrulanırsa Three.js de kullanılabilir. **Kapat** bağlantıyı kaldırır ve dosyaları korur.

**Deneme çekimi yap** etkin araçları bilgisayarda sırayla sınar. HyperFrames ve Remotion ayrı hareketli ölçü grafikleri üretir. HTML, WebGL 2 ve Three.js için kısa hareketler, Blender için üç karelik bir sarkaç çekimi işlenir. Biri başarısız olduğunda diğerinin sonucunu kullanmaz. Python, FFmpeg ve FFprobe gerekir. Bulut hesabı kotası veya ses modeli kullanılmaz. Bu işlem yeni proje oluşturmaz ve başlangıçta kendiliğinden çalışmaz. **Denemeyi durdur** ile iptal edebilirsin. Üretim bileşenleri ve ses hazırlığı ayrıca denetlenir.

**Otomatik yönetmen.** Hybrid ile yeni bir Bilgilendirici proje aç. Stüdyo seçsin veya Teknik şema ile örneğin “Bir yığında neden son giren ilk çıkar? İki renkli halkayla göster ve yazılımla ilişkisini anlat.” yaz. Stüdyo kaynakları ve cihazdaki araçları değerlendirir. Teknik adını yazman gerekmez. Yönetmen bir sahne için gerçek görüntü, şema, web animasyonu veya uygun 3B tekniği seçebilir. Birden fazla yöntem kullanmak zorunlu değildir.

**Numaralı anlatımlar.** Beş maddelik bir video için 30 saniye ve Stüdyo seçsin ile “Motosikletle grup sürüşünde dikkat edilmesi gereken 5 şey” yazman yeterli. Yönetmen kısa bir açılış ve her madde için bir çekim planlar. Desteklenen Türkçe ve İngilizce liste ifadelerinde madde sayısı çekim sayısına sığdığında numaralar, kısa başlıklar ve ilerleme çizgisi videoya eklenir. Ayrı SRT dosyası yalnızca konuşmayı içerir. [Otomatik denetim ve yerel inceleme](docs/video-direction.md#konudan-yayına)

**Three.js.** Standart kurulumu açmak Three.js 0.180.0 desteğini de ekler. Önceki standart kurulumda eksikse aynı menüde **Three.js ekle** düğmesini kullan. Resmî npm arşivinden yaklaşık 8 MB indirilir. Üretim diskinde kütüphane ve lisans yaklaşık 2 MB tutar. Varsayılan masaüstü paketinde kütüphane yoktur. Üretim öncesi tarayıcıda WebGL 2 denemesi başarısız olursa yönetmen kalan teknikleri kullanır. Açıkça Three.js istediğinde destek yoksa sebebi gösterilir. [Görüntü ve hareket sınırları](docs/video-direction.md#karma-çekimler-ve-web-animasyonu)

**Sahne kodu** · Yerel stüdyoda Hybrid ile yeni bir bilgilendirici video başlat ve **Stüdyo seçsin** seçeneğini kullan. Grafikler ve WebGL 2 hazırsa Codex, Claude veya Gemini sahne için GLSL yazabilir. Three.js etkinse özel 3B geometri ve kamera hareketi için sınırlı JavaScript de yazabilir. Mevcut Node, Acorn ve tarayıcı kullanılır. Ek bir model gerekmez.

**Sahneye özel animasyonlar.** Grafikler açıkken yeni, dosyasız bir Bilgilendirici proje başlat. Stüdyo seçsin veya Teknik şema ile 15, 30, 45 veya 60 saniye seç. Konuda “HTML animasyonu” yazarsan en az bir sahne bu yöntemle hazırlanır. Bağlı sağlayıcı sahnenin HTML, CSS ve sınırlı JavaScript kodunu üretir. Geçerli sağlayıcılar Codex, Claude ve Gemini’dir. Chrome veya Edge bilgisayarında kareleri oluşturur. İstemci bu iş için FLUX, Wan veya yeni bir tarayıcı indirmez.

**Karma 3B çekimler.** Blender kuruluysa Hybrid → Codex ile “İki dişlinin hareketini 3B göster, sonra dönüşlerini HTML animasyonuyla karşılaştır” yaz. Uygun Cloud Codex Hybrid işlerinde seçimi işi alan bilgisayarda yap. Yalnızca “3B” dediğinde tüm çekimlerde özgün 3B koşulu korunur. Animasyon gerekli gerçek görüntünün yerine geçemez. [Çalışma biçimi ve sınırlamalar](docs/video-direction.md#karma-çekimler-ve-web-animasyonu)

Gerçek grafik entegrasyon testi için `CUETOCUT_TEST_HYPERFRAMES` değerini kurulu çalışma dizinine ayarla ve `python -B -m unittest tests.test_hyperframes tests.test_web_scene` çalıştır. Three.js kuruluysa ayrıca `CUETOCUT_TEST_THREE=1` ayarla ve `python -B -m unittest tests.test_auto_direction tests.test_code_scene` ile gerçek WebGL 2 denemesini çalıştır. Bu testler geçici bir ölçü grafiği, kısa bir SVG animasyonu ve özel GLSL ile Three.js programları işler. Model çağrısı yapmaz.

Kurulum dosyası masaüstü istemcisini ve üretim motoru kaynaklarını taşır. Windows’ta **Üretim hazırlığı** ekranını aç. **Bileşenleri kur**, `requirements-engine.txt` paketleri için ayrı bir Python ortamı hazırlar. Bu ekranda video araçlarını ve depolamayı denetleyebilir, gereken modelleri indirebilirsin. Yerel dosyalar ve iş durumları cihazda saklanır. PostgreSQL Cloud’da çalışır.

0.2.124 ile **Üretim bileşenleri** satırındaki **Temel kurulum (ses paketleri hariç)** seçeneği yalnızca `requirements-core.txt` listesini kurar. Kayıtlı anlatım, desteklenen Windows İngilizce sesi veya zaten yapılandırılmış ayrı VoxCPM2 servisi için kullanabilirsin. Her seçenek kendi ses kaynağını ve ilgili işin diğer hazırlıklarını gerektirir. Varsayılan Türkçe EMA için **Bileşenleri kur** ile aynı ortamı tamamla, ardından Türkçe ses modelini hazırla. Temel kurulum mevcut paketleri kaldırmaz.

Yeni otomatik yönetilen bilgi videolarında sahnenin görsel amacı, cihaz desteği ve zorunlu kaynaklar birlikte değerlendirilir. `direction.json` çekim listesinde `visual_need` amacı, `route` tekniği, varsa `routing` değişiklik gerekçesini gösterir. Türkçe VoxCPM2 tam servisinde konuşma denemeleri sözcükler, sayılar, ses benzerliği, vurgu, duraklama ve tempoya göre karşılaştırılır. Bu ölçümler insan dinleme testinin yerini tutmaz.

Yeni kurgunun sahne kaydındaki `edit` alanı geçişin kare sayısını, varsa müzik vurgusunu ve [Remotion katmanını](docs/remotion.md) gösterir. Konuşma sırasında müzik seviyesi azalır. Altyazı bölümleri okuma hızının izin verdiği yerlerde cümle sınırlarını izler. Mevcut kurguların düzenleme sürümü revizyonlarda korunur.

1. **Üretim hazırlığı → Python’u kur**, Python 3.14 x64’ü yaklaşık 24 MB indirir ve doğrulayıp CueToCut profiline açar. Uygun Python zaten kuruluysa **Yeniden denetle** onu bulur. Python hazır olunca **Bileşenleri kur** seçeneğiyle devam et. **Video araçları → Video araçlarını kur** ile FFmpeg ve FFprobe’u CueToCut içinden indir. CueToCut, Gyan’ın Windows paketini kayıtlı SHA-256 değeriyle doğrular ve kendi klasöründe kullanır. İlk indirme yaklaşık 105 MB. Kurulum için yaklaşık 351 MB boş alan gerekir. İndirme kesilirse aynı üretim diskinde **Video araçlarını kur** ile devam edebilirsin. Mevcut bir kurulumun varsa **Video araçlarının klasörünü seç** ile paketi ya da `bin` klasörünü göster. [Astral Python paketi](https://github.com/astral-sh/python-build-standalone/releases/tag/20261201) · [FFmpeg Windows paketi](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) · [FFmpeg kaynak kodu](https://github.com/FFmpeg/FFmpeg/tree/74e4393595)
2. Ollama’yı aç. **Konu ve senaryo → Yazım modelini indir** varsayılan `qwen3.5:4b` modelini Ollama üzerinden indirir. **İndirmeyi durdur** ile CueToCut’un isteğini kapatabilir ve daha sonra aynı adımdan yeniden başlatabilirsin. Tamamlanınca CueToCut, modelin Ollama’nın listesinde göründüğünü kontrol eder. [Ollama Windows kurulumu](https://docs.ollama.com/windows) · [Qwen 3.5 4B](https://ollama.com/library/qwen3.5:4b)
3. İzinli çekim ve yerel çizimlerle başlamak için masaüstünde **Bilgilendirici** türünü ve **Stüdyo seçsin**, **Teknik şema** veya **Belgesel** tarzını seç. Görsel modelleri hazır olmasa da konu, ses ve kurgu araçları hazırsa dosya eklemeden ilerleyebilirsin. İstenen gerçek çekim veya ölçü doğrulanamazsa sahne bekler.
4. Yeni görsel ve video üretmek için ComfyUI’ı aç. **Üretim hazırlığı → Yeni görüntü** bölümünde **Cihaza göre** önerisini incele. **Görsel** (FLUX, yaklaşık 12,45 GB), **Hareket** (Wan, yaklaşık 18,14 GB) veya **İkisi birlikte** seçenekleriyle kurulumu aşamalı yapabilirsin. Yeni görselden hareketli çekim üretmek için iki paketi de tamamla. **Görsel ve hareket → Görsel modellerini indir** ile klasörü ve kalan indirmeyi kontrol et. Kesilen indirmeyi aynı klasörden sürdür. İstemci indirilen dosyaları SHA-256 ile doğrular ve ComfyUI’nin onları gördüğünü kontrol eder. [ComfyUI kurulumu](https://docs.comfy.org/installation/desktop/overview) · [FLUX.2 Klein 4B](https://docs.comfy.org/tutorials/flux/flux-2-klein#flux2-klein-4b-model-downloads) · [Wan 2.2 TI2V 5B](https://docs.comfy.org/tutorials/video/wan/wan2_2#2-manually-download-models)
5. **Türkçe anlatım → Türkçe ses modelini indir** EMA Lightning’in dosyalarını yerel önbelleğe hazırlar. [EMA Lightning](https://huggingface.co/canberkkkkkk/ema-lightning)
6. **İngilizce anlatım → Windows konuşma ayarlarını aç** ile gerekirse bir İngilizce ses ekle. CueToCut kurulu İngilizce sesi yerelde kullanır. Üretim sırası her dil için bilgisayarın ilgili hazırlığını kontrol eder. [Windows konuşma ayarları](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings#time-and-language)

CueToCut, model indirmesini önermeden önce ComfyUI sürümünün görsel ve hareket iş akışlarını desteklediğini kontrol eder. **ComfyUI güncelleme kılavuzu** görünüyorsa ComfyUI’ı güncelle, yeniden aç ve **Yeniden denetle**. Fikir modeli hazırsa fikir işleri bu sırada devam edebilir. [ComfyUI güncelleme kılavuzu](https://docs.comfy.org/installation/update_comfyui)

Windows hazırlık denetimi, çalışan tek Comfy Desktop kurulumu başka bir yerel port seçtiğinde uygulamanın bağlantı kaydını kullanır. Kayıtta doğrulanan tek bağlantı bulunamazsa 8188 ve 8000 denenir. Üretim, hazırlıkta bulunan bağlantıyı kullanır. Özel kurulumlarda `STUDIO_COMFY_URL` veya `COMFY_PORT` ayarı önceliklidir. [Comfy Desktop bağlantı kaydı](https://github.com/Comfy-Org/comfy-mcp/issues/281) · [ComfyUI bağlantı ayarları](https://github.com/Comfy-Org/ComfyUI/blob/master/comfy/cli_args.py)

**Görsel ve hareket** ayrıntısında ComfyUI’nin seçtiği ekran kartını ve bildirilen boş belleği görebilirsin. ComfyUI işlemci modunda çalışıyorsa Windows video işlerini bekletir. ComfyUI’ı ekran kartıyla yeniden açıp **Yeniden denetle** seçeneğini kullan. [ComfyUI Windows kurulumu](https://docs.comfy.org/installation/desktop/overview)

| ComfyUI klasörü | Dosyalar |
| --- | --- |
| `models/diffusion_models` | `flux-2-klein-4b-fp8.safetensors`, `wan2.2_ti2v_5B_fp16.safetensors` |
| `models/text_encoders` | `qwen_3_4b.safetensors`, `umt5_xxl_fp8_e4m3fn_scaled.safetensors` |
| `models/vae` | `flux2-vae.safetensors`, `wan2.2_vae.safetensors` |

`CUETOCUT_ENGINE_PYTHON` kurulmuş üretim ortamının Python çalıştırılabilir dosyasını seçer. Ollama ve ComfyUI adresleri varsayılan olarak `127.0.0.1:11434` ve `127.0.0.1:8188`. Özel kurulumlar `STUDIO_OLLAMA_URL` ve `STUDIO_COMFY_URL` kullanabilir. İstemci reposu kökünde `python -m production_runner --check` model ve araç hazırlığını kontrol eder. Cloud paneli bu sonucu cihazın yanında gösterir.

Bağlantı kesildiğinde çalışan işin sonucu cihazda kalır. Bağlantı dönünce Cloud’un aynı cihaza atadığı etkin işte kayıtlı sonuç varsa gönderilir. Sonucun gönderilmesi yerel model servisleri kapalıyken de çalışır. Yeni üretim işleri cihazın hazır olmasını bekler.

**Bu bilgisayar → Çalışma ayarları** üzerinden otomatik üretim, bilgisayar boşta olduğunda üretim veya yalnızca izleme seçebilirsin. Seçim yeniden açılışta korunur. Boşta üretimde Windows oturumunda klavye ve fare beş dakika kullanılmadığında yeni işler başlayabilir. Başlamış işler tamamlanır. Her üretim biçiminde yeni işe başlamadan önce boş disk alanı ve kullanılabilir bellek denetlenir. Her iki denetimin varsayılan boş alan eşiği 1 GiB. Disk eşiğini `STUDIO_DISK_RESERVE_MIB` ayarlar. Kaynak açılınca sıra kendiliğinden ilerler. [Windows oturum etkinliği](https://learn.microsoft.com/en-us/windows/desktop/api/winuser/nf-winuser-getlastinputinfo) · [Windows bellek ölçümü](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/ns-sysinfoapi-memorystatusex)

Windows kurulum paketinde **Windows’ta oturum açınca başlat** seçeneği ilk kurulumda kapalıdır. Açtığında CueToCut Windows oturumunda simge durumunda başlar ve kaydedilen çalışma biçimini kullanır. Başlat menüsünden tekrar açtığında mevcut pencere geri gelir. Programı kaldırdığında kurulu kopyanın başlangıç kaydı da kaldırılır. [Windows başlangıç kaydı](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys)

Cloud’daki **Üretim sırası** ekranından çalışan işi duraklatabilirsin. İstemci isteği Cloud’a sonraki güncellemesinde alır, tamamlanmış aşamaları saklar ve **Devam et** komutunda aynı işi açar. Windows 0.2.4, Cloud’da duraklatılan süreyi üretim süresine saymaz.

## Yerel stüdyo

Windows’ta **Yerel stüdyo** ekranından 15, 30, 45 veya 60 saniyelik bir hikâye başlatabilirsin. İlk eşlemeden sonra Windows açıkken Cloud’daki kanallar bilgisayara kaydedilir. Bir kanal, konu ve süre seç. İstersen bilgisayarındaki bir JPG, PNG, WebP veya MP4’ü projeye ekle. Seçilen dosya işin yeniden başlatılabilmesi için proje klasörüne kopyalanır.

Model hazırlığı tamamlandığında iş bilgisayarda çalışır. **Yerel işler** listesindeki hazır klibi cihazda açabilirsin. Bağlantı dönünce proje, ilerleme ve sürüm bilgileri aynı kimlikle Cloud’a geçer. Medya cihazda kalır ve Cloud’da yalnızca oynatma sırasında istenir. İnternet üzerinden kaynak doğrulayan teknik anlatımları Cloud panelinden başlatabilirsin.

## Üretim klasörünü taşıma

**Depolama → Klasörü taşı**, cihaz boşta olduğunda üretim klasöründeki projeleri, iş sırasını ve yerel araçları seçilen konuma taşır. Yazma ve izleme aktarım sırasında durur. CueToCut dosyaları doğrular, klip bağlantılarını günceller ve eski kopyada temizlik yapar. Boş alan yetersizse veya kopya doğrulanamazsa eski klasör korunur. Tamamlanmış kopyanın son geçişi kesintiye uğrarsa uygulama yeniden açıldığında doğrulama yapılır. Önceki kopya bu durumda kullanıcının denetiminde kalır.

## Proje arşivi

Windows uygulamasında **Bu bilgisayar → Depolama → Proje arşivi** yolunu aç. rclone ile önceden bağladığın Google Drive hesabını, projeyi ve arşiv klasörünü seç. rclone Windows PATH’inde olmalı. Arşiv, bu bilgisayarda bulunan sürümleri, kaynak dosyalarını ve Cloud’daki yorumları içerir. Uygulama aktarımın sonunda uzak dosyayı baştan sona doğrular ve doğrulama kaydını bu bilgisayara yazar.

Proje klasörü artık bu bilgisayarda bulunmuyorsa **Geri yükle** ile doğrulanmış kopyayı aynı eşlenmiş bilgisayara alabilirsin. Arşivleme sırasında yerel dosyalar korunur. Windows 0.2.28, doğrulanan arşivin hangi sürümleri kapsadığını Cloud’a eşitler. 0.2.27 ile alınan bir yedeği panelde görmek için aynı projeyi ve hedefi seçip **Arşivle** ile yeniden doğrula. [Google Drive bağlantısını hazırlama](https://rclone.org/drive/#configuration)

Windows 0.2.29 ile Cloud’da projeyi açıp **Geri yükle** düğmesini kullanabilirsin. İstek yedeği oluşturan bilgisayar bağlanınca işlenir. Panelde sonucu ve gerekirse yeniden denemek için gereken adımı görürsün.

Windows 0.2.30’da **Arşivle ve yer aç**, seçtiğin tamamlanmış projenin çalışma dosyalarını da yedekler. Uzak kopya doğrulanınca ve Cloud arşiv kaydını kabul edince yerel kopya kaldırılır. Proje panelde **Arşivde** görünür ve **Geri yükle** ile yedeği aldığın bilgisayarda yeniden açılır.

Windows 0.2.31’de aynı çalışma alanına bağlı başka bir bilgisayarı da seçebilirsin. Yeni bilgisayarda CueToCut’u aç ve aynı Google Drive hesabını bağla. Birden fazla Drive hesabı bağlıysa veya arşivi farklı bir klasöre aldıysan **Proje arşivi** ekranında hesabı ve klasörü seçip **Arşiv konumunu kaydet**. Cloud’da projeyi aç, bilgisayarı seç ve **Geri yükle** düğmesine bas. Geri yükleme tamamlanınca mevcut sürümler yeni bilgisayardan izlenebilir.

Windows 0.2.32’de Cloud’da Drive bağlantısı açıksa **Proje arşivi → Google Drive’ı bağla** ile tarayıcıda Google hesabına izin verebilirsin. CueToCut’un arşiv erişimi, uygulamanın oluşturduğu dosyalarla sınırlıdır. Yeni bilgisayarda aynı Google hesabını kullan. Önceki rclone bağlantınla alınmış yedekler için o bağlantıyı seçebilirsin. **Bu bilgisayardan ayır** bağlantıyı cihazdan kaldırır ve Drive’daki yedekler saklanır. [Google hesabındaki bağlantıları yönet](https://myaccount.google.com/connections)

Geliştirme sürümünde Cloud’daki **Otomatik arşiv** ayarı proje bazında açılır. Son sürümü yayın için seçtiğinde veya paylaşımını kaydettiğinde, bağlı Windows bilgisayarı Drive yedeğini alır. Birden fazla bağlantı kullanıyorsan önce Windows’ta **Arşiv konumunu kaydet**. **Drive’a yedekle ve yer aç** yerel kopyayı doğrulanmış yedekten sonra kaldırır. Projeyi geri yüklediğinde aynı sürüm bilgisayarda kalır.

## Windows kurulum paketi

**Sürüm ve güncelleme** ekranı, kullandığın sürümü ve GitHub’da yayımlanan uygun Windows önizlemesinin notlarını gösterir. Kurulum sihirbazı, uygulama veya değiştireceği bir dosya kullanımdayken mevcut sürümü koruyup durur. Çalışan iş bitince uygulamayı kapat ve kurulum paketini başlat. Taşınabilir sürüm kullanıyorsan yeni ZIP’i ayrı bir klasöre çıkar. [Windows sürümleri](https://github.com/BaydoganMirac/cuetocut/releases) · [Değişiklik günlüğü](CHANGELOG.md)

64 bit Windows ve 64 bit Python 3.14 ile PowerShell'de çalıştır. NSIS 3.13 derleyicisinin `makensis.exe` yolunu ver.

```powershell
python -m pip install -r requirements-build.txt
./build-windows.ps1 -Version 0.2.0 -Both -MakeNsis 'C:\Tools\NSIS\makensis.exe'
./installer/test-install.ps1 -Installer ./dist/CueToCut-Setup-0.2.0-x64.exe
```

Kurulum paketi, taşınabilir ZIP ve SHA-256 doğrulama dosyaları `dist/` altında oluşur. İki paket aynı Windows uygulama derlemesinden üretilir. Varsayılan derleme çalışma dizini `%LOCALAPPDATA%\CueToCutBuild\windows-x64` yoludur. Başka bir disk kullanmak için `CUETOCUT_BUILD_DIRECTORY` veya `-WorkDirectory` ile tek bir dizin seç. Özel çalışma dizini seçildiğinde paketler varsayılan olarak onun `artifacts` klasörüne gider. Betik derleme, paket ve sistem geçici dosyaları için kullanılabilir alanı başlamadan kontrol eder.

Kurulum kullanıcı hesabına yapılır ve Başlat menüsüne CueToCut kısayolu ekler. Sınama için mevcut CueToCut kurulumu bulunmayan bir Windows hesabı kullan. Eski bir kurulumdan geçişi sınamak için test betiğine `-PreviousInstaller` ile önceki EXE’yi ver. `-ExpectedBundle`, yeni kurulumdaki dosyaları derleme çıktısıyla karşılaştırır.

`-VerifyRetiredRuntime` seçeneği, yayımlanmış 0.2.75 paketiyle yükseltme ve geri dönüş yaparak eski çalışma zamanı dosyalarının temizlendiğini ve içeriği farklı aynı adlı dosyanın korunduğunu sınar.

Yayımlanmış bir ZIP’e kurulum paketi eklerken ZIP’in SHA-256 özetini doğrula ve arşivi çıkar. `installer/build-setup.ps1` içindeki `-Bundle` seçeneğine çıkarılan `CueToCut` klasörünü, `-Icon` seçeneğine `installer/create-icon.py` ile oluşturulan simgeyi ver. Özel kurulum sınamasında aynı klasörü `installer/test-install.ps1 -ExpectedBundle` ile vererek kurulan dosyaları ZIP içeriğiyle karşılaştır.

Windows testlerini yerelde çalıştır. Medya sınamaları için `ffmpeg` ve `ffprobe` komutlarının `PATH` üzerinde olduğundan emin ol. `python -X utf8 -B -m unittest discover -s . -v` istemci test takımını çalıştırır.

Windows’taki görsel tarz galerisi, `frontend/assets/styles` dizinindeki aynı sahnenin 136 × 102 piksel PNG örneklerini `style-previews` dizininden açar. Bir örnek değişirse aynı ada sahip PNG’yi de güncelle.

Yalnızca taşınabilir ZIP için `-Portable` kullan. İki paket yerelde derlenip sınandıktan sonra `v<version>-preview` biçiminde açıklamalı bir etiket ekle. GitHub Releases’ta bu etikete bağlı önizlemeyi oluşturup EXE, ZIP ve iki SHA-256 dosyasını yükle. Genel dağıtım için Windows imzası ayrıca gerekir.

## Anlatım ve sahne becerileri

Kurulum ve taşınabilir paket aynı [beceri dosyalarını](cuetocut/engine/assets/skills/SOURCES.md) içerir. Uygulama yalnız kendi paketinde tanımlanan dosyaları okur. GitHub’dan yönerge indirmez, kullanıcının genel beceri dizinine dosya yazmaz. Konu planı, kaynaklarla yeniden yazım ve Blender yönetimi ilgili yönergeleri kullanır. Bu yönergeler görsel üretim API’sini veya bir ses servisini etkinleştirmez.

Konu üzerinden yazılan metni üretim için seçilmiş model, yalnızca konu, dil, tür ve sıralı cümlelerle yeniden okur. Düzenlenmiş metin tekrar incelenir. Değişmemiş metin için aynı işe ait onay yeniden kullanılabilir. Kullanıcının sağladığı metin, ses ve revizyon bu aşamaya girmez. Cloud’a bağlı bir bilgisayar bu desteği etkin Hybrid dilleriyle birlikte bildirir. Çevrimdışı veya eski cihazların durumu yeni işlere taşınmaz.
