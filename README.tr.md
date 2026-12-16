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
git clone https://github.com/emresosuke/ds4-sound.git
cd ds4-sound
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

```bash
telsiz list                       # aygıtları listele, kolu işaretle
telsiz test                       # kolda bip + test sinyali + kşşt
telsiz voice                      # varsayılan mod (alt komut yazılmazsa da bu çalışır)
telsiz voice --source "Hoparlör" --threshold -40 --hiss 0.3
telsiz center --source "CABLE" --main "Kulaklık"
telsiz center --source "CABLE" --main "Kulaklık" --keep-center-on-main
telsiz all                        # tüm ses mono, filtreli
telsiz all --no-filter            # filtresiz
```

`python -m telsiz ...` da aynı şekilde çalışır. `start.bat` dosyası `voice` modunu çift tıklayarak başlatır.

Aygıt adları büyük/küçük harf duyarsız alt dize olarak eşleşir; sisteminizde `telsiz list` ne gösteriyorsa onu kullanın.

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
| `--volume` | `1.0` | Çıkış ses seviyesi çarpanı |
| `--no-beeps` | kapalı | Bip ve kşşt seslerini kapatır |
| `--samplerate` | `48000` | Örnekleme hızı |
| `--blocksize` | `480` | Blok boyutu (örnek) |

Ayrıntı için `telsiz <mod> --help`.

## Modlar

- **voice** – Varsayılan hoparlörün (veya `--source` ile verilen aygıtın) sesi mono yapılır, telsiz filtresinden geçer ve ses kapısıyla yalnızca konuşma olan anlarda kola gider. Kapı açılırken bip, kapanırken kşşt çalar. Ana ses etkilenmez.
- **center** – Çok kanallı (5.1/7.1) sanal aygıttan yalnızca center kanalı kola gider. Kanal sırası: FL FR FC LFE BL BR (SL SR). Kalan kanallar stereoya indirilip `--main` aygıtına gönderilir. `--keep-center-on-main` center'ı ana çıkışa da ekler. Oyunlar diyaloğu genelde center'a verdiği için en temiz ayrım bu moddadır.
- **all** – Tüm karışım mono yapılıp (isteğe bağlı filtreyle) kola gider. Kapı ve bip yoktur.
- **list** / **test** – Aygıt listesi ve kol hoparlör testi.

## Center modu kurulumu

1. [VB-Audio Virtual Cable](https://vb-audio.com/Cable/)'ı kurun.
2. *Ses ayarları → Ses Denetim Masası → Kayıttan Yürütme*'de **CABLE Input**'u seçip *Yapılandır*'a girin ve **5.1 Surround** olarak ayarlayın.
3. *Ayarlar → Sistem → Ses → Ses karıştırıcı*'da oyunun çıkış aygıtını **CABLE Input** yapın.
4. Çalıştırın:

```bash
telsiz center --source "CABLE" --main "Kulaklık"
```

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
- **center modunda kanal hatası** – CABLE Input'un 5.1 olarak ayarlandığından emin olun.
- **`soundcard` yüklü değil** – `pip install -r requirements.txt`.

## Katkı

Issue ve pull request'ler memnuniyetle karşılanır; özellikle diğer Windows dillerindeki kol aygıt adları.

## Lisans

[MIT](LICENSE)
