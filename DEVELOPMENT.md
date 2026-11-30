# CueToCut · Geliştirme ve yerel sınama

İstemci Python ve Tkinter ile yazılmıştır. [Herkese açık CueToCut reposu](https://github.com/BaydoganMirac/cuetocut)

1. Windows'ta Python 3.12 veya daha yeni bir sürümle `CueToCut.cmd` dosyasını aç.
2. Cloud adresini yaz, **Cloud panelini aç** düğmesine bas ve tarayıcıda hesabını oluştur.
3. Panelde **Cihaz bağla** ile aldığın kodu Windows istemcisine yaz. Kod tek kullanımlık ve beş dakika geçerli.
4. **MP4 seç**, **Klip ekle**, sonra **Cloud’da izle**. Klibi Cloud panelindeki **Projeler** listesinde de bulabilirsin. İzlemek için Windows istemcisini açık tut.

İstemci sürüm kaydını Cloud’a eşitler. Dosyayı ancak oynatma sırasında 512 KiB'a kadar parçalarla okur. Cloud hesabınla aynı tarayıcı oturumunu kullan. İstemci cihaz bağlantısını `%LOCALAPPDATA%\CueToCut` altında Windows DPAPI ile korur. Cihaz erişimi Cloud panelindeki **Bilgisayarlarım** alanından kaldırılır.

Dağıtımda `CUETOCUT_CLOUD_URL` ile başlangıç Cloud adresi verilebilir. HTTPS gerekir. Yerel geliştirmede geri döngü adreslerinde HTTP kullanılabilir.

## Yerel üretim

Kurulum dosyası masaüstü istemcisini ve üretim motoru kaynaklarını taşır. Windows’ta **Bileşenleri kur** ayrı Python ortamını hazırlar. `requirements-engine.txt` bu ortamın paketlerini listeler. Üretim için FFmpeg ve FFprobe, Ollama, ComfyUI ve desteklenen model dosyaları da gerekir. Yerel dosya ve iş durumları cihazda saklanır. PostgreSQL Cloud’da çalışır.

`CUETOCUT_ENGINE_PYTHON` kurulmuş üretim ortamının Python çalıştırılabilir dosyasını seçer. Ollama ve ComfyUI adresleri varsayılan olarak `127.0.0.1:11434` ve `127.0.0.1:8188`. Özel kurulumlar `STUDIO_OLLAMA_URL` ve `STUDIO_COMFY_URL` kullanabilir. İstemci reposu kökünde `python -m production_runner --check` model ve araç hazırlığını kontrol eder. Cloud paneli bu sonucu cihazın yanında gösterir.

Bağlantı kesildiğinde çalışan işin sonucu cihazda kalır. Bağlantı dönünce Cloud’un aynı cihaza atadığı etkin işte kayıtlı sonuç varsa gönderilir. Sonucun gönderilmesi yerel model servisleri kapalıyken de çalışır. Yeni üretim işleri cihazın hazır olmasını bekler.

## Windows kurulum paketi

64 bit Windows ve 64 bit Python 3.14 ile PowerShell'de çalıştır. NSIS 3.13 derleyicisinin `makensis.exe` yolunu ver.

```powershell
python -m pip install -r requirements-build.txt
./build-windows.ps1 -Version 0.2.0 -MakeNsis 'C:\Tools\NSIS\makensis.exe'
./installer/test-install.ps1 -Installer ./dist/CueToCut-Setup-0.2.0-x64.exe
```

Kurulum paketi ve SHA-256 doğrulama dosyası `dist/` altında oluşur. Paket Python ve Tcl/Tk çalışma zamanını içerir. Kurulum kullanıcı hesabına yapılır ve Başlat menüsüne CueToCut kısayolu eklenir. Sınama için mevcut CueToCut kurulumu bulunmayan bir Windows hesabı kullanılır.

İstemci reposunda `python -m unittest test_client -v` yerel dosya okuma, değişen dosyalar ve HTTPS adres kontrolü sınamalarını çalıştırır.

Taşınabilir önizleme için `./build-windows.ps1 -Version 0.2.0 -Portable` çalıştır. ZIP dosyasını aç ve `CueToCut.exe` dosyasını klasörün içinden başlat. Genel dağıtım için Windows imzası ve kurulum sınaması ayrı yayın koşullarıdır.
