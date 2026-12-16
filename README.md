# ds4-telsiz

PC oyunlarının sesini DualShock 4 kolunun hoparlörüne telsiz efektiyle gönderen küçük bir Windows aracı.

## Ne yapar

PS4 oyunlarında telsiz/radyo sesleri kolun hoparlöründen çıkar, PC oyunlarında çıkmaz. Bu araç PC'nin sesini yakalar (WASAPI loopback, `soundcard` kütüphanesi), konuşma seslerini ayıklar, telsiz efekti uygular (bant geçiren filtre + doyurma + isteğe bağlı hışırtı) ve kolun hoparlöründen çalar. Ses kapısı konuşma başlayınca "bip", bitince "kşşt" sesi çalar. Ana ses normal şekilde çalmaya devam eder.

## Gereksinimler

- Windows 10/11
- Python 3.10+
- Kol hoparlörünün Windows'ta ses aygıtı olarak görünmesi gerekir ("Wireless Controller" veya Türkçe Windows'ta "Kablosuz Denetleyici" gibi).

## Kurulum

```
pip install -r requirements.txt
```

Test çalıştırmak için: `pip install -r requirements-dev.txt` ve `pytest`.

## Kullanım

```
python -m telsiz list                       # aygıtları listele, kolu işaretle
python -m telsiz test                       # kolda bip + test sinyali + kşşt
python -m telsiz voice                      # varsayılan mod (alt komut yazılmazsa da bu çalışır)
python -m telsiz voice --source "Hoparlör" --threshold -40 --hiss 0.3
python -m telsiz center --source "CABLE" --main "Kulaklık"
python -m telsiz center --source "CABLE" --main "Kulaklık" --keep-center-on-main
python -m telsiz all                        # tüm ses mono, filtreli
python -m telsiz all --no-filter            # filtresiz
```

`start.bat` dosyası `voice` modunu çift tıklayarak başlatır.

Ortak seçenekler: `--device`, `--low 300`, `--high 3400`, `--drive 2.0`, `--hiss 0.0` (0..1), `--threshold -45` (dBFS), `--hold 0.25` (sn), `--volume 1.0`, `--no-beeps`, `--samplerate 48000`, `--blocksize 480`. Ayrıntı için `python -m telsiz <mod> --help`.

## Modlar

- **voice**: Varsayılan hoparlörün (veya `--source` ile verilen aygıtın) sesi mono yapılır, telsiz filtresinden geçer, ses kapısıyla sadece konuşma olan anlarda kola gider. Kapı açılırken bip, kapanırken kşşt çalar. Ana ses dokunulmadan çalmaya devam eder.
- **center**: Çok kanallı (5.1) bir sanal aygıttan yalnızca center kanalı kola gider. Kanal sırası FL FR FC LFE BL BR (SL SR). Kalan kanallar sterolaştırılıp `--main` aygıtına gönderilir. `--keep-center-on-main` center'ı ana çıkışa da ekler. Oyunlar diyalogu center'a verdiği için telsiz sesleri en temiz bu modda ayrılır.
- **all**: Tüm karışım mono yapılıp (isteğe bağlı filtreyle) kola gider. Kapı ve bip yoktur.
- **list** / **test**: Aygıt listesi ve kol hoparlör testi.

## Center modu kurulumu

1. VB-Audio Virtual Cable'ı kurun.
2. Windows Ses ayarları > Ses denetim masası > Kayıt/Oynatma'da **CABLE Input**'u seçip Yapılandır'a girin ve **5.1** olarak ayarlayın.
3. Windows'ta uygulama başına ses ayarlarından (Ses > Ses karıştırıcı) oyunun çıkış aygıtını **CABLE Input** yapın.
4. Çalıştırın:

```
python -m telsiz center --source "CABLE" --main "Kulaklık"
```

## İpucu: Discord çıkış aygıtını koldan yapmak

Discord'da Ayarlar > Ses ve Video > Çıkış Aygıtı olarak doğrudan kolu seçerseniz arkadaşlarınızın sesi sadece kolun hoparlöründen duyulur. Bu durumda araca gerek yoktur.

## Sınırlamalar

- Oyun sesleri tek akış olduğundan sadece telsiz seslerini ayırmak mümkün değildir; `center` modu bunun için en iyi yaklaşımdır.
- `voice` modu tüm diyalog/konuşmayı (ve konuşma gibi algılanan her sesi) kola da kopyalar.
- Yaklaşık 20-50 ms gecikme vardır.
- Kol varsayılan çıkış aygıtıysa geri besleme (feedback) olur. Araç kaynağın kol olmasını engeller ve hata verir; varsayılan çıkışı kulaklık/hoparlöre çevirin.

## Sorun giderme

- **"Kol hoparlörü bulunamadı"**: Kolu bağlayın, `python -m telsiz list` ile adını görün, gerekirse `--device "ad"` kullanın.
- **Ses yok**: Windows'ta kolun ses aygıtının etkin olduğunu ve ses seviyesinin açık olduğunu kontrol edin; `python -m telsiz test` deneyin.
- **Kapı hiç açılmıyor / sürekli açık**: `--threshold` değerini değiştirin (örn. -55 veya -35).
- **Çıtırtı**: `--blocksize 960` deneyin.
- **center modunda kanal hatası**: CABLE Input'un 5.1 olarak ayarlandığından emin olun.
- **soundcard yüklü değil**: `pip install -r requirements.txt`.

## Lisans

MIT
