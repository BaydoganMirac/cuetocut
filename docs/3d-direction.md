# 3B çekimlerde hareketi görünür kılmak

## Codex Hybrid ile mekanik çekimler

Blender isteyen Codex Hybrid işlerinde modelden yüksek düşünme düzeyi istenir. Bu seçim ilk metin ve görsel denetim dahil üretim süresini ve Codex kullanımını artırabilir.

Windows'ta Blender'ı seçip Codex Hybrid'i etkinleştir. Cloud'da **Yeni video → Bilgilendirici → Tam 3D** seç. Konu alanına örneğin “How does a turbo use exhaust to compress fresh air?” yaz. Teknik kaynaklar doğrulandıktan sonra yönetmen, motosiklet, turbo, tek silindir ve V motor için hazırlanmış 15 çekim arasından konuya uyanları seçebilir. Model, planı ve kamera değerlerini verir. Blender yalnızca uygulamanın yerleşik kodunu çalıştırır.

Her çekimden yedi deneme karesi alınır. Tek bir kamera sorunu saptandığında beş açı karşılaştırılabilir. Seçimden sonra tüm sahneler tekrar incelenir. Hazır mekanizmalar anlatıma uymuyorsa yönetmen özgün geometri tasarlar. Bu yolda 100 parçaya ve 20 sabit dekor öğesine kadar kullanılabilir. Denetimden geçen hazır mekanik çekimler 1080 × 1920 ve saniyede 24 kare olarak hazırlanır. Görüntü denetimi sosyal paylaşım izni vermez.

## İsteğe bağlı yerel kanal ayarları

Windows'ta yalnızca bu bilgisayardaki Codex Hybrid işleri için `%LOCALAPPDATA%\CueToCut\channel-studio\<kanal UUID>\profile.json` dosyası oluşturabilirsin. Dosya UTF-8 olmalı. Her alan isteğe bağlıdır.

```json
{
  "playful": true,
  "english_voice": "am_puck",
  "wordmark_sha256": "<wordmark.png dosyasının küçük harflerle SHA-256 değeri>"
}
```

- `playful` açıldığında yeni metinlerde kişisel bir an, duygu değişimi ve konuyla bağlantılı bir espri aranır. Güvenlik konularında ciddi bir anlatım kullanılabilir.
- Logoyu aynı klasöre `wordmark.png` olarak koy. Saydam RGBA PNG en çok 4 MiB olmalı ve her kenarı 4096 pikseli geçmemeli. Dosya eksik ya da özeti farklıysa üretim durur. PowerShell'de logo klasöründe `(Get-FileHash .\wordmark.png -Algorithm SHA256).Hash.ToLowerInvariant()` ile özeti alabilirsin. Logo istemiyorsan ilgili alanı kaldır.
- İngilizce ses için mevcut motorun Python ortamına `kokoro-onnx==0.4.7` kur. [Model dosyalarını](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0) `kokoro-v1.0.onnx` ve `voices-v1.0.bin` adlarıyla `%LOCALAPPDATA%\CueToCut\models\kokoro-v1.0` dizinine yerleştir. Motor iki dosyanın özetini doğrular. `am_puck`, `am_fenrir`, `af_heart` veya `bf_emma` seçilebilir. Ses tercihini kaldırırsan normal ses ayarları geçerli olur. Kurulum paketi bu modelleri ve kanal dosyalarını içermez.

Profil dosyasını kaldırmak yerel tercihleri devre dışı bırakır. Önceki videolar değişmez.

## Neyi değiştirdik?

Aynı anlatımdaki farklı çekimler ortak bir 3B model kullanır. Denetçinin tekrarlayan itirazları üç noktada toplanıyordu. Hareket başka bir parçanın arkasında kalabiliyor, bakış açısı yönü belirsizleştirebiliyor ve bir işaret gösterdiği parçadan ayrılabiliyordu. Tek seferde model, hareket ve kamerayı yazdırmak küçük bir hatada doğru kısımları da riske atıyordu.

| Aşama | Karar | Denetim ve düzeltme |
| --- | --- | --- |
| [Model](../cuetocut/engine/assets/skills/cuetocut-rig/SKILL.md) | Her parçanın bağlı olduğu gövde, eksen, malzeme ve boyutlar belirlenir. | Bağlantılar geriye doğru çözülebilmeli. Geçersiz parça satırları tek tek değiştirilebilir. Model çıktısı çalıştırılabilir kod içeremez. |
| [Hareket ve kamera](../cuetocut/engine/assets/skills/cuetocut-blocking/SKILL.md) | Anlatılan değişim, hareketli yüzey ve gerektiğinde karşılaştırma noktası seçilir. | Yüzey ya da üst parçası gerçekten hareket etmeli. Kamera düzeltmesi hareket verisini değiştiremez. |
| [Görüntü denetimi](../cuetocut/engine/assets/skills/cuetocut-screening/SKILL.md) | İlk, dörtte bir, orta, dörtte üç ve son karede anlatılan olay izlenir. | Denetçi sahne numaralarını ve kusurun türünü döndürür. Ortak model değişince tüm çekimler yeniden incelenir. |

## Araştırmadan uygulamaya

- [BlenderAlchemy](https://www.ecva.net/papers/eccv_2024/papers_ECCV/papers/12578.pdf) bir düzenlemeyi ürettiği görüntü üzerinden değerlendirmeyi inceliyor. CueToCut sabit bir Blender betiğiyle sınırlı bir veri biçimi kullanır. Değişikliğin sonucu önizlemede incelenir. Yarım kalan model ve çekimler ayrı tutulur. Görsel denetimden geçen tasarım sonraki aşamaya açılır.
- [Çoklu hedeflerde kamera kontrolü araştırması](https://diglib.eg.org/items/e284e6e2-e5e2-4629-ab4d-3c2794f3fb70) birden fazla bakış noktasında görünürlüğü değerlendirmeyi ele alıyor. CueToCut kendi basitleştirilmiş yönteminde Blender’ın [kamera izdüşümünü](https://docs.blender.org/api/main/bpy_extras.object_utils.html) ve [sahneye ışın gönderme işlevini](https://docs.blender.org/api/4.5/bpy.types.Scene.html) kullanıyor. Delikli parçalarda merkez boş kalabildiği için yüzeyler örnekleniyor.
- [T2V-CompBench](https://openaccess.thecvf.com/content/CVPR2025/papers/Sun_T2V-CompBench_A_Comprehensive_Benchmark_for_Compositional_Text-to-video_Generation_CVPR_2025_paper.pdf) nesnenin kimliği, hareket yönü ve nesneler arası etkileşimi ayrı ölçüyor. Bu ayrımdan hareketle görünürlük puanı tek başına onay vermiyor. Görüntü ile anlatım ayrıca karşılaştırılıyor.
- [LottieFiles Motion Design](https://github.com/LottieFiles/motion-design-skill) içindeki zamanlama ve sıralama yaklaşımı çekim planında kullanılıyor. [HyperFrames](https://github.com/openai/plugins/tree/main/plugins/hyperframes) HTML tabanlı görüntüler için, [Remotion becerileri](https://www.remotion.dev/docs/agents/skills) kendi üretim ortamı için yararlı. Blender geometrisinin hangi kısmı görünür sorusunu sahne içinden ölçebildiğimiz için bu düzeltme ek bir çizim motoru kurmuyor.

## Ölçümün kapsamı

Kamera yolunun tamamı için önerilen açı dahil en fazla 12 seçenek taranır. Beş kontrol anına ek olarak en fazla dört ara anahtar anı örneklenir. Hedef başına en çok 24 yüz merkezine bakılır. Dikey kadrajın altındaki boşluk, ekrandaki boyut ve önüne giren parçalar hesaba katılır. En zayıf an ağırlıklıdır. Aday, belirgin bir göreli hareketi tersine çeviriyorsa veya kaybettiriyorsa elenir. Görüşü yeterli ilk kamera korunur.

Eşikler projeye özgü sezgisel değerlerdir. Puanlar görünür alan yüzdesi veya fizik doğruluğu olasılığı anlamına gelmez. Örnekler arasındaki çok kısa bir temas, dönel simetri ve eksen etrafındaki saf dönüş ayrıca görsel inceleme gerektirir. Beş karede de hedefler birlikte okunamıyorsa otomatik onay engellenir. Bu kontroller fizik simülasyonu veya yayın onayı sağlamaz.

## Yerel doğrulama

Blender ve FFmpeg kurulu ortamda `CUETOCUT_TEST_BLENDER=1` ile `python -B -m unittest discover -s tests -p test_construction.py` çalıştır. İsteğe bağlı olarak `CUETOCUT_BLENDER` ile çalıştırılabilir dosya konumunu belirt. Testler engelli görüş, açık halka, kapalı kutu, hareket yönü, hatalı eklem, onaydan önce kesinti ve seçici düzeltmeyi kapsar. Bu test için çevrimiçi model gerekmez.

Kapsam yeni, kaynağa dayalı Codex Hybrid bilgi videolarında konuya göre kurulan 3B çekimlerdir. Cihazdaki beceriler diğer uygulamaların ayarlarından bağımsızdır. Gerçek çekim gerektiren işlerde 3B ikame yapılmaz.

### 18 Aralık 2026 · Önizleme denemeleri

GPT-6.3 Astra ve Blender ile kısa, sentetik hareket tariflerinden başlandı. İlk üç örnekte ikişer, son örnekte dört çekim hazırlandı. Her çekim için beş kare görsel denetimden geçti. Model geometrisi, kameralar ve hareketler el ile düzenlenmedi.

| Hareket | Parça | Otomatik değişen açı | Modelden görsel denetime kadar süre |
| --- | ---: | ---: | ---: |
| Menteşeli kutunun açılması | 39 | 1 | 100 sn |
| Uyduda panelin açılması ve dönmesi | 60 | 1 | 212 sn |
| Kapı sürgüsünün kilitlenmesi ve açılması | 44 | 0 | 118 sn |
| Robot kolunun küpü alması, taşıması ve bırakması | 47 | 0 | 226 sn |

Uydu denemesindeki süre ikinci bir model isteğini içeriyor. Bu denemeden sonra parçalar için biçim denetimi daraltıldı ve hatalı bağlantının tek satırda onarımı ayrıca sınandı. Son kamera kodu aynı altı çekimi yeniden değerlendirdi ve ek bir açı değişikliği yapmadı.

Robot kolu son düzenlemelerden sonra sıfırdan üretildi. Ek bir hesapla dört çekimin her birinde eşit aralıklı 97 konumda, parmakların ve küpün dünya koordinatları karşılaştırıldı. Üç kesim noktasında başlangıç ve bitiş konumları eşleşti. Küpün havada olduğu 187 örnekte parmakların küp yüzeyine normal uzaklığında en fazla yaklaşık 0,1 mm sapma, yüzey boyunca yaklaşık 4,6 mm kayma ölçüldü. Bu örneğe ait ölçüm, her model için fiziksel temas garantisi vermez.

Bu küçük örneklemde bağımsız hareket tarifleri kullanıldı. Konu araştırması, metin, seslendirme, tam çözünürlükte video ve Cloud teslim süresi ölçülmedi. Bu sonuçlardan genel bir başarı oranı çıkarılamaz.
