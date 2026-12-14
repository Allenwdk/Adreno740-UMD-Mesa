# Adreno740-UMD-Mesa

> [!CAUTION]
> **分发声明：请勿将本项目及其发布文件发布或转载至酷安，严禁使用任何中国的网盘进行分发。**

Mesa 27.0 Turnip Vulkan, Zink and native Freedreno OpenGL, and the WDDM transport overlay for Qualcomm Adreno 732 (SM7675) and Adreno 740 (SM8550) on Windows 11 ARM64 and x86 WOW64.

The Pad 7 build applies `apply_uke.py` after the upstream overlay. It identifies chip `0xffff43030B00` as FD732, retains the Mesa 1.5 MiB GMEM entry and uses `wddm://adreno732`. Both Turnip and native Freedreno opt private buffers into VidMm. Shareable and scanout buffers retain the GEM path across processes. Use a matching KMD with the VidMm shell escape and per-ring retirement checks. The dispatch DLL names and settings ABI remain common to both GPUs.

## OpenGL dispatcher

Register the dispatcher as the OpenGL ICD. Package each row together in its architecture's system directory.

| Architecture | Registered ICD | Default backend | Native backend |
| --- | --- | --- | --- |
| ARM64X | `adreno740_ogl.dll` | `adreno740_ogl_zink.dll` | `adreno740_ogl_freedreno.dll` |
| x86 | `adreno740_ogl_x86.dll` | `adreno740_ogl_zink_x86.dll` | `adreno740_ogl_freedreno_x86.dll` |

The first ICD call selects a backend for the process. Valid values are `zink`, `freedreno` and `native` (an alias for Freedreno). The first valid setting wins.

1. Process environment variable `A740_OGL_ENGINE`
2. Executable basename (for example `javaw.exe`) under `Software\WinSheng\OpenGL\Apps`, first HKCU, then HKLM
3. Value `Engine` under `Software\WinSheng\OpenGL`, first HKCU, then HKLM
4. Zink

Both architectures read REG_SZ values in the 64-bit registry view. If loading or resolving the selected ICD fails, the dispatcher tries the other backend. Keep both installed. Once deployed, switching requires restarting the application only. Existing contexts retain their backend and GL dispatch table.

To select native Freedreno for Java applications launched through javaw.exe, run

```bat
reg add "HKCU\Software\WinSheng\OpenGL\Apps" /v javaw.exe /t REG_SZ /d freedreno /f /reg:64
```

### CI build

From the overlay root with Python 3 and LLVM-MinGW 20261117 (including ARM64X support, windres, llvm-readobj and llvm-objdump) installed, run

```sh
export PATH="/tmp/llvm-mingw-20261117-ucrt-ubuntu-22.04-x86_64/bin:$PATH"
python3 build_ogl_dispatch.py both out/dispatcher
python3 verify_freedreno_ogl.py out/dispatcher/adreno740_ogl.dll arm64x --dispatcher
python3 verify_freedreno_ogl.py out/dispatcher/adreno740_ogl_x86.dll x86 --dispatcher
```

The build verifies each DLL before publishing it to the output directory. The last two commands can also run independently after staging. Use `arm64x` or `x86` in place of `both` for single-architecture jobs.

Build the backends in separate Mesa trees. In each isolated architecture job, start with a fresh Mesa checkout at `3b45ed48e81f5237e66199add1d4aaa25150e270` in `/tmp/mesa27` and set `ARCH` to `arm64x` or `x86`.

```sh
set -eu
case "$ARCH" in arm64x) suffix= ;; x86) suffix=_x86 ;; *) exit 1 ;; esac
zink=adreno740_ogl_zink$suffix
native=adreno740_ogl_freedreno$suffix
cp -a overlay/src/freedreno/drm/wddm /tmp/mesa27/src/freedreno/drm/
python3 apply_turnip_27.py /tmp/mesa27 --zink-name "$zink"
python3 apply_uke.py /tmp/mesa27
# Apply the CI job's WDK include adjustments before copying.
test ! -e /tmp/mesa27-fd
cp -a /tmp/mesa27 /tmp/mesa27-fd
python3 apply_freedreno_ogl.py /tmp/mesa27-fd "$native"
for test in tests/test_*.py; do python3 "$test" /tmp/mesa27-fd; done
```

For an SM8550 build omit `apply_uke.py`. For Pad 7, verify the native ICD with `python3 verify_freedreno_ogl.py --uke "out/$native.dll" "$ARCH"` after staging. Pass `-Dgallium-wgl-dll-name="$zink"` to the Turnip/Zink Meson job. Use `-Dgallium-wgl-dll-name="$native" -Dgallium-drivers=freedreno -Dvulkan-drivers=` for the native tree with the target windres in its cross file. Keep the existing standalone ICD names when deploying without the dispatcher by omitting `--zink-name` and using the original Meson options.

### Presentation controls

Native WGL enables GLThread and five-buffer DXGI scanout by default for eligible drawables. Set `mesa_glthread=false` or `A740_FD_DIRECT_SCANOUT=0` to isolate either change. Interval zero queues up to two jobs and requests tearing where DXGI supports it. GDI-compatible, copy, exchange and front-buffer paths retain GDI presentation.

For a failed native frame wait, set `A740_FD_TRACE_WAITS=1` before starting the application and capture Mesa's log. A timed-out blocking wait records the context or presenter, requested nanoseconds, userspace and kernel fence numbers, submit result and wait result. Ordinary zero-time polls stay quiet. Use `TOPAZ_ESCLOG=1` separately to time kernel escapes and presentation stages. Leave both off for timing runs.

Run `python3 tests/test_fd740_waits.py /tmp/mesa27-fd` after applying both overlays on a host with a C11 compiler and pthreads. The test compiles the patched wait routines with a simulated GPU and clock and uses `../Adreno740-KMD/src/msm.c` for the kernel deadline calculations. Pass `--kmd PATH` for a different KMD checkout.

Turnip and Zink queue one executing and one pending non-FIFO present. MAILBOX keeps DXGI order with `Present(0, 0)`. Set `TOPAZ_WSI_ASYNC_DEPTH=1` for a single outstanding job or `TOPAZ_WSI_SYNC_PRESENT=1` for synchronous presentation. V2 scanout waits use escape `0x1007`. Older KMDs provide only best-effort V1 retirement, so finite Vulkan acquires isolate blocking legacy waits on a worker.

Once the asynchronous presenter has waited for a private binary fence and rechecked the DXGI slot, it publishes the image handle, syncobj and serial to the KMD with escape `0x1009`. This lets DWM read the completed image while the producer renders later frames. Unsupported kernels keep their existing waits. Run `python3 tests/test_wsi_handoff.py /tmp/mesa27-fd` with a C++20 compiler to check the presenter and its fallback paths.

The presenter pairs each serial with its [DXGI present ID](https://learn.microsoft.com/en-us/windows/win32/direct3ddxgi/dxgi-flip-model#frame-synchronization-of-dxgi-flip-model-apps). A strictly newer displayed ID on the same swapchain lets the kernel retire an old image without chasing later compositor submissions. Missing statistics, discontinuities, occlusion and ID wrap discard the saved history. Older V2 drivers receive the same wait again without the optional flag.

Turnip and Zink default to a six-image minimum for IMMEDIATE and MAILBOX. Native WGL keeps five slots. Set `TOPAZ_WSI_BUFFERS` to 4–8 before launch to change the Vulkan minimum and native count. Native WGL caps the count at five. Larger Vulkan requests still win up to the 16-slot shell limit. Each additional 32-bit scanout image costs roughly 8 MiB at 1080p or 24 MiB at 3048×2032, before alignment.

| Phase 5 control | Behavior |
| --- | --- |
| `TOPAZ_DXGI_LATENCY=1`, `2` or `3` | Request a maximum frame latency on new and reused Turnip DXGI swapchains. Leave unset for the Windows default. |
| `TOPAZ_DISABLE_STATUS_CACHE=1` | Query the GPU fault counter on every Turnip status check. By default, each device reuses clean checks for less than 16 ms while its fault count is unchanged. |
| `A740_FD_SMALLPASS_SYSMEM=0` | Disable the native SYSMEM shortcut for eligible single-color, single-sample passes with 1–4 draws and at least 3,500,000 pixels. Clear-only passes and draws averaging more than two estimated attachment accesses per sample retain Mesa's normal policy. |
| `A740_FD_MERGE_BOS` | Set the native submit merge budget. The default is 160 BOs, clamped to 32–512. Set 64 to compare with Phase 4. |

Run `python3 tests/test_wddm_present.py /tmp/mesa27` on the applied Turnip tree to check buffer counts, private payload moves and single-fence completion caching. Run `python3 tests/test_phase5.py /tmp/mesa27-fd` with a C++17 compiler after applying both overlays to check the small-pass heuristic, device status cache and DXGI latency control.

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
