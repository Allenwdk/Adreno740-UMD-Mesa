#!/usr/bin/env python3
"""Compile the applied Turnip/Freedreno flags and VidMm eligibility checks together."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


def section(source: str, start: str, end: str) -> str:
    offset = source.index(start)
    return source[offset:source.index(end, offset)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesa_root", type=Path)
    fd = parser.parse_args().mesa_root / "src/freedreno"
    tu = (fd / "vulkan/tu_knl_drm_msm.cc").read_text()
    bo = (fd / "drm/msm/msm_bo.c").read_text()
    drm = (fd / "drm/wddm/fd_wddm.c").read_text()
    turnip = section(tu, "#ifdef FD_WDDM\n   if (!(flags & TU_BO_ALLOC_SHAREABLE))",
                     "   uint32_t gem_handle;")
    freedreno = section(bo, "   if (flags & FD_BO_SCANOUT)", "   if (flags & FD_BO_GPUREADONLY)")
    policy = section(drm, "   if (!k || !k->vidmmReady || !gn)", "   uint64_t aligned =")
    source = HARNESS.replace("/* Turnip */", turnip).replace("/* Freedreno */", freedreno)
    source = source.replace("/* policy */", policy)
    with tempfile.TemporaryDirectory() as folder:
        binary = Path(folder) / "vidmm"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O2", "-Wall", "-Wextra",
                        "-Werror", "-x", "c", "-", "-o", binary], input=source, text=True, check=True)
        subprocess.run([binary], check=True)


HARNESS = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

#define FD_WDDM 1
#define TU_BO_ALLOC_SHAREABLE (1u << 0)
#define FD_BO_SHARED (1u << 4)
#define FD_BO_SCANOUT (1u << 5)
#define MSM_BO_NO_SHARE 4u
#define MSM_BO_SCANOUT 1u
#define TOPAZGPU_GEM_F_VIDMM_SHELL (1u << 31)

struct kmt { unsigned vidmmReady; uint64_t vidmmMinBytes; };
struct gem { uint64_t size; uint32_t flags; };

static unsigned turnip(unsigned flags)
{
    unsigned msm_flags = 0;
    /* Turnip */
    return msm_flags;
}

static unsigned freedreno(unsigned flags)
{
    unsigned msm_flags = 0;
    /* Freedreno */
    return msm_flags;
}

static int use_normal_gem(struct kmt *k, struct gem *gn, unsigned tls_scanout_hint)
{
    /* policy */
    return 0;
}

int main(void)
{
    struct kmt ctx = {1, 65536};
    /* A shared 352x352 BGRA surface is over the VidMm size threshold. */
    struct gem g = {352u * 352u * 4u, turnip(TU_BO_ALLOC_SHAREABLE)};
    assert(use_normal_gem(&ctx, &g, 0));
    g.flags = freedreno(FD_BO_SHARED);
    assert(use_normal_gem(&ctx, &g, 0));
    g.flags = freedreno(FD_BO_SCANOUT);
    assert(g.flags == MSM_BO_SCANOUT && use_normal_gem(&ctx, &g, 0));
    g.flags = turnip(0);
    assert(g.flags == MSM_BO_NO_SHARE && !use_normal_gem(&ctx, &g, 0));
    assert(use_normal_gem(&ctx, &g, 1));
    g.flags = freedreno(0);
    assert(g.flags == MSM_BO_NO_SHARE && !use_normal_gem(&ctx, &g, 0));
    g.flags |= MSM_BO_SCANOUT;
    assert(use_normal_gem(&ctx, &g, 0));
    g.flags = MSM_BO_NO_SHARE | TOPAZGPU_GEM_F_VIDMM_SHELL;
    assert(use_normal_gem(&ctx, &g, 0));
    g.flags = MSM_BO_NO_SHARE;
    g.size = ctx.vidmmMinBytes - 1;
    assert(use_normal_gem(&ctx, &g, 0));
    g.size++;
    assert(!use_normal_gem(&ctx, &g, 0));
    g.size = 0x20000000;
    assert(!use_normal_gem(&ctx, &g, 0));
    g.size++;
    assert(use_normal_gem(&ctx, &g, 0));
    g.size = ctx.vidmmMinBytes;
    ctx.vidmmReady = 0;
    assert(use_normal_gem(&ctx, &g, 0));
    puts("PASS: private VidMm and shareable GEM lifetime policy");
    return 0;
}
"""

if __name__ == "__main__":
    main()
