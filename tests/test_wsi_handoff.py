#!/usr/bin/env python3
"""Exercise the applied Win32 WSI presenter with an in-memory DXGI swapchain."""
from pathlib import Path
import argparse
import os
import subprocess
import tempfile

from test_wddm_present import function


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesa", type=Path)
    src = parser.parse_args().mesa / "src"
    wddm = src / "freedreno/drm/wddm"
    win = src / "vulkan/wsi/wsi_common_win32.cpp"
    code = MODEL + function(wddm / "fd_wddm.c", "fd_wddm_wsi_present_ready")
    code += function(wddm / "fd_wddm.c", "scanout_v2_escape")
    code += function(win, "wsi_win32_record_present") + function(win, "wsi_win32_reclaim_flags")
    code += function(win, "wsi_win32_matches") + function(win, "wsi_win32_d3d11_present_exec")
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "wsi-handoff"
        subprocess.run([os.environ.get("CXX", "c++"), "-std=c++20", "-O2", "-Wall",
                        "-Wextra", "-Werror", "-I", str(wddm), "-x", "c++", "-", "-o", exe],
                       input=code + CASES, text=True, check=True)
        subprocess.run([exe], check=True)


MODEL = r"""
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cerrno>
#include <cstring>
#include "topazgpu_escape.h"
using VkResult = int;
using HRESULT = int;
using UINT = unsigned;
enum { VK_SUCCESS, VK_ERROR_DEVICE_LOST, VK_ERROR_OUT_OF_DATE_KHR, VK_TIMEOUT,
       VK_PRESENT_MODE_FIFO_KHR, VK_PRESENT_MODE_IMMEDIATE_KHR, VK_PRESENT_MODE_MAILBOX_KHR,
       VK_SYNC_WAIT_COMPLETE, VK_SYNC_WAIT_PENDING, DXGI_PRESENT_TEST, DXGI_STATUS_OCCLUDED,
       DXGI_ERROR_DEVICE_REMOVED, DXGI_ERROR_DEVICE_RESET, DXGI_ERROR_INVALID_CALL,
       DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING=32, DXGI_PRESENT_ALLOW_TEARING=64, S_OK=0 };
struct payload { unsigned flags=0, syncobj=93; };
struct vk_fence { payload permanent; payload *temporary=nullptr; };
struct a740_present { unsigned image_index; uint64_t present_serial; vk_fence *fence; unsigned gem_bo, mode; };
static int phase, rc, wait_rc, releases, presents, wait_mode;
static bool retry;
static uint32_t slot;
static constexpr uint64_t serial=0x100000001ULL;
struct DXGI_FRAME_STATISTICS { UINT PresentCount; };
static int lock_depth;
static void EnterCriticalSection(int *) {assert(!lock_depth++);}
static void LeaveCriticalSection(int *) {assert(!--lock_depth);}
struct dxgi {
    UINT latest=1, displayed=0;
    int stats_rc=S_OK;
    int GetLastPresentCount(UINT *id) {assert(!lock_depth); *id=latest; return S_OK;}
    int GetFrameStatistics(DXGI_FRAME_STATISTICS *s) {
        assert(!lock_depth);
        s->PresentCount=displayed;
        return stats_rc;
    }
    int Present(unsigned interval,unsigned flags) {
        assert(interval==unsigned(wait_mode==VK_SYNC_WAIT_PENDING));
        ++presents;
        if (flags==DXGI_PRESENT_TEST) return DXGI_STATUS_OCCLUDED;
        assert(phase==1 || phase==2);
        if (retry && flags==DXGI_PRESENT_ALLOW_TEARING) return DXGI_ERROR_INVALID_CALL;
        slot=1;
        phase=3;
        return S_OK;
    }
};
struct shell_t { unsigned gem_bo[1]={17}; };
struct wsi_win32_swapchain {
    struct {
        struct { uint64_t present_serial=serial, wddm_serial=serial;
                 vk_fence *wddm_materialized=nullptr; bool wddm_complete=false; } base;
        struct { unsigned gem_bo=17; bool presented=false; } wddm;
    } images[1];
    struct { int device=0; vk_fence *fences[1]={}; unsigned image_count=3; } base;
    struct { bool active=true, async_init=true, occluded=false; int fd=5, async_lock=0;
             struct { uint64_t serial; UINT id; } history[3]={};
             UINT last_id=0, displayed_id=0;
             shell_t *shell=nullptr; dxgi *sc=nullptr; unsigned sc_flags=32; } d3d11;
};
#define VK_FROM_HANDLE(t,n,h) t *n=(h)
#define vk_device_from_handle(x) (&(x))
#define vk_fence_get_active_sync(f) (&(f)->permanent)
#define vk_sync_as_drm_syncobj(s) (s)
#define vk_device_is_lost(d) (*(d))
#define os_time_get_absolute_timeout(t) (t)
#define fd_wddm_trace_begin() 0
#define fd_wddm_trace_end(k,s) ((void)(s))
#define wsi_win32_current_slot(c) slot
#define wsi_win32_get_status(c) VK_SUCCESS
static int vk_sync_wait(int *,payload *,int,int mode,uint64_t) {
    assert(!phase);
    phase=1;
    wait_mode=mode;
    return wait_rc;
}
static int esc(int fd,unsigned nr,topazgpu_wsi_present_ready *req,unsigned size) {
    assert(phase==1 && wait_mode==VK_SYNC_WAIT_COMPLETE);
    assert(fd==5 && nr==0x1009 && size==16);
    assert(req->handle==17 && req->syncobj==93 && req->present_serial==serial);
    ++releases;
    phase=2;
    return rc;
}
using LONG = int;
#define FD_WDDM_BASE 5
static struct { LONG scanout_v2; } fds[1];
#define InterlockedCompareExchange(p,a,b) __sync_val_compare_and_swap(p,b,a)
#define InterlockedExchange(p,v) (*(p)=(v))
static int tries;
static int esc(int fd,unsigned nr,topazgpu_wait_scanout_idle_v2 *req,unsigned size) {
    assert(fd==5 && nr==0x1007 && size==32 && req->present_serial==serial);
    ++tries;
    if (req->flags & TOPAZGPU_SCANOUT_F_DXGI_REPLACED) return -EINVAL;
    assert(req->flags==TOPAZGPU_SCANOUT_F_POLL_ONLY);
    req->result=TOPAZGPU_SCANOUT_BUSY;
    return 0;
}
"""

CASES = r"""
int main() {
    wsi_win32_swapchain chain{};
    vk_fence fence{};
    shell_t shell{};
    dxgi output;
    chain.base.fences[0]=&fence;
    chain.d3d11.shell=&shell;
    chain.d3d11.sc=&output;
    a740_present job{0,serial,&fence,17,VK_PRESENT_MODE_IMMEDIATE_KHR};
    auto run=[&]() {
        phase=slot=releases=presents=0;
        return wsi_win32_d3d11_present_exec(&chain,job);
    };
    assert(run()==VK_SUCCESS && phase==3 && releases==1 && presents==1);
    auto record=[&](UINT idx,UINT id,UINT visible) {
        auto other=job;
        other.image_index=idx;
        other.present_serial=serial+idx;
        output.latest=id;
        output.displayed=visible;
        wsi_win32_record_present(&chain,other,true);
    };
    record(1,2,1);
    assert(!wsi_win32_reclaim_flags(&chain,0,serial)); // still displayed
    record(2,3,2);
    assert(wsi_win32_reclaim_flags(&chain,0,serial)==TOPAZGPU_SCANOUT_F_DXGI_REPLACED);
    assert(!wsi_win32_reclaim_flags(&chain,0,1));
    assert(!wsi_win32_reclaim_flags(&chain,1,serial+1));
    output.stats_rc=-1;
    record(2,4,3);
    assert(!wsi_win32_reclaim_flags(&chain,0,serial));
    output.stats_rc=S_OK;
    record(0,5,4);
    record(1,7,6);
    assert(!wsi_win32_reclaim_flags(&chain,0,serial)); // missing Present ID
    record(0,UINT32_MAX,UINT32_MAX);
    record(1,0,0); record(2,1,1);
    assert(!wsi_win32_reclaim_flags(&chain,0,serial));
    record(0,2,2);
    record(1,3,4);
    assert(!wsi_win32_reclaim_flags(&chain,0,serial)); // invalid display count
    topazgpu_wait_scanout_idle_v2 req{};
    req.handle=17;
    req.flags=TOPAZGPU_SCANOUT_F_POLL_ONLY|TOPAZGPU_SCANOUT_F_DXGI_REPLACED;
    req.present_serial=serial;
    assert(!scanout_v2_escape(5,&req) && fds[0].scanout_v2==1 && tries==2);
    assert(req.result==TOPAZGPU_SCANOUT_BUSY && !lock_depth);
    output.latest=1; output.displayed=0;
    retry=true;
    assert(run()==VK_SUCCESS && releases==1 && presents==2);
    retry=false;
    job.mode=VK_PRESENT_MODE_MAILBOX_KHR;
    rc=-38;
    assert(run()==VK_SUCCESS && releases==1 && presents==1);
    rc=-22;
    assert(run()==VK_ERROR_OUT_OF_DATE_KHR && releases==1 && !presents);
    rc=0;
    job.mode=VK_PRESENT_MODE_FIFO_KHR;
    assert(run()==VK_SUCCESS && wait_mode==VK_SYNC_WAIT_PENDING && !releases);
    job.mode=VK_PRESENT_MODE_IMMEDIATE_KHR;
    wait_rc=VK_TIMEOUT;
    assert(run()==VK_ERROR_OUT_OF_DATE_KHR && !releases && !presents);
    wait_rc=VK_SUCCESS;
    --job.present_serial;
    assert(run()==VK_ERROR_OUT_OF_DATE_KHR && !phase && !releases && !presents);
    ++job.present_serial;
    fence.temporary=&fence.permanent;
    assert(run()==VK_SUCCESS && !releases);
    fence.temporary=nullptr;
    chain.d3d11.occluded=true;
    assert(run()==VK_SUCCESS && !releases && presents==1);
    puts("PASS: WSI producer, stale jobs, FIFO, occlusion, tearing retry and KMD result");
}
"""

if __name__ == "__main__":
    main()
