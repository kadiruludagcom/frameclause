<p align="center">
  <img src="docs/assets/mascot.webp" width="146" height="146" alt="FrameClause film karesi maskotu">
</p>

<h1 align="center">FrameClause</h1>

<p align="center"><strong>Hatalı kareyi bul, sahneyi düzelt, yeni renderı kontrol et.</strong></p>
<p align="center">Yapay zekâyla hazırlanan animasyonlar için yerel video denetimi, çıktı düzeltmeleri ve Blender onarımı.</p>
<p align="center"><a href="README.md">English</a> · <a href="docs/release.md">1.0 RC10</a> · <a href="LICENSE">MIT</a> · API anahtarı gerekmez</p>

## İstiklal, 2008: önce ve sonra

**Sol önce, sağ sonra.** İki görüntü aynı anda duruyor. Kesikli çizgi sabit, kırmızı üstlü yaya ise ikinci renderda sağa kayıyor. FrameClause, iki yaya arasındaki mesafe kuralına uymak için rotayı sahnede 16 cm kaydırdı.

![İstiklal Caddesi canlandırmasında kırmızı üstlü yayanın rota düzeltmesi.](docs/assets/istiklal-2008-before-after.gif)

[Kadrajdaki fark nasıl ölçüldü?](docs/istiklal-case-study.md)

## Nasıl çalışır?

<p align="center"><img src="docs/assets/workflow-icons.webp" width="432" alt="İncele, düzelt, karşılaştır ve doğrula"></p>

| İncele | Düzelt | Karşılaştır | Doğrula |
| :--- | :--- | :--- | :--- |
| Hatanın hangi saniyede olduğunu bul. | Kırpmadan kadrajı ve ses tepesini düzelt; Blender sahnesinde desteklenen düzenlemeleri uygula. | Yeni renderı aynı kurallarla test et. | Kanıtı sakla, ölçemediğini işaretle. |

Video hareketi, metin, referans kare ve ses kontrol edilebilir. Sahne verisi varsa eklem açısı, nesne mesafesi ve rotalar da ölçülebilir. FrameClause sıfırdan film üretmez veya bir MP4’ten güvenilir iskelet çıkarmaz.

## Hızlı deneme

Python 3.10+, FFmpeg ve FFprobe kuruluysa repo klasöründe çalıştır:

```sh
python -m pip install .
frameclause doctor
frameclause quickstart --out ilk-deneme
```

Demo Blender istemez. Dikey bir MP4 ve renkli inceleme sayfası çıkarır. Kendi videonda `repair-media` ile kırpmadan formata oturtabilir, ses tepesini düşürebilirsin. `visual-review` şüpheli kareleri zamanı ile gösterir; estetik veya gerçekçilik notu vermez. [Adımlar ve sınırlar](docs/delivery-review.md).

Linux’ta 122 test geçti; Windows ve macOS henüz doğrulanmadı.

[Ajan kurulumu](docs/agent-quickstart.md) · [Blender ile yeniden render](docs/produce.md) · [Testleri tekrarla](docs/verification-rc6.md) · [Güvenlik](SECURITY.md)

Blender ve Three.js’te seçili düz yüzeylere doku ve kabartı eklemek için [yüzey dokusu rehberi](docs/surface-detail.md).

2D karakter hareketleri ve yapay zekâ videosunu yeniden üretirken kullanılacak düzeltme notları için [2D hareket denetimi](docs/pose2d.md).
