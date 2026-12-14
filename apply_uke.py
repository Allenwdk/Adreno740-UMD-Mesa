#!/usr/bin/env python3
"""Apply SM7675 identity and external DMA requirements to the WDDM overlay."""
import argparse
from pathlib import Path

from apply_turnip_27 import replace_once


def external_buffers(vulkan: Path) -> None:
    # Iris imports dedicated KMT buffers. Images, including DWM and Clone
    # surfaces, must retain the KMD's independent scanout/CPU cache policy.
    replace_once(vulkan / "tu_knl.h",
                 "   TU_BO_ALLOC_NO_32B_ROLLOVER = 1 << 7,",
                 """   TU_BO_ALLOC_NO_32B_ROLLOVER = 1 << 7,
   TU_BO_ALLOC_EXTERNAL_BUFFER = 1 << 8,""",
                 "Track dedicated exported buffers separately from images")
    device = vulkan / "tu_device.cc"
    dedicated = """   const VkMemoryDedicatedAllocateInfo *dedicate_info =
      vk_find_struct_const(pAllocateInfo->pNext, MEMORY_DEDICATED_ALLOCATE_INFO);
"""
    replace_once(device, dedicated + "   if (dedicate_info) {",
                 "   if (dedicate_info && dedicate_info->image != VK_NULL_HANDLE) {",
                 "Retain the dedicated image association")
    flags = "   BITMASK_ENUM(tu_bo_alloc_flags) alloc_flags = TU_BO_ALLOC_NO_FLAGS;"
    replace_once(device, flags, dedicated + flags, "Inspect dedicated allocation before GEM creation")
    export = "         alloc_flags |= TU_BO_ALLOC_SHAREABLE;"
    replace_once(device, export, export + """
#ifdef FD_WDDM
      if (dedicate_info && dedicate_info->buffer != VK_NULL_HANDLE &&
          export_info && (export_info->handleTypes & VK_EXTERNAL_MEMORY_HANDLE_TYPE_OPAQUE_WIN32_KMT_BIT))
         alloc_flags |= TU_BO_ALLOC_EXTERNAL_BUFFER;
#endif""", "Mark dedicated KMT buffer exports")
    msm = vulkan / "tu_knl_drm_msm.cc"
    replace_once(msm, '#ifdef FD_WDDM\n#include <windows.h>',
                 '#ifdef FD_WDDM\n#include <windows.h>\n#include "drm/wddm/topazgpu_escape.h"',
                 "Use shared WDDM GEM flags")
    private = "   if (!(flags & TU_BO_ALLOC_SHAREABLE))"
    replace_once(msm, private,
                 """   if ((flags & TU_BO_ALLOC_EXTERNAL_BUFFER) && (msm_flags & MSM_BO_WC))
      msm_flags |= TOPAZGPU_GEM_F_EXTERNAL_WC;
""" + private, "Request WC backing for noncached external buffers")


def apply(root: Path) -> None:
    fd = root / "src/freedreno"
    # Keep Mesa's A7xx Gen 2 feature table and 1.5 MiB GMEM for this exact chip.
    replace_once(fd / "common/freedreno_devices.py",
                 'GPUId(chip_id=0xffff43030B00, name="FD735")',
                 'GPUId(chip_id=0xffff43030B00, name="FD732")',
                 "SM7675 GPU name")
    drm = fd / "drm/wddm/fd_wddm.c"
    for path, prefix in ((drm, 'strcpy(rpath, '), (drm, 'return strdup('),
                         (fd / "vulkan/tu_knl.cc", 'ARRAY_SIZE(device->fd_path), ')):
        replace_once(path, prefix + '"wddm://adreno740"', prefix + '"wddm://adreno732"',
                     "Adreno 732 render node")
    replace_once(drm, '"qcom,adreno-740.0"', '"qcom,adreno-732.0"', "SM7675 platform bus")
    external_buffers(fd / "vulkan")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesa_root", type=Path)
    apply(parser.parse_args().mesa_root)
