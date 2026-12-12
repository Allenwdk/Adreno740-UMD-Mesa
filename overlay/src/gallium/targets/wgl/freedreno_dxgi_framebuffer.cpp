// SPDX-License-Identifier: MIT
// Experimental Gallium-owned linear scanout buffers for the A740 present-only UMD.
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_5.h>
#include <new>

#include "pipe/p_context.h"
#include "pipe/p_screen.h"
#include "util/u_debug.h"
#include "util/u_inlines.h"
#include "stw_pixelformat.h"
#include "stw_winsys.h"
#include "a740_wsi_shell.h"

extern "C" bool fd_wddm_export_scanout(pipe_resource *, uint32_t *, uint32_t *,
                                       uint32_t *, uint32_t *);

namespace {
constexpr unsigned count = 3;
constexpr GUID factory1_id =
   {0x770aae78, 0xf26f, 0x4dba, {0xa8, 0x29, 0x25, 0x3c, 0x83, 0xd1, 0xb3, 0x87}};
constexpr GUID factory5_id =
   {0x7632e1f5, 0xee65, 0x4dca, {0x87, 0xfd, 0x84, 0xcd, 0x75, 0xf8, 0x83, 0x8d}};

struct ShellBinding {
   PFN_A740D11SetWsiShell set;
   ShellBinding(PFN_A740D11SetWsiShell fn, A740WsiShellHook *hook) : set(fn) { set(hook); }
   ~ShellBinding() { set(nullptr); }
};

struct Slot {
   pipe_resource *resource;
   bool presented;
};

struct Framebuffer : stw_winsys_framebuffer {
   pipe_screen *screen;
   HWND window;
   int fd;
   DXGI_FORMAT format;
   HMODULE dxgi, d3d11, umd;
   IDXGISwapChain *chain;
   ID3D11Device *device;
   ID3D11DeviceContext *context;
   UINT flags;
   A740WsiShellHook shell;
   Slot slots[count];
   unsigned acquired; // count means no outstanding acquisition
   bool lost, occluded;

   LONG current()
   {
      return InterlockedCompareExchange(reinterpret_cast<volatile LONG *>(&shell.current_slot), 0, 0);
   }

   void release_device()
   {
      if (chain) chain->Release();
      if (context) context->Release();
      if (device) device->Release();
      chain = nullptr;
      context = nullptr;
      device = nullptr;
   }

   void release_slots()
   {
      for (unsigned i = 0; i < count; ++i) {
         if (slots[i].presented)
            fd_wddm_wait_scanout_idle(fd, shell.gem_bo[i], 25);
         pipe_resource_reference(&slots[i].resource, nullptr);
         slots[i].presented = false;
      }
   }

   ~Framebuffer()
   {
      release_device();
      release_slots();
      if (umd) FreeLibrary(umd);
      if (d3d11) FreeLibrary(d3d11);
      if (dxgi) FreeLibrary(dxgi);
   }

   IDXGIAdapter1 *find_adapter()
   {
      LUID luid;
      if (fd_wddm_get_luid(fd, &luid.LowPart, &luid.HighPart) < 0)
         return nullptr;
      auto create = reinterpret_cast<decltype(&CreateDXGIFactory1)>(
         GetProcAddress(dxgi, "CreateDXGIFactory1"));
      IDXGIFactory1 *factory = nullptr;
      if (!create || FAILED(create(factory1_id, reinterpret_cast<void **>(&factory))))
         return nullptr;

      IDXGIFactory5 *features = nullptr;
      if (SUCCEEDED(factory->QueryInterface(factory5_id, reinterpret_cast<void **>(&features)))) {
         BOOL tearing = FALSE;
         if (SUCCEEDED(features->CheckFeatureSupport(DXGI_FEATURE_PRESENT_ALLOW_TEARING,
                                                      &tearing, sizeof(tearing))) && tearing)
            flags = DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING;
         features->Release();
      }
      IDXGIAdapter1 *adapter = nullptr;
      for (UINT i = 0; SUCCEEDED(factory->EnumAdapters1(i, &adapter)); ++i) {
         DXGI_ADAPTER_DESC1 desc = {};
         if (SUCCEEDED(adapter->GetDesc1(&desc)) &&
             desc.AdapterLuid.LowPart == luid.LowPart && desc.AdapterLuid.HighPart == luid.HighPart)
            break;
         adapter->Release();
         adapter = nullptr;
      }
      factory->Release();
      return adapter;
   }

   bool create_chain()
   {
      const wchar_t *name = sizeof(void *) == 4 ? L"adreno740_d3d11umd_x86.dll"
                                                : L"adreno740_d3d11umd.dll";
      umd = LoadLibraryExW(name, nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
      d3d11 = LoadLibraryExW(L"d3d11.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
      dxgi = LoadLibraryExW(L"dxgi.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
      if (!umd || !d3d11 || !dxgi)
         return false;
      auto set_shell = reinterpret_cast<PFN_A740D11SetWsiShell>(
         GetProcAddress(umd, "A740D11SetWsiShell"));
      auto create = reinterpret_cast<decltype(&D3D11CreateDeviceAndSwapChain)>(
         GetProcAddress(d3d11, "D3D11CreateDeviceAndSwapChain"));
      if (!set_shell || !create)
         return false;
      IDXGIAdapter1 *adapter = find_adapter();
      if (!adapter)
         return false;

      DXGI_SWAP_CHAIN_DESC desc = {};
      desc.BufferCount = count;
      desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
      desc.BufferDesc.Width = shell.width;
      desc.BufferDesc.Height = shell.height;
      desc.BufferDesc.Format = format;
      desc.SampleDesc.Count = 1;
      desc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
      desc.Windowed = TRUE;
      desc.OutputWindow = window;
      const D3D_FEATURE_LEVEL levels[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0};
      HRESULT hr;
      for (;;) {
         desc.Flags = flags;
         shell.alloc_cursor = 0;
         shell.current_slot = 0;
         {
            ShellBinding binding(set_shell, &shell);
            hr = create(adapter, D3D_DRIVER_TYPE_UNKNOWN, nullptr, 0, levels, 2,
                        D3D11_SDK_VERSION, &desc, &chain, &device, nullptr, &context);
         }
         if (SUCCEEDED(hr) || !flags)
            break;
         release_device();
         flags = 0;
      }
      adapter->Release();
      return SUCCEEDED(hr) && chain && device && shell.alloc_cursor == shell.bo_count;
   }

   bool configure(pipe_context *pipe, const pipe_resource &source)
   {
      if (!source.width0 || !source.height0)
         return chain != nullptr;
      if (chain) {
         pipe_fence_handle *fence = nullptr;
         pipe->flush(pipe, &fence, 0);
         bool done = fence && screen->fence_finish(screen, pipe, fence, 500000000ULL);
         if (fence)
            screen->fence_reference(screen, &fence, nullptr);
         if (!done)
            return false;
      }

      pipe_resource templ = {};
      templ.target = PIPE_TEXTURE_2D;
      templ.format = source.format;
      templ.width0 = source.width0;
      templ.height0 = source.height0;
      templ.array_size = templ.depth0 = 1;
      templ.nr_samples = templ.nr_storage_samples = 1;
      templ.usage = PIPE_USAGE_DEFAULT;
      templ.bind = PIPE_BIND_RENDER_TARGET | PIPE_BIND_SAMPLER_VIEW | PIPE_BIND_LINEAR |
                   PIPE_BIND_SHARED | PIPE_BIND_SCANOUT;
      if (!screen->is_format_supported(screen, templ.format, templ.target, 1, 1, templ.bind))
         return false;

      A740WsiShellHook next = {};
      next.magic = A740_WSI_SHELL_MAGIC;
      next.version = A740_WSI_SHELL_VERSION;
      next.struct_size = sizeof(next);
      next.width = templ.width0;
      next.height = templ.height0;
      next.bo_count = count;
      pipe_resource *resources[count] = {};
      for (unsigned i = 0; i < count; ++i) {
         resources[i] = screen->resource_create(screen, &templ);
         uint32_t pitch, size, offset;
         if (!resources[i] ||
             !fd_wddm_export_scanout(resources[i], &next.gem_bo[i], &pitch, &size, &offset) ||
             (i && (pitch != next.pitch || size != next.size || offset != next.bo_offset))) {
            for (auto &res : resources)
               pipe_resource_reference(&res, nullptr);
            return false;
         }
         next.pitch = pitch;
         next.size = size;
         next.bo_offset = offset;
      }

      // Keep both generations alive while the runtime changes allocations.
      // On failure retire the device before dropping either set of BOs.
      A740WsiShellHook old = shell;
      shell = next;
      bool ok = chain ? SUCCEEDED(chain->ResizeBuffers(count, next.width, next.height, format, flags))
                      : create_chain();
      if (!ok || shell.alloc_cursor != shell.bo_count) {
         release_device();
         shell = old;
         for (auto &res : resources)
            pipe_resource_reference(&res, nullptr);
         return false;
      }
      for (unsigned i = 0; i < count; ++i) {
         if (slots[i].presented)
            fd_wddm_wait_scanout_idle(fd, old.gem_bo[i], 25);
         pipe_resource_reference(&slots[i].resource, nullptr);
         slots[i] = {resources[i], false};
      }
      acquired = count;
      occluded = false;
      return true;
   }
};

bool acquire_back(stw_winsys_framebuffer *base, pipe_resource **out)
{
   auto *fb = static_cast<Framebuffer *>(base);
   LONG index = fb->current();
   if (fb->lost || !fb->chain || index < 0 || unsigned(index) >= count ||
       (fb->acquired != count && fb->acquired != unsigned(index)))
      return false;
   Slot &slot = fb->slots[index];
   if (slot.presented) {
      // ABI v1 has only a best-effort idle escape. Direct presentation
      // stays opt-in until the KMD can return a checked release result.
      fd_wddm_wait_scanout_idle(fb->fd, fb->shell.gem_bo[index], 25);
      if (fb->current() != index)
         return false;
      slot.presented = false;
   }
   fb->acquired = index;
   pipe_resource_reference(out, slot.resource);
   return true;
}

bool present_resource(stw_winsys_framebuffer *base, pipe_resource *resource, int interval)
{
   auto *fb = static_cast<Framebuffer *>(base);
   unsigned index = fb->acquired;
   if (fb->lost || !fb->chain || index >= count || fb->current() != LONG(index) ||
       resource != fb->slots[index].resource || !IsWindow(fb->window))
      return false;
   if (fb->occluded) {
      HRESULT test = fb->chain->Present(0, DXGI_PRESENT_TEST);
      if (test != S_OK) {
         fb->lost = FAILED(test);
         return false;
      }
      fb->occluded = false;
   }
   UINT sync = interval < 0 ? 1 : interval > 4 ? 4 : interval;
   BOOL fullscreen = TRUE;
   UINT flags = 0;
   if (!sync && (fb->flags & DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING) &&
       SUCCEEDED(fb->chain->GetFullscreenState(&fullscreen, nullptr)) && !fullscreen)
      flags = DXGI_PRESENT_ALLOW_TEARING;
   HRESULT hr = fb->chain->Present(sync, flags);
   if (hr != S_OK) {
      fb->occluded = hr == DXGI_STATUS_OCCLUDED;
      fb->lost = FAILED(hr) && hr != DXGI_ERROR_WAS_STILL_DRAWING;
      return false;
   }
   fb->slots[index].presented = true;
   fb->acquired = count;
   return true;
}
} // namespace

extern "C" stw_winsys_framebuffer *
freedreno_wgl_create_framebuffer(pipe_screen *screen, HWND window, int pixel_format)
{
   if (!debug_get_bool_option("A740_FD_DIRECT_SCANOUT", false) || !IsWindow(window))
      return nullptr;
   auto *info = stw_pixelformat_get_info(pixel_format);
   if (!info || !(info->pfd.dwFlags & PFD_DOUBLEBUFFER) ||
       !(info->pfd.dwFlags & PFD_DRAW_TO_WINDOW) ||
       (info->pfd.dwFlags & (PFD_SUPPORT_GDI | PFD_SWAP_COPY | PFD_SWAP_EXCHANGE)))
      return nullptr;
   DXGI_FORMAT format;
   switch (info->stvis.color_format) {
   case PIPE_FORMAT_B8G8R8A8_UNORM:
   case PIPE_FORMAT_B8G8R8A8_SRGB:
   case PIPE_FORMAT_B8G8R8X8_UNORM:
      format = DXGI_FORMAT_B8G8R8A8_UNORM;
      break;
   case PIPE_FORMAT_R8G8B8A8_UNORM:
   case PIPE_FORMAT_R8G8B8A8_SRGB:
      format = DXGI_FORMAT_R8G8B8A8_UNORM;
      break;
   default:
      return nullptr;
   }

   auto *fb = new (std::nothrow) Framebuffer{};
   if (!fb)
      return nullptr;
   fb->screen = screen;
   fb->window = window;
   fb->format = format;
   fb->fd = screen->get_screen_fd(screen);
   fb->acquired = count;
   fb->direct_scanout = true;
   fb->acquire_back = acquire_back;
   fb->present_resource = present_resource;
   fb->destroy = [](stw_winsys_framebuffer *base, pipe_context *) {
      delete static_cast<Framebuffer *>(base);
   };
   fb->resize = [](stw_winsys_framebuffer *base, pipe_context *pipe, pipe_resource *templ) {
      auto *fb = static_cast<Framebuffer *>(base);
      fb->direct_scanout = !fb->lost && fb->configure(pipe, *templ);
   };
   return fb;
}
