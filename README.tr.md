# ds4-telsiz

[English](README.md) | **Türkçe**

PC oyunlarının sesini **DualShock 4 kolunun hoparlörüne** telsiz efektiyle gönderen küçük bir Windows aracı.

## Ne yapar

PS4'te birçok oyunda telsiz/radyo sesleri kolun hoparlöründen çıkar, PC'de çıkmaz. Bu araç:

1. PC'nin sesini yakalar (WASAPI loopback, [`soundcard`](https://github.com/bastibe/SoundCard) kütüphanesi).
2. Ses kapısıyla konuşmayı ayıklar (ya da 5.1 karışımdan center kanalını alır).
3. Telsiz efekti uygular: bant geçiren filtre + doyurma + isteğe bağlı hışırtı.
4. Sonucu kolun hoparlöründen çalar; konuşma başlayınca **bip**, bitince **kşşt** sesi gelir.

Ana ses hoparlör/kulaklıkta normal şekilde çalmaya devam eder.

## Gereksinimler

- Windows 10/11
- Python 3.10+
- USB veya Bluetooth ile bağlı, hoparlörü Windows'ta ses çıkış aygıtı olarak görünen bir DualShock 4 (veya DualSense) kol ("Wireless Controller" / "Kablosuz Denetleyici" gibi).

## Kurulum

```bash
git clone https://github.com/emresosuke/ds4-telsiz.git
cd ds4-telsiz
pip install .
```

Bu, her yerden çalışan `telsiz` komutunu kurar. Kurmadan kaynak koddan çalıştırmak için:

```bash
pip install -r requirements.txt
python -m telsiz
```

Geliştirme ve testler için:

```bash
pip install -e ".[dev]"
pytest
```

## Kullanım

En kolayı **`start.bat`**'a çift tıklamak: Türkçe arayüz açılır (`telsiz gui`). Buradan giriş, kol ve laptop aygıtları seçilir. Kol ve laptop için ayrı ses kaydırıcıları vardır, çalışırken de değiştirilebilir. Her giriş kanalı için seviye çubuğu gösterilir.

Komut satırından:

```bash
telsiz list                       # çıkışlar, loopback'ler ve kayıt aygıtları (kanal sayılarıyla)
telsiz meter --source "CABLE"     # her kanalın seviyesi: diyalog hangi kanalda?
telsiz test                       # kolda bip + test sinyali + kşşt
telsiz voice                      # varsayılan mod (alt komut yazılmazsa da bu çalışır)
telsiz voice --source "Hoparlör" --threshold -40 --hiss 0.3 --vad spectral
telsiz center --source "CABLE" --main "Laptop" --controller-volume 1.5 --main-volume 0.8
telsiz center --source "Voicemeeter Out B1" --main "Laptop"
telsiz game --source "CABLE" --main "Laptop"   # deneysel, aşağıya bakın
telsiz all                        # tüm ses mono, filtreli
telsiz gui                        # arayüz
```

`python -m telsiz ...` da aynı şekilde çalışır.

Aygıt adları büyük/küçük harf duyarsız alt dize olarak eşleşir; sisteminizde `telsiz list` ne gösteriyorsa onu kullanın. `--source` bir loopback (hoparlörün sesi) ya da normal bir kayıt aygıtı ("Voicemeeter Out B1", "CABLE Output") olabilir.

### Ortak seçenekler

| Seçenek | Varsayılan | Açıklama |
| --- | --- | --- |
| `--device` | otomatik | Kol aygıt adı (alt dize) |
| `--low` | `300` | Alt kesim frekansı (Hz) |
| `--high` | `3400` | Üst kesim frekansı (Hz) |
| `--drive` | `2.0` | Doyurma miktarı, `0` = kapalı |
| `--hiss` | `0.0` | Hışırtı miktarı, `0..1` |
| `--threshold` | `-45` | Ses kapısı eşiği (dBFS) |
| `--hold` | `0.25` | Kapı kapanmadan önce bekleme (sn) |
| `--controller-volume` | `1.0` | Kol ses seviyesi çarpanı (`--volume` ile aynı) |
| `--main-volume` | `1.0` | Laptop (ana çıkış) ses seviyesi çarpanı |
| `--latency` | `0.1` | Thread'ler arası tamponda en fazla bekleyen ses (sn) |
| `--vad` | `off` | Konuşma algılayıcı: `off`, `spectral`, `webrtc` |
| `--vad-sensitivity` | `0.5` | Konuşma algılayıcı hassasiyeti, `0..1` |
| `--no-beeps` | kapalı | Bip ve kşşt seslerini kapatır |
| `--samplerate` | `48000` | Örnekleme hızı |
| `--blocksize` | `480` | Blok boyutu (örnek) |

Ayrıntı için `telsiz <mod> --help`.

## Modlar

- **voice** – Varsayılan hoparlörün (veya `--source` ile verilen aygıtın) sesi mono yapılır, telsiz filtresinden geçer ve ses kapısıyla yalnızca konuşma olan anlarda kola gider. Kapı açılırken bip, kapanırken kşşt çalar. Kaynak sanal bir aygıtsa `--main` ile sesi laptoptan da çaldırabilirsiniz.
- **center** – Çok kanallı (5.1/7.1) kaynaktan yalnızca center kanalı kola gider. Kanal sırası: FL FR FC LFE BL BR (SL SR). Kalan kanallar stereoya indirilip `--main` aygıtına gönderilir. `--keep-center-on-main` center'ı ana çıkışa da ekler. Kanal sayısı aygıttan okunur; kaynak stereo ise hata verir.
- **game** – Deneysel. Center kanalı yalnızca GTA V'de telefon görüşmesi veya senaryolu konuşma sırasında kola gider, diğer zamanlarda laptoptan çalar.
- **all** – Tüm karışım mono yapılıp (isteğe bağlı filtreyle) kola gider. Kapı ve bip yoktur.
- **meter** – Yalnızca kaynağın kanal seviyelerini gösterir; hiçbir şey çalmaz.
- **list** / **test** / **gui** – Aygıt listesi, kol hoparlör testi, arayüz.

### Nasıl çalışır (0.2.0)

Ses yakalama, işleme, kol çıkışı ve laptop çıkışı 4 ayrı thread'de çalışır; aralarında ring buffer vardır. Kol yavaşladığında yakalama beklemez, bu da eski "data discontinuity" uyarılarının sebebiydi. Bu uyarılar artık ekrana basılmaz, sayılıp durum satırında `disc` olarak gösterilir. Tamponlardaki taşma (`ovf`) ve boşalma (`und`) da sayılır; gecikme `--latency` ile sınırlıdır.

Bir aygıt koparsa (`0x88890004` hatası ya da kolun Bluetooth bağlantısının düşmesi) uygulama kapanmaz: o aygıta artan aralıklarla (0,5 sn → 10 sn) yeniden bağlanmayı dener.

Merkez kanal uzun süre sessizken ön kanallarda ses varsa "oyun stereo çıkıyor" uyarısı çıkar: oyunda ve Windows'ta ses çıkışını 5.1/7.1 yapın.

## Center modu kurulumu

1. [VB-Audio Virtual Cable](https://vb-audio.com/Cable/)'ı kurun.
2. *Ses ayarları → Ses Denetim Masası → Kayıttan Yürütme*'de **CABLE Input**'u seçip *Yapılandır*'a girin ve **5.1 Surround** olarak ayarlayın.
3. *Ayarlar → Sistem → Ses → Ses karıştırıcı*'da oyunun çıkış aygıtını **CABLE Input** yapın.
4. Çalıştırın:

```bash
telsiz center --source "CABLE" --main "Kulaklık"
```

## Voicemeeter Banana kurulumu

1. [Voicemeeter Banana](https://vb-audio.com/Voicemeeter/banana.htm)'yı kurun.
2. Oyunun çıkışını **Voicemeeter Input** (VAIO) yapın. Voicemeeter'ın kendi ayarlarında girişi 5.1/7.1 olarak bırakın.
3. Voicemeeter'da sanal girişin **B1** düğmesini açın.
4. `telsiz list` ile kayıt aygıtları arasında **Voicemeeter Out B1**'i görün, `telsiz meter --source "Voicemeeter Out B1"` ile kanalların geldiğini kontrol edin.
5. Çalıştırın:

```bash
telsiz center --source "Voicemeeter Out B1" --main "Laptop"
```

Not: Windows çoğu kayıt aygıtını 2 kanal olarak sunar. `telsiz list` "Voicemeeter Out B1" için 2 kanal gösteriyorsa center modu çalışmaz; o zaman VB-CABLE yöntemini kullanın.

## Oyun modu (GTA V, deneysel)

`extras/gta5/TelsizBridge.cs`, ScriptHookVDotNet ile oyundan telefon görüşmesi, senaryolu konuşma ve aranma seviyesi bilgisini `127.0.0.1:47800` UDP adresine gönderir. `telsiz game` center kanalını yalnızca bu anlarda kola yollar.

- Sesi gerçekten kategorilere ayırmaz; yüz yüze görev diyalogları da kola gidebilir.
- **Yalnızca hikaye modu.** GTA Online'da kesinlikle kullanmayın (betik çevrimiçi oturumda hiçbir şey göndermez).
- ScriptHookV'nin oyun sürümünüzü desteklemesi gerekir; ScriptHookVDotNet v3 gerekir.
- Betik henüz derlenmedi ve oyunda denenmedi.

Kurulum: dosyayı `<GTA V>\scripts\` klasörüne kopyalayın, center modu kurulumunu yapın, sonra `telsiz game --source "CABLE" --main "Laptop"`.

## Konuşma algılama (VAD)

`--vad spectral` ses kapısının yanına spektral bir konuşma algılayıcı ekler: enerjinin çoğu konuşma bandında değilse ya da ses gürültü gibi düzse kapı açılmaz. Yalnızca yapay test sinyalleriyle ayarlandı; gerçek oyun sesinde `--vad-sensitivity` ile oynamanız gerekebilir. `--vad webrtc` için `pip install webrtcvad` gerekir (denenmedi).

## İpucu: Discord sesini kola vermek

Discord'da *Ayarlar → Ses ve Görüntü → Çıkış Aygıtı* olarak doğrudan kolu seçerseniz arkadaşlarınızın sesi yalnızca kolun hoparlöründen duyulur. Bunun için araca gerek yoktur.

## Sınırlamalar

- Oyun sesi tek akış olduğundan *yalnızca* telsiz seslerini ayırmak mümkün değildir; `center` modu en iyi yaklaşımdır.
- `voice` modu tüm diyaloğu (ve konuşmaya benzeyen her sesi) kola da kopyalar.
- Yaklaşık 20–50 ms gecikme vardır.
- Kol varsayılan çıkış aygıtıysa geri besleme olur. Araç kaynağın kol olmasına izin vermez; varsayılan çıkışı kulaklık/hoparlöre çevirin.

## Sorun giderme

- **"Controller speaker not found"** – Kolu bağlayın, `telsiz list` ile adını görün, gerekirse `--device "ad"` kullanın.
- **Ses yok** – Windows'ta kolun ses aygıtının etkin ve sesinin açık olduğunu kontrol edin; `telsiz test` deneyin.
- **Kapı hiç açılmıyor / sürekli açık** – `--threshold` değerini değiştirin (örn. `-55` veya `-35`).
- **Çıtırtı** – `--blocksize 960` deneyin.
- **center modunda kanal hatası** – CABLE Input'un 5.1 olarak ayarlandığından emin olun; `telsiz list` kanal sayısını gösterir.
- **Diyalog kola gitmiyor** – `telsiz meter --source "CABLE"` çalıştırın. FC hep sessizse oyunun ses çıkışını 5.1/7.1 yapın.
- **Durum satırında `reconn` artıyor** – Aygıt kopup geri geliyor; Bluetooth bağlantısını ya da USB kablosunu kontrol edin.
- **`und` hızla artıyor** – `--latency 0.15` veya `--blocksize 960` deneyin.
- **`soundcard` yüklü değil** – `pip install -r requirements.txt`.

## Katkı

Issue ve pull request'ler memnuniyetle karşılanır; özellikle diğer Windows dillerindeki kol aygıt adları.

## Lisans

[MIT](LICENSE)
