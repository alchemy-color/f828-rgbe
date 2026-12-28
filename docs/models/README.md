# Neural denoise model

`model_linear.onnx` is the linear variant of darktable's **rawdenoise-nind** model (UtNet2 trained on the RawNIND
dataset, Benoit Brummer / UCLouvain), from the darktable-ai release 5.6.0 (`rawdenoise-nind.dtmodel`, sha256
`d71b5f1e727c85a359e6f74dca9e2016c9d8fc3e2f7ac3e9b347d80ceca969af`), unchanged.

**Licence: GPL-3.0**, as published by its authors (https://github.com/darktable-org/darktable-ai). It is
redistributed here unmodified so the browser converter can load it; the rest of this repository is MIT.
The desktop app uses this copy too, unless `scripts/get_model.py` has downloaded the original archive.

# Standard upscaling model

`upscale_x2.onnx` is **LiteRAWFormer** (Tianyu Zhang, Xin Luo, Yeda Chen, Dong Liu; University of Science and Technology of
China), 2x raw super-resolution, converted from the authors' published weights
(`diffusion_pytorch_model.safetensors`, sha256 `ffb3d677868438225a7d0200fc3a57549c8fe68b8823e0ecce9af89177eced53`,
https://github.com/Luciennnnnnn/LiteRAWFormer) to ONNX: 256x256 tiles, values 0..1 in and out, weights unchanged.

**Licence: MIT.**

Copyright (c) 2025 Ina

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation
files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy,
modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE,
ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

# 4-channel upscaling model

`decoder_x2.onnx` is this project's own network (1.2 M parameters, "4-channel decoder 3"): the F828's RGBE raw mosaic and its plain
demosaic, and how noisy the photo is (from its ISO and shutter speed) in, 3 channels at twice the size out, 576x576 sensor pixels per tile. Trained from scratch on the author's own photos, turned
into simulated F828 raws; no other data or weights were used. See `docs/TECHNICAL.md`.

**Licence: MIT**, as the rest of the repository.
