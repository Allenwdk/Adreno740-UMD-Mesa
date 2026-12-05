# Adreno740-UMD-Mesa

> [!CAUTION]
> **分发声明：请勿将本项目及其发布文件发布或转载至酷安，严禁使用任何中国的网盘进行分发。**

Mesa 27.0 Turnip Vulkan 1.4 ICD (`vulkan_freedreno.dll`), Zink/Gallium OpenGL 4.6 WGL ICD (`adreno740_ogl.dll`), and `freedreno/drm/wddm` kernel transport overlay for Qualcomm Adreno 740 (SM8550) on Windows 11 ARM64 (both ARM64X hybrid and x86 WOW64).

## Contents

- **`overlay/src/freedreno/drm/wddm/`**: WDDM `D3DKMTEscape` transport implementing the MSM DRM / `topazgpu_escape` kernel interface talking to [`SharkyWoA/Adreno740-KMD`](https://github.com/SharkyWoA/Adreno740-KMD)
- **`apply_turnip_27.py`**: Mesa 27.0 Turnip Vulkan 1.4 Windows ARM64X / x86 WOW64 patcher (WDDM shared BO external memory interop, timeline syncobj, WSI/SwapChain, pipeline & shader fixes)
- **`apply_turnip_wgl.py` & `wgl-icd.patch`**: Zink over Turnip OpenGL 4.6 WGL ICD support (`adreno740_ogl.dll`)
- **`apply_d3d11_1_video.py` & `final-tracked.patch`**: Legacy Mesa Gallium/Freedreno WDDM reference patches

## Repository Integration

Linked into [`SharkyWoA/SharkyWoA-sheng`](https://github.com/SharkyWoA/SharkyWoA-sheng) as a git submodule at `drivers/adreno740/umd/mesa_overlay`.

## Upstream & Third-Party Attribution

- Built on top of upstream **Mesa 3D** (`mesa/mesa`, Freedreno / Turnip / Zink) under the MIT License (see `license.rst`).

## License

This project is free software: you can redistribute it and/or modify it under the terms of the **GNU Affero General Public License** as published by the Free Software Foundation, either **version 3** of the License, or (at your option) any later version (`AGPL-3.0-or-later`).

This program is distributed in the hope that it will be useful, but **WITHOUT ANY WARRANTY**; without even the implied warranty of **MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE**. See the [LICENSE](LICENSE) file for the full GNU Affero General Public License v3.0 text.
