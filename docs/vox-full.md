# Yerel VoxCPM2 servisi

Windows 0.2.121 önizlemesinde Türkçe anlatım için denendi. [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2) tam BF16 ağırlıkları, [Whisper small](https://huggingface.co/Systran/faster-whisper-small) ve [WeSpeaker](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM) kullanılır. Masaüstü kurulumu modelleri ve CUDA kitaplıklarını içermez. Yerel metin okuma, ses eşleştirme ve döküm için API anahtarı gerekmez. Hybrid senaryo ve görüntü sağlayıcılarının kendi kotaları geçerlidir.

## Kurulum

Windows x64, BF16 destekli NVIDIA ekran kartı, CUDA 12.8 ile uyumlu sürücü, Python 3.11 veya üstü, uv ve FFmpeg gerekir. Denemede RTX 3070 8 GB kullanıldı. Kurulum için tek bir sürücüde 24 GiB boş alan ayır. Model ve Python ortamı bu testte önbellek temizlendikten sonra yaklaşık 13,7 GB kapladı. GPU yükü yüksekken Windows sistem diskindeki sanal belleği de kullanabilir.

Depo kökünden ayrı bir PowerShell oturumunda aşağıdaki komutu çalıştır. Hedef yeni veya boş bir klasör olmalı. Standart GGUF paketini ayrıca indirmek gerekmez.

```powershell
.\installer\setup-vox-full.ps1 -Root 'D:\CueToCut\vox-full'
```

Mevcut kurulumu indirme yapmadan denetlemek için aynı komuta `-CheckOnly` ekle. Kurucu resmî model anlık görüntülerini ve çıkarım bağımlılıklarını hazırlar. Eğitim, web arayüzü ve ek gürültü giderme modelleri kurulmaz.

**Yerel stüdyo → Üretim yöntemi → Kendi sesim → Klasör seç** yolundan servis kökünü bağla. Bu dizinin içindeki Python ses örneğini okuyacağı için yalnızca güvendiğin kurulumu seç. Kendi sesini seçip izin verdikten sonra **Sesimi dene** ve **Sesimi kullan** adımlarını izle. **Servisi ayır** standart ses paketi seçimine döner ve model dosyalarını korur.

Geliştirme ortamında `CUETOCUT_VOX_FULL` aynı mutlak klasörü işaret edebilir. Bu değişken kayıtlı terciğin önüne geçer. Dil, ses ve proje girdilerinden çalıştırılabilir dosya yolu alınmaz.

## Üretim ve sınırlar

1. Senaryo modeli anlam ve duygu akışını planlar. Orijinal ses örneği sabit kalır. Genellikle en fazla 45 sözcüklük veya 300 karakterlik sahne grupları seçilir. Tek bir uzun sahne kendi içinde bölünmez.
2. Motor iki veya üç yorum dener. Referans modunda yönlendirme metnin önüne eklenir. Birleşik modda orijinal kayıt, o kaydın yerel dökümü ve yalnızca söylenecek sözler kullanılır. Birleşik modda yönlendirme de sesli okunabildiği için bu ayrım önemlidir.
3. Whisper adayları beklenen metni görmeden çözümler. Motor sözcük kapsamını, normalize edilmiş karakter eşleşmesini, ses benzerliğini, durakları ve perdeyi karşılaştırır. Konuşma tanıma sistemi sözcükleri yanlış duyabilir. Metin eşleşmesi doğal vurgu veya doğru telaffuz garantisi vermez.
4. Seçilen kayıt sessiz karelere yakın noktalardan kesilir. İç sahneler arasına fazladan sessizlik eklenmez. Altyazılar ve hareket ipuçları doğrulanan sözcük zamanlarını kullanır. Son sahnede kapanış payı korunur.
5. Servis yalnızca eksik okumalar üretilirken çalışır. İletişim yerel alt sürecin standart giriş ve çıkışı üzerinden yürür. Ağ portu açılmaz. Aynı kayıt yeniden kullanılabildiğinde model yüklenmez. Korunan ses dosyası veya sözcük zamanları bozulmuşsa işlem durur.

Önbellekteki sahne sesleri ve sözcük zamanları proje dosyasıdır. Seçilen orijinal örnek Windows hesabına bağlı olarak şifreli saklanır. Üretim sırasında geçici bir WAV oluşturulur ve iş bitince geçici dizin temizlenir.
