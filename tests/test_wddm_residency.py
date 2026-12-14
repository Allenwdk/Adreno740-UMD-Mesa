#!/usr/bin/env python3
"""Exercise the applied WDDM paging code with a reference-counting KMT model."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from test_wddm_vidmm import section


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesa_root", type=Path)
    root = parser.parse_args().mesa_root
    drm = (root / "src/freedreno/drm/wddm/fd_wddm.c").read_text()
    types = section(drm, "typedef struct _A740_D3DDDI_MAKERESIDENT", "typedef struct _A740_D3DKMT_LOCK2")
    types += section(drm, "typedef struct _A740_D3DKMT_WAITFORSYNCHRONIZATIONOBJECTFROMCPU",
                     "typedef struct _A740_D3DKMT_TRIMNOTIFICATION")
    types += section(drm, "struct fd_wddm_vidmm_bo {", "struct fd_wddm_lock_entry {")
    code = section(drm, "static bool\nfd_wddm_vidmm_wait_fence(", "static uint64_t\nfd_wddm_vidmm_evict_idle_locked")
    code += section(drm, "static bool\nfd_wddm_vidmm_acquire_locked(", "/* Returns 0 on VidMm")
    source = HARNESS.replace("/* types */", types).replace("/* paging */", code)
    with tempfile.TemporaryDirectory() as folder:
        binary = Path(folder) / "residency"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O1", "-Wall", "-Wextra",
                        "-Werror", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        "-x", "c", "-", "-o", binary], input=source, text=True, check=True)
        subprocess.run([binary], check=True)


HARNESS = r"""
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t D3DKMT_HANDLE, UINT;
typedef uint64_t UINT64;
typedef void *HANDLE;
typedef int32_t NTSTATUS;
#define NT_SUCCESS(s) ((s) >= 0)
/* types */

struct drm_msm_gem_submit_bo { unsigned handle; };
struct fd_wddm_kmt_ctx {
    unsigned hDevice, hPagingQueue, hPagingSync;
    uint64_t *pagingFenceVa;
    NTSTATUS (*pfnMakeResident)(A740_D3DDDI_MAKERESIDENT *);
    NTSTATUS (*pfnEvict)(A740_D3DKMT_EVICT *);
    NTSTATUS (*pfnWaitSyncFromCpu)(A740_D3DKMT_WAITFORSYNCHRONIZATIONOBJECTFROMCPU *);
};
static unsigned calls, evictions, waits, yields, timers, fail_acquire, fail_evict, fail_wait;
static uint64_t waited, completed;
static struct fd_wddm_vidmm_bo table[302];
static int refs[302];

static NTSTATUS acquire(A740_D3DDDI_MAKERESIDENT *r)
{
    assert(r->hPagingQueue == 9 && r->NumAllocations <= 256);
    calls++;
    if (fail_acquire) return -1;
    for (unsigned i = 0; i < r->NumAllocations; ++i)
        assert(++refs[r->AllocationList[i]] == 1);
    r->PagingFenceValue = 30;
    return 0x103; /* STATUS_PENDING */
}
static NTSTATUS evict(A740_D3DKMT_EVICT *e)
{
    assert(e->hDevice == 7);
    evictions++;
    if (fail_evict) return -1;
    for (unsigned i = 0; i < e->NumAllocations; ++i)
        assert(--refs[e->AllocationList[i]] == 0);
    return 0;
}
static NTSTATUS wait_fence(A740_D3DKMT_WAITFORSYNCHRONIZATIONOBJECTFROMCPU *w)
{
    assert(w->hDevice == 7 && w->ObjectCount == 1 && w->ObjectHandleArray[0] == 11);
    waited = w->FenceValueArray[0];
    waits++;
    return fail_wait ? -1 : 0;
}
static struct fd_wddm_kmt_ctx ctx = {7, 9, 11, &completed, acquire, evict, wait_fence};
static void fd_wddm_vidmm_ensure_idle_timer(struct fd_wddm_kmt_ctx *k)
{
    assert(k == &ctx);
    timers++;
}
static struct fd_wddm_vidmm_bo *fd_wddm_vidmm_get(struct fd_wddm_kmt_ctx *k,
                                                  uint32_t h, bool create)
{
    assert(k == &ctx && !create);
    return h < 302 ? &table[h] : NULL;
}
static uint64_t GetTickCount64(void) { return 400; }
static void SwitchToThread(void) { yields++; }
/* paging */

int main(void)
{
    struct drm_msm_gem_submit_bo bos[605] = {{0}};
    for (unsigned i = 1; i <= 301; ++i) {
        table[i].hAlloc = i;
        bos[i * 2 - 1].handle = bos[i * 2].handle = i;
    }
    bos[603].handle = 1;
    bos[604].handle = 9999;
    table[1].mapFence = 43;
    table[300].mapFence = 52;
    fail_acquire = 1;
    assert(!fd_wddm_vidmm_make_resident_one_locked(&ctx, &table[1]));
    assert(!evictions && !waits && !refs[1]);
    fail_acquire = 0;
    fail_wait = 1;
    assert(!fd_wddm_vidmm_make_resident_submit_locked(&ctx, bos, 605, false));
    assert(evictions == 1 && waits == 1 && waited == 43);
    for (unsigned i = 1; i <= 301; ++i) assert(!refs[i] && !table[i].resident);
    assert(!fd_wddm_vidmm_make_resident_one_locked(&ctx, &table[1]));
    assert(evictions == 2 && !refs[1] && table[1].mapFence == 43);
    fail_evict = 1;
    assert(!fd_wddm_vidmm_make_resident_one_locked(&ctx, &table[1]));
    assert(evictions == 3 && refs[1] && table[1].mapFence == 43);
    unsigned before = calls;
    assert(!fd_wddm_vidmm_make_resident_submit_locked(&ctx, bos, 605, true));
    assert(calls == before && waited == 43);
    fail_wait = fail_evict = 0;
    assert(fd_wddm_vidmm_make_resident_submit_locked(&ctx, bos, 605, true));
    assert(calls == before + 2 && waited == 52 && timers);
    for (unsigned i = 1; i <= 301; ++i) {
        assert(refs[i] == 1 && table[i].resident && !table[i].mapFence);
        assert(table[i].lastUsedMs == 400);
    }
    before = calls;
    assert(fd_wddm_vidmm_make_resident_submit_locked(&ctx, bos, 605, true));
    assert(yields == 1 && calls == before);
    assert(fd_wddm_vidmm_make_resident_one_locked(&ctx, &table[1]));
    assert(calls == before);
    completed = 90;
    before = waits;
    assert(fd_wddm_vidmm_wait_fence(&ctx, 90) && waits == before);
    ctx.hPagingSync = 0;
    assert(!fd_wddm_vidmm_wait_fence(&ctx, 91));
    puts("PASS: 301 allocations, duplicate submit, fence wait, rollback and retry");
    return 0;
}
"""

if __name__ == "__main__":
    main()
