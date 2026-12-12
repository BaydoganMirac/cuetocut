# Windows imzalı sürüm denetimi

## Paket hazırlığı

Mevcut önizleme komutu imzasız çıktı üretir. İmzalı dağıtım için aynı çalışma dizininde ve derleme ortamında aşağıdaki parametreleri kullan. Sertifika Windows hesabının kişisel deposunda bulunmalı. Özel anahtar veya parola depoya girmez. Sertifikayı yayımlayıcı seçer. Saat damgası hizmetinin adresini sertifika sağlayıcısından al.

```powershell
.\build-windows.ps1 -Both -Version $version -MakeNsis $makeNsis -WorkDirectory $workDirectory -SignedRelease -PublisherThumbprint $publisher -TimestampUrl $timestampUrl -SignTool $signTool
```

[Microsoft SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool) ile önce uygulama imzalanır. İmzalı uygulama taşınabilir arşive ve kurulum paketine girer. Kurulum dosyası imzalandıktan sonra dosya özeti hesaplanır. Windows imzayı, zaman damgasını ve seçilen sertifika kimliğini doğrulayamazsa paketleme durur. Önceki çalışmadan kalan çıktıları bu sürümün kanıtı olarak kullanma.

## Temiz Windows hesabında kabul

1. İndirilen kurulum dosyasının SHA-256 değerini yayımlanan özetle karşılaştır. [Windows imza denetimi](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.security/get-authenticodesignature) ile kurulum dosyasını ve ZIP içinden çıkan CueToCut.exe dosyasını ayrıca incele. İkisinde de beklenen yayıncı ve zaman damgası olmalı.
2. Ayrı test hesabında aşağıdaki komutu kullan. Yüklü uygulamanın imzası ve paket içeriği denetlenir. Önceki sürümden geçişi de önceki kurulum dosyasını belirterek tekrarla.

```powershell
.\installer\test-install.ps1 -Installer $installer -ExpectedBundle $bundle -PublisherThumbprint $publisher -VerifyStartup
```

3. Mevcut bir kliple hesabı, cihaz eşlemeyi, Cloud üzerinden izlemeyi ve bağlantı kesintisinden dönüşü dene. Kaldırma ve yeniden kurulumdan sonra kullanıcı dosyalarını kontrol et. İlk gerçek üretim sınamasını ayrıca kaydet.
4. Test sonucu, uygulama ve kurulum imza denetimi, sertifika kimliği, paket özetleri ve Git commit’ini birlikte kaydet. Başarısız bir kapıyla imzalı genel sürüm yayımlama. Yayın için GitHub Releases’a elle yükleme kullan.
