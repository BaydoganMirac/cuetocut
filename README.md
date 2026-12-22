[![CueToCut — From idea to final cut. Create on your desktop. Review in your browser.](docs/cuetocut.jpg)](https://cuetocut.baydoganmirac.net/)

# CueToCut

**[Open CueToCut Cloud](https://cuetocut.baydoganmirac.net/) · [Türkçe](#türkçe) · [Release notes](CHANGELOG.md)**

Make short videos for Reels and TikTok. Start with a topic, choose a look and review the result on your phone or computer. Leave a note on the exact frame you want to change, then compare the two cuts side by side.

## Desktop preview

| Platform | Download · İndir |
| --- | --- |
| macOS · Apple Silicon · 0.2.96 | [Mac disk image (.dmg)][mac] |
| Windows · x64 · 0.2.115 | [Windows installer (.exe)][exe] · [Portable (.zip)][zip] |

[All files and checksums · Tüm dosyalar ve doğrulama kodları][release]

### Review your first clip

1. Open the desktop app. [Sign in or create your account][pair] and enter the pairing code in CueToCut.
2. Choose an MP4 on your computer. Keep the app open and connected while you watch the clip in your browser. The original stays on your computer.
3. Pause on a scene and leave a precise note, such as *“At 00:08, hold on the rider until the engine sound fades.”*

Starting from a topic on Windows? Open **Yerel stüdyo → Yerel ▾** and [choose a production method][tools]. For an explainer in Turkish, **Hybrid → Codex** pairs a Codex script with local narration. Under **Türkçe anlatıcı**, choose EMA Lightning for word timing or a Pocket voice for a different delivery. Both Pocket voices share one optional download of about 440 MB. Choose your model under **Codex modeli**. The same choice applies to new Codex Hybrid jobs this computer takes from Cloud.

Set a default length of 15, 30, 45 or 60 seconds in **Kanallar → Düzenle → Kanal tercihleri**. Select **Tam 3D** for a topic-only explainer that uses Codex Hybrid and Blender for every shot. Enable Codex Hybrid for Cloud jobs on Windows first.

For a spatial explanation, include **3D** in the topic and choose the automatic or technical style. With [Blender](https://www.blender.org/download/) installed, CueToCut can build a model for the subject and check the camera angles before rendering.

For a new explainer, select **Stüdyo seçsin** and describe your topic. The director chooses the medium for each shot and carries the subject and palette across cuts. Enable **Üretim hazırlığı → Grafikler** for HTML animation and custom WebGL shaders. With Three.js installed, the director can also write 3D scenes for your topic. [Setup and limits][tools]

### Local Codex Hybrid channel profiles on Windows

The paired production PC reads `%LOCALAPPDATA%\CueToCut\channel-studio\<channel UUID>\profile.json` at the start of each Codex Hybrid job. Keep channel assets and preferences on that device. The optional `english_voice` value `af_conversational` uses the local Kokoro v1.0 model and voices. Set `playful` to `true` for a conversational setup and payoff.

For a channel that always requires the same wordmark, put the original RGBA PNG in that folder as `wordmark.png`. Set `wordmark_sha256` to its lowercase SHA-256 digest. Bind only a standalone artwork requirement by setting `wordmark_rule_sha256` to the digest of its exact rule text, with whitespace collapsed. For example, Python computes it with `hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()`. Keep unrelated restrictions in separate rules.

The engine verifies the pinned asset before filming, checks decoded frames after encoding and includes the original in the final visual review. Editing the rule text restores ordinary script review until the local binding is updated. Each production PC needs its own verified copy.

## Türkçe

**[CueToCut Cloud’u aç](https://cuetocut.baydoganmirac.net/) · [Mac için indir][mac] · [Windows için indir][exe] · [Taşınabilir ZIP][zip]**

Reels ve TikTok için kısa videolar hazırla. Konunu yaz, görsel tarzını seç ve videoyu telefonundan ya da bilgisayarından incele. Değişiklik istediğin ana yorum bırak, ardından iki sürümü yan yana karşılaştır.

### İlk klibini incele

1. Masaüstü uygulamasını aç. [Hesabına gir veya kayıt ol][pair]. Tarayıcıdaki bağlantı kodunu uygulamaya yaz.
2. Bilgisayarından bir MP4 seç. Tarayıcıdan izlerken uygulamayı açık ve bağlı tut. Asıl dosya bilgisayarında kalır.
3. İstediğin anda videoyu durdur ve sahneye not bırak. Örneğin *“00:08’de motor sesi azalana kadar sürücüyü kadrajda tut.”*

Windows’ta **Yerel stüdyo → Yerel ▾** menüsünden [üretim yöntemini seç][tools]. Bilgilendirici videolarda **Hybrid → Codex** seçtiğinde senaryoyu Codex hazırlar, seslendirme bilgisayarında yapılır. **Türkçe anlatıcı** menüsünden kelime zamanlı EMA Lightning’i veya iki Pocket sesinden birini seç. Pocket ilk kullanımda yaklaşık 440 MB indirir. Ollama ve ComfyUI gerekmez. **Codex modeli** listesinden hesabında erişimin olan modeli seç. Bu bilgisayarın Cloud’dan aldığı yeni Codex Hybrid işlerinde de aynı seçim kullanılır.

**Kanallar → Düzenle → Kanal tercihleri** bölümünde 15, 30, 45 veya 60 saniye seç. Her sahneyi Blender’da oluşturmak için **Tam 3D** seç. Windows’ta Cloud işleri için Codex Hybrid’i aç ve **Bilgilendirici** videosuna yalnızca konuyu yaz.

Bir hareketi farklı açılardan göstermek için konuna **3B** ekle ve **Stüdyo seçsin** veya **Teknik şema** ile devam et. [Blender](https://www.blender.org/download/) kuruluysa CueToCut konuya göre bir model oluşturabilir ve çekimden önce kamera açılarını denetleyebilir.

Yeni bir **Bilgilendirici** projede **Stüdyo seçsin** ile konunu yaz. Yönetmen her sahnenin tekniğini seçer, ana nesneyle renkleri çekimler arasında korur. HTML animasyonları ve konuya özel WebGL kodu için **Üretim hazırlığı → Grafikler** seçeneğini aç. Three.js kuruluysa yönetmen özgün 3B sahneler de yazabilir. [Kurulum ve kapsam][tools]

Mac paketi Apple Silicon işlemcili bilgisayarlar içindir. Windows’ta taşınabilir paketi seçtiysen ZIP’i bir klasöre çıkar ve `CueToCut.exe` dosyasını aç.

[Yenilikler](CHANGELOG.md) · [Hizmet durumu](https://cuetocut.baydoganmirac.net/status) · [Gizlilik](https://cuetocut.baydoganmirac.net/gizlilik)

[mac]: https://github.com/BaydoganMirac/cuetocut/releases/download/v0.2.96-preview/CueToCut-0.2.96-macOS-arm64.dmg
[exe]: https://github.com/BaydoganMirac/cuetocut/releases/download/v0.2.115-preview/CueToCut-Setup-0.2.115-x64.exe
[zip]: https://github.com/BaydoganMirac/cuetocut/releases/download/v0.2.115-preview/CueToCut-Portable-0.2.115-x64.zip
[release]: https://github.com/BaydoganMirac/cuetocut/releases/tag/v0.2.115-preview
[pair]: https://cuetocut.baydoganmirac.net/#bilgisayari-bagla
[tools]: DEVELOPMENT.md#yerel-üretim
