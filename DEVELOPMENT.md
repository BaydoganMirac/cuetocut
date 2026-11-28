# CueToCut · Geliştirme ve yerel sınama

İstemci Python ve Tkinter ile yazılmıştır. [Herkese açık CueToCut reposu](https://github.com/BaydoganMirac/cuetocut)

1. Windows'ta Python 3.12 veya daha yeni bir sürümle `CueToCut.cmd` dosyasını aç.
2. Cloud adresini yaz, **Cloud panelini aç** düğmesine bas ve tarayıcıda hesabını oluştur.
3. Panelde **Cihaz bağla** ile aldığın kodu Windows istemcisine yaz. Kod tek kullanımlık ve beş dakika geçerli.
4. **MP4 seç**, **Cloud’a gönder**, sonra **Cloud’da izle**. Klibi cloud panelinde de **Kliplerim** altında bulabilirsin.

Bu sürüm 24 MiB'a kadar mevcut MP4 klipleri gönderir. Cloud hesabınla aynı tarayıcı oturumunu kullan. İstemci cihaz bağlantısını `%LOCALAPPDATA%\CueToCut` altında Windows DPAPI ile korur. Bir cihazın erişimini cloud panelindeki **Bilgisayarlarım** alanından kaldırabilirsin.

İstemci, MP4'ü 64 KiB'lık parçalarla okur ve gönderir. Bu Windows bilgisayarında yeni pencere ilk açılışta 44 MiB çalışma kümesi ve 24 MiB özel bellek kullandı. Windows dosya seçicisi ve yükleme kullanıldıktan sonra değerler sırasıyla 90 MiB ve 33 MiB olarak ölçüldü. Ölçüm istemci sürecine ait.

Dağıtımda `CUETOCUT_CLOUD_URL` ile başlangıç cloud adresi verilebilir. HTTPS gerekir. Yerel geliştirme için geri döngü adreslerinde HTTP de kullanılabilir.

## Windows kurulum paketi

64 bit Windows ve 64 bit Python 3.14 ile PowerShell'de çalıştır. NSIS 3.13 derleyicisinin `makensis.exe` yolunu ver.

```powershell
python -m pip install -r requirements-build.txt
./build-windows.ps1 -MakeNsis 'C:\Tools\NSIS\makensis.exe'
./installer/test-install.ps1 -Installer ./dist/CueToCut-Setup-0.1.0-x64.exe
```

Kurulum paketi ve SHA-256 doğrulama dosyası `dist/` altında oluşur. Paket Python ve Tcl/Tk çalışma zamanını içerir. Kurulum kullanıcı hesabına yapılır ve Başlat menüsüne CueToCut kısayolu eklenir. Sınama için mevcut CueToCut kurulumu bulunmayan bir Windows hesabı kullanılır. GitHub Actions aynı adımları çalıştırıp paketi derleme çıktısı olarak saklar.
