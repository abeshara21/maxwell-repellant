# Shipped model config

`MobileNetSSD_deploy.prototxt` is bundled so `cat_watch` works without downloading the text file.

**Weights** (`MobileNetSSD_deploy.caffemodel`, ~23 MB) are downloaded once on first run into `data/models/` (or run `python tools/download_models.py`).

Source (OpenCV `samples/dnn/models.yml`): PINTO0309 MobileNet-SSD-RealSense.