# Neural denoise model

`model_linear.onnx` is the linear variant of darktable's **rawdenoise-nind** model (UtNet2 trained on the RawNIND
dataset, Benoit Brummer / UCLouvain), from the darktable-ai release 5.6.0 (`rawdenoise-nind.dtmodel`, sha256
`d71b5f1e727c85a359e6f74dca9e2016c9d8fc3e2f7ac3e9b347d80ceca969af`), unchanged.

**Licence: GPL-3.0**, as published by its authors (https://github.com/darktable-org/darktable-ai). It is
redistributed here unmodified so the browser converter can load it; the rest of this repository is MIT.
The desktop app does not use this copy: `scripts/get_model.py` downloads the original archive and checks its sha256.
