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
    allocate = section(tu, "   uint32_t gem_handle;\n#ifdef FD_WDDM", "   if (ret) {")
    hints = section(drm, "void\nfd_wddm_set_no_vidmm_hint(",
                    "_Static_assert(sizeof(struct topazgpu_wait_scanout_idle_v2)")
    freedreno = section(bo, "   if (flags & FD_BO_SCANOUT)", "   if (flags & FD_BO_GPUREADONLY)")
    policy = section(drm, "   if (!k || !k->vidmmReady || !gn)", "   uint64_t aligned =")
    source = HARNESS.replace("/* Turnip */", turnip).replace("/* Freedreno */", freedreno)
    source = source.replace("/* policy */", policy)
    source = source.replace("/* allocate */", allocate).replace("/* hints */", hints)
    with tempfile.TemporaryDirectory() as folder:
        binary = Path(folder) / "vidmm"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O2", "-Wall", "-Wextra",
                        "-Werror", "-x", "c", "-", "-o", binary], input=source, text=True, check=True)
        subprocess.run([binary], check=True)


HARNESS = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

#define FD_WDDM 1
#define TU_BO_ALLOC_SHAREABLE (1u << 0)
#define TU_BO_ALLOC_IMPLICIT_SYNC (1u << 1)
#define FD_BO_SHARED (1u << 4)
#define FD_BO_SCANOUT (1u << 5)
#define MSM_BO_NO_SHARE 4u
#define MSM_BO_SCANOUT 1u
#define TOPAZGPU_GEM_F_VIDMM_SHELL (1u << 31)

struct kmt { unsigned vidmmReady; uint64_t vidmmMinBytes; };
struct gem { uint64_t size; uint32_t flags; };
static _Thread_local int tls_no_vidmm_hint;
/* hints */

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

static int expect_depth, alloc_result;
static int msm_common_gem_new(int fd, uint64_t size, unsigned flags, uint32_t *handle)
{
    struct kmt ctx = {1, 65536};
    struct gem g = {size, flags};
    assert(fd == 1 && tls_no_vidmm_hint == expect_depth);
    assert(use_normal_gem(&ctx, &g, 0) == (expect_depth != 0));
    *handle = 17;
    return alloc_result;
}

static int new_bo(unsigned flags)
{
    struct device { int fd; } device = {1}, *dev = &device;
    uint64_t size = 65536;
    unsigned msm_flags = turnip(flags);
    /* allocate */
    return ret;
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
    for (int outer = 0; outer <= 1; ++outer) {
        if (outer) fd_wddm_set_no_vidmm_hint(1);
        for (unsigned flags = 0; flags <= 3; ++flags) {
            expect_depth = outer + (flags != 0);
            for (alloc_result = 0; alloc_result >= -1; --alloc_result) {
                assert(new_bo(flags) == alloc_result);
                assert(tls_no_vidmm_hint == outer);
            }
        }
        fd_wddm_set_no_vidmm_hint(0);
        assert(tls_no_vidmm_hint == 0);
    }
    puts("PASS: private VidMm and shareable GEM lifetime policy");
    return 0;
}
"""

if __name__ == "__main__":
    main()
