#!/usr/bin/env python3
"""Set the SM7675 WDDM device identity after applying the common Mesa overlay."""
import argparse
from pathlib import Path

from apply_turnip_27 import replace_once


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesa_root", type=Path)
    apply(parser.parse_args().mesa_root)
