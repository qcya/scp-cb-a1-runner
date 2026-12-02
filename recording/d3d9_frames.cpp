// Optional 32-bit Direct3D 9 bridge for the private replay executable.
// The game calls CBGrabFrame before Flip. No desktop surface is sampled.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d9.h>
#include <cstdio>
#include <cstring>
#include <vector>
#if __has_include(<nvEncodeAPI.h>)
#include <d3d11.h>
#include <dxgi.h>
#include <wrl/client.h>
#include <nvEncodeAPI.h>
#define CB_HAS_NVENC
#endif

namespace {
IDirect3DDevice9* device;
IDirect3DSurface9* staging;
IDirect3DSurface9* reduced;
D3DSURFACE_DESC staging_desc{};
UINT output_width, output_height;
HANDLE pipe = INVALID_HANDLE_VALUE;
std::vector<unsigned char> rows;

using CreateDevice = HRESULT (STDMETHODCALLTYPE *)(IDirect3D9*, UINT, D3DDEVTYPE, HWND, DWORD,
                                                   D3DPRESENT_PARAMETERS*, IDirect3DDevice9**);
using CreateDeviceEx = HRESULT (STDMETHODCALLTYPE *)(IDirect3D9Ex*, UINT, D3DDEVTYPE, HWND, DWORD,
                                                     D3DPRESENT_PARAMETERS*, D3DDISPLAYMODEEX*, IDirect3DDevice9Ex**);
CreateDevice native_create;
CreateDeviceEx native_create_ex;

void keep_device(IDirect3DDevice9* created) {
    if (staging) {
        staging->Release();
        staging = nullptr;
    }
    if (reduced) {
        reduced->Release();
        reduced = nullptr;
    }
    device = created;
}

HRESULT STDMETHODCALLTYPE make_device(IDirect3D9* api, UINT adapter, D3DDEVTYPE type, HWND window,
                                     DWORD flags, D3DPRESENT_PARAMETERS* params, IDirect3DDevice9** output) {
    const HRESULT result = native_create(api, adapter, type, window, flags, params, output);
    if (SUCCEEDED(result)) keep_device(*output);
    return result;
}

HRESULT STDMETHODCALLTYPE make_device_ex(IDirect3D9Ex* api, UINT adapter, D3DDEVTYPE type, HWND window,
                                        DWORD flags, D3DPRESENT_PARAMETERS* params,
                                        D3DDISPLAYMODEEX* mode, IDirect3DDevice9Ex** output) {
    const HRESULT result = native_create_ex(api, adapter, type, window, flags, params, mode, output);
    if (SUCCEEDED(result)) keep_device(*output);
    return result;
}

template<class Function>
bool watch_slot(void** slot, Function replacement, Function& original) {
    if (*slot == reinterpret_cast<void*>(replacement)) return true;
    DWORD previous;
    if (!VirtualProtect(slot, sizeof(*slot), PAGE_READWRITE, &previous)) return false;
    original = reinterpret_cast<Function>(*slot);
    *slot = reinterpret_cast<void*>(replacement);
    DWORD ignored;
    VirtualProtect(slot, sizeof(*slot), previous, &ignored);
    return true;
}

bool open_pipe(const D3DSURFACE_DESC& format, const char* codec) {
    char key[80]{};
    FILE* file = nullptr;
    if (fopen_s(&file,"CB-render-pipe.txt","r")) return false;
    const bool read = fscanf_s(file,"%48[0-9a-f]",key,static_cast<unsigned>(sizeof(key))) == 1;
    fclose(file);
    if (!read || strlen(key)!=32) return false;
    char name[MAX_PATH];
    sprintf_s(name,"\\\\.\\pipe\\scp-a1-render-%s",key);
    pipe = CreateNamedPipeA(name,PIPE_ACCESS_OUTBOUND | FILE_FLAG_FIRST_PIPE_INSTANCE,
                           PIPE_TYPE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
                           1,1024*1024,0,0,nullptr);
    if (pipe==INVALID_HANDLE_VALUE) return false;
    FILE* ready = nullptr;
    if (fopen_s(&ready,"CB-render-ready.tsv","w")) return false;
    fprintf(ready,"%u\t%u\t%s\n",format.Width,format.Height,codec);
    fclose(ready);
    return ConnectNamedPipe(pipe,nullptr) || GetLastError()==ERROR_PIPE_CONNECTED;
}

bool send_frame(const void* data, DWORD bytes) {
    DWORD written = 0;
    return WriteFile(pipe,data,bytes,&written,nullptr) && written==bytes;
}

void read_sizes(const D3DSURFACE_DESC& native) {
    output_width = native.Width;
    output_height = native.Height;
    FILE* file = nullptr;
    if (fopen_s(&file,"CB-render-pipe.txt","r")) return;
    char key[80]{};
    unsigned width = 0, height = 0;
    const int entries = fscanf_s(file,"%48[0-9a-f]%u%u",key,static_cast<unsigned>(sizeof(key)),&width,&height);
    fclose(file);
    if (entries==3 && width>0 && height>0 && !(width%2) && !(height%2) &&
        width<=native.Width && height<=native.Height) {
        output_width = width;
        output_height = height;
    }
}

#ifdef CB_HAS_NVENC
class GpuVideo {
public:
    bool start(const D3DSURFACE_DESC& desc, IDirect3DSurface9* back) {
        if (!create_shared_texture(desc) || !copy_pixels(back)) return false;
        HMODULE library = LoadLibraryExW(L"nvEncodeAPI.dll",nullptr,LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (!library) return false;
        using CreateApi = NVENCSTATUS (NVENCAPI *)(NV_ENCODE_API_FUNCTION_LIST*);
        const auto create = reinterpret_cast<CreateApi>(GetProcAddress(library,"NvEncodeAPICreateInstance"));
        api_.version = NV_ENCODE_API_FUNCTION_LIST_VER;
        if (!create || !ok(create(&api_),"load")) return false;
        NV_ENC_OPEN_ENCODE_SESSION_EX_PARAMS session{};
        session.version = NV_ENC_OPEN_ENCODE_SESSION_EX_PARAMS_VER;
        session.apiVersion = NVENCAPI_VERSION;
        session.deviceType = NV_ENC_DEVICE_TYPE_DIRECTX;
        session.device = encode_device_;
        if (!ok(api_.nvEncOpenEncodeSessionEx(&session,&handle_),"session")) return false;

        NV_ENC_PRESET_CONFIG preset{};
        preset.version = NV_ENC_PRESET_CONFIG_VER;
        preset.presetCfg.version = NV_ENC_CONFIG_VER;
        const auto tune = NV_ENC_TUNING_INFO_ULTRA_LOW_LATENCY;
        if (!ok(api_.nvEncGetEncodePresetConfigEx(handle_,NV_ENC_CODEC_H264_GUID,NV_ENC_PRESET_P1_GUID,tune,&preset),"preset")) return false;
        auto& config = preset.presetCfg;
        config.gopLength = 120;
        config.frameIntervalP = 1;
        config.rcParams.rateControlMode = NV_ENC_PARAMS_RC_CONSTQP;
        config.rcParams.constQP = {17,17,17};
        config.encodeCodecConfig.h264Config.idrPeriod = config.gopLength;
        config.encodeCodecConfig.h264Config.repeatSPSPPS = 1;
        NV_ENC_INITIALIZE_PARAMS init{};
        init.version = NV_ENC_INITIALIZE_PARAMS_VER;
        init.encodeGUID = NV_ENC_CODEC_H264_GUID;
        init.presetGUID = NV_ENC_PRESET_P1_GUID;
        init.encodeWidth = init.darWidth = width_;
        init.encodeHeight = init.darHeight = height_;
        init.frameRateNum = 60;
        init.frameRateDen = 1;
        init.enablePTD = 1;
        init.tuningInfo = tune;
        init.encodeConfig = &config;
        if (!ok(api_.nvEncInitializeEncoder(handle_,&init),"init")) return false;

        NV_ENC_REGISTER_RESOURCE resource{};
        resource.version = NV_ENC_REGISTER_RESOURCE_VER;
        resource.resourceType = NV_ENC_INPUT_RESOURCE_TYPE_DIRECTX;
        resource.resourceToRegister = encode_texture_;
        resource.width = width_;
        resource.height = height_;
        resource.bufferFormat = NV_ENC_BUFFER_FORMAT_ARGB;
        resource.bufferUsage = NV_ENC_INPUT_IMAGE;
        if (!ok(api_.nvEncRegisterResource(handle_,&resource),"register")) return false;
        resource_ = resource.registeredResource;
        NV_ENC_CREATE_BITSTREAM_BUFFER buffer{};
        buffer.version = NV_ENC_CREATE_BITSTREAM_BUFFER_VER;
        if (!ok(api_.nvEncCreateBitstreamBuffer(handle_,&buffer),"bitstream")) return false;
        output_ = buffer.bitstreamBuffer;
        return true;
    }

    bool encode(IDirect3DSurface9* back) {
        if (!copy_pixels(back)) return false;
        NV_ENC_MAP_INPUT_RESOURCE map{};
        map.version = NV_ENC_MAP_INPUT_RESOURCE_VER;
        map.registeredResource = resource_;
        if (!ok(api_.nvEncMapInputResource(handle_,&map),"map")) return false;
        NV_ENC_PIC_PARAMS frame{};
        frame.version = NV_ENC_PIC_PARAMS_VER;
        frame.inputBuffer = map.mappedResource;
        frame.bufferFmt = map.mappedBufferFmt;
        frame.inputWidth = width_;
        frame.inputHeight = height_;
        frame.outputBitstream = output_;
        frame.pictureStruct = NV_ENC_PIC_STRUCT_FRAME;
        frame.inputTimeStamp = frame_++;
        bool written = false;
        if (ok(api_.nvEncEncodePicture(handle_,&frame),"encode")) {
            NV_ENC_LOCK_BITSTREAM packet{};
            packet.version = NV_ENC_LOCK_BITSTREAM_VER;
            packet.outputBitstream = output_;
            if (ok(api_.nvEncLockBitstream(handle_,&packet),"lock")) {
                written = packet.bitstreamSizeInBytes>0 && send_frame(packet.bitstreamBufferPtr,packet.bitstreamSizeInBytes);
                api_.nvEncUnlockBitstream(handle_,output_);
            }
        }
        api_.nvEncUnmapInputResource(handle_,map.mappedResource);
        return written;
    }

    void close() {
        if (output_) api_.nvEncDestroyBitstreamBuffer(handle_,output_);
        if (resource_) api_.nvEncUnregisterResource(handle_,resource_);
        if (handle_) api_.nvEncDestroyEncoder(handle_);
        if (encode_texture_) encode_texture_->Release();
        if (encode_device_) encode_device_->Release();
        if (complete_) complete_->Release();
        if (target_) target_->Release();
        if (shared_) shared_->Release();
        output_ = nullptr;
        resource_ = nullptr;
        handle_ = nullptr;
        target_ = nullptr;
        shared_ = nullptr;
        complete_ = nullptr;
        encode_texture_ = nullptr;
        encode_device_ = nullptr;
    }

private:
    bool create_shared_texture(const D3DSURFACE_DESC& desc);
    bool copy_pixels(IDirect3DSurface9* back);

    static bool ok(NVENCSTATUS result,const char* step) {
        if (result==NV_ENC_SUCCESS) return true;
        FILE* file = nullptr;
        if (!fopen_s(&file,"CB-render-nvenc.tsv","w")) {
            fprintf(file,"%s\t%d\n",step,result);
            fclose(file);
        }
        return false;
    }

    NV_ENCODE_API_FUNCTION_LIST api_{};
    void* handle_ = nullptr;
    NV_ENC_REGISTERED_PTR resource_ = nullptr;
    NV_ENC_OUTPUT_PTR output_ = nullptr;
    IDirect3DSurface9* target_ = nullptr;
    IDirect3DTexture9* shared_ = nullptr;
    IDirect3DQuery9* complete_ = nullptr;
    ID3D11Texture2D* encode_texture_ = nullptr;
    ID3D11Device* encode_device_ = nullptr;
    unsigned width_ = 0, height_ = 0;
    unsigned long long frame_ = 0;
};

bool GpuVideo::create_shared_texture(const D3DSURFACE_DESC& desc) {
    using Microsoft::WRL::ComPtr;
    ComPtr<IDirect3D9> factory9;
    ComPtr<IDirect3D9Ex> factory9ex;
    D3DDEVICE_CREATION_PARAMETERS creation{};
    LUID luid{};
    if (FAILED(device->GetDirect3D(&factory9)) || FAILED(factory9.As(&factory9ex)) ||
        FAILED(device->GetCreationParameters(&creation)) || FAILED(factory9ex->GetAdapterLUID(creation.AdapterOrdinal,&luid)))
        return false;
    ComPtr<IDXGIFactory1> factory11;
    if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory11)))) return false;
    ComPtr<IDXGIAdapter1> adapter;
    for (UINT i=0; SUCCEEDED(factory11->EnumAdapters1(i,&adapter)); ++i) {
        DXGI_ADAPTER_DESC1 desc11{};
        if (SUCCEEDED(adapter->GetDesc1(&desc11)) &&
            desc11.AdapterLuid.LowPart==luid.LowPart && desc11.AdapterLuid.HighPart==luid.HighPart) break;
        adapter.Reset();
    }
    if (!adapter || FAILED(D3D11CreateDevice(adapter.Get(),D3D_DRIVER_TYPE_UNKNOWN,nullptr,0,
                                              nullptr,0,D3D11_SDK_VERSION,&encode_device_,nullptr,nullptr))) return false;
    width_ = desc.Width;
    height_ = desc.Height;
    HANDLE shared_handle = nullptr;
    return SUCCEEDED(device->CreateTexture(width_,height_,1,D3DUSAGE_RENDERTARGET,D3DFMT_A8R8G8B8,
                                           D3DPOOL_DEFAULT,&shared_,&shared_handle)) &&
           SUCCEEDED(shared_->GetSurfaceLevel(0,&target_)) &&
           SUCCEEDED(device->CreateQuery(D3DQUERYTYPE_EVENT,&complete_)) &&
           SUCCEEDED(encode_device_->OpenSharedResource(shared_handle,IID_PPV_ARGS(&encode_texture_)));
}

bool GpuVideo::copy_pixels(IDirect3DSurface9* back) {
    if (FAILED(device->StretchRect(back,nullptr,target_,nullptr,D3DTEXF_LINEAR)) || FAILED(complete_->Issue(D3DISSUE_END)))
        return false;
    const ULONGLONG deadline = GetTickCount64()+1000;
    HRESULT result;
    do {
        result = complete_->GetData(nullptr,0,D3DGETDATA_FLUSH);
        if (result!=S_FALSE) return result==S_OK;
        SwitchToThread();
    } while (GetTickCount64()<deadline);
    return false;
}

GpuVideo gpu;
bool use_gpu = false;
#endif
}

extern "C" __declspec(dllexport) int __cdecl CBInstallRender(const void*, int, void*, int) {
    IDirect3D9Ex* api = nullptr;
    if (FAILED(Direct3DCreate9Ex(D3D_SDK_VERSION,&api))) return -1;
    // A device is created by the game's engine after this call. Both factory
    // methods are supported because the engine can also use the base interface.
    void** vtable = *reinterpret_cast<void***>(api);
    const bool installed = watch_slot(vtable+16,&make_device,native_create)
                        && watch_slot(vtable+20,&make_device_ex,native_create_ex);
    api->Release();
    return installed ? 1 : -2;
}

extern "C" __declspec(dllexport) int __cdecl CBGrabFrame(const void*, int, void*, int) {
    if (!device) return -1;
    IDirect3DSurface9* back = nullptr;
    if (FAILED(device->GetBackBuffer(0,0,D3DBACKBUFFER_TYPE_MONO,&back))) return -2;
    D3DSURFACE_DESC desc{};
    HRESULT hr = back->GetDesc(&desc);
    if (FAILED(hr) || (desc.Format!=D3DFMT_X8R8G8B8 && desc.Format!=D3DFMT_A8R8G8B8)) {
        back->Release();
        return -3;
    }
    if (!output_width) read_sizes(desc);
    const bool scaling = desc.Width!=output_width || desc.Height!=output_height;
    desc.Width = output_width;
    desc.Height = output_height;
#ifdef CB_HAS_NVENC
    if (pipe==INVALID_HANDLE_VALUE) {
        use_gpu = gpu.start(desc,back);
        if (!use_gpu) gpu.close();
    }
    if (use_gpu) {
        const bool encoded = (pipe!=INVALID_HANDLE_VALUE || open_pipe(desc,"h264")) && gpu.encode(back);
        back->Release();
        return encoded ? 1 : -9;
    }
#endif
    if (scaling) {
        if (!reduced && FAILED(device->CreateRenderTarget(desc.Width,desc.Height,desc.Format,D3DMULTISAMPLE_NONE,
                                                           0,FALSE,&reduced,nullptr))) {
            back->Release();
            return -10;
        }
        hr = device->StretchRect(back,nullptr,reduced,nullptr,D3DTEXF_LINEAR);
        back->Release();
        back = nullptr;
        if (FAILED(hr)) return -10;
    }
    if (!staging || desc.Width!=staging_desc.Width || desc.Height!=staging_desc.Height || desc.Format!=staging_desc.Format) {
        if (staging) staging->Release();
        staging = nullptr;
        hr = device->CreateOffscreenPlainSurface(desc.Width,desc.Height,desc.Format,D3DPOOL_SYSTEMMEM,&staging,nullptr);
        if (FAILED(hr)) {
            if (back) back->Release();
            return -4;
        }
        staging_desc = desc;
    }
    hr = device->GetRenderTargetData(back ? back : reduced,staging);
    if (back) back->Release();
    if (FAILED(hr)) return -5;
    if (pipe==INVALID_HANDLE_VALUE && !open_pipe(desc,"bgr0")) return -6;
    D3DLOCKED_RECT pixels{};
    if (FAILED(staging->LockRect(&pixels,nullptr,D3DLOCK_READONLY))) return -7;
    const auto* base = static_cast<const unsigned char*>(pixels.pBits);
    const DWORD stride = desc.Width*4;
    if (pixels.Pitch!=static_cast<INT>(stride)) {
        rows.resize(stride*desc.Height);
        for (UINT y=0; y<desc.Height; ++y) memcpy(rows.data()+stride*y,base+pixels.Pitch*y,stride);
        base = rows.data();
    }
    const bool wrote = send_frame(base,stride*desc.Height);
    staging->UnlockRect();
    return wrote ? 1 : -8;
}
