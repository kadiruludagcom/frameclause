<p align="center">
  <img src="docs/assets/frameclause-wordmark.png" width="740" alt="FrameClause">
</p>

# FrameClause

**Videoyu teslim etmeden önce animasyon hatalarını yakala.**

Bir karakter donup kalmış, araç raydan sapmış ya da ses kesilmiş olabilir. FrameClause, ajanın hazırladığı videoyu ve sahne verisini belirlediğin kurallara göre kontrol eder. Desteklenen Blender sahnesinde izin verilen düzeltmeleri uygular ve yeni bir MP4 çıkarır. Sahneyi tasarlayan yine senin ajanındır.

![Örnek animasyonda soldaki turuncu karakter donuyor, düzeltmeden sonra sağdaki turuncu karakter hareket ediyor.](docs/assets/frozen-subject-demo.gif)

## İstiklal, 2008: önce ve sonra

**Sol: önce. Sağ: sonra.** Karşılaştırma 0,46. saniyede duruyor. Kesikli çizgi iki tarafta da aynı yerde; kırmızı üstlü yayanın sağa kaydığı net görünüyor. FrameClause rotayı sahnede 16 cm kaydırdı; yeni render aynı aralık kontrolünden geçti.

![İstiklal Caddesi 3D canlandırmasında yaya rotasının önce ve sonra görünümü.](docs/assets/istiklal-2008-before-after.gif)

Bu, sahnenin iki gerçek renderından alınan bir kesit. [Ölçümün ayrıntıları](docs/istiklal-case-study.md).

Python 3.10+, FFmpeg ve FFprobe kuruluysa örneği repo klasöründe çalıştır:

```sh
python -m pip install .
python examples/make_demo.py draft.mp4 --variant freeze
python examples/make_demo.py revised.mp4 --variant pass
frameclause compare draft.mp4 revised.mp4 --contract examples/demo-contract.json --out revision --json
```

Bu örnekte donan nesne işaretleniyor ve düzeltilmiş sürüm aynı kontrolden geçiyor. [İngilizce README](README.md) · [Ajan kurulumu](docs/agent-quickstart.md) · [Tekrarlanabilir testler](docs/verification-rc6.md) · [Blender üretim akışı](docs/produce.md)
