"""查默认播放设备的原生混音格式（WASAPI GetMixFormat），纯 ctypes，无第三方依赖。

为什么要查：如果设备原生是 48kHz，而我们按 16kHz 打开 loopback，
Windows 音频引擎（audiodg）就得在实时线程里重采样 —— 机器吃力时会丢帧，
人耳听到破音。实测 16k 采集时 audiodg CPU 从 0% 升到 14~15%，48k 时保持 0%。

输出纯 ASCII。
"""
import ctypes
from ctypes import (
    wintypes as w, POINTER, byref, c_void_p, c_uint32, c_uint16, c_long, c_ubyte,
)


class GUID(ctypes.Structure):
    _fields_ = [("d1", c_uint32), ("d2", c_uint16), ("d3", c_uint16),
                ("d4", c_ubyte * 8)]


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [("wFormatTag", c_uint16), ("nChannels", c_uint16),
                ("nSamplesPerSec", c_uint32), ("nAvgBytesPerSec", c_uint32),
                ("nBlockAlign", c_uint16), ("wBitsPerSample", c_uint16),
                ("cbSize", c_uint16)]


ole32 = ctypes.WinDLL("ole32")
ole32.CLSIDFromString.argtypes = [w.LPCWSTR, POINTER(GUID)]
ole32.CLSIDFromString.restype = c_long
ole32.CoCreateInstance.argtypes = [POINTER(GUID), c_void_p, c_uint32,
                                   POINTER(GUID), POINTER(c_void_p)]
ole32.CoCreateInstance.restype = c_long
ole32.CoInitialize.argtypes = [c_void_p]
ole32.CoInitialize.restype = c_long


def guid(s):
    g = GUID()
    ole32.CLSIDFromString(s, byref(g))
    return g


CLSID_MMDeviceEnumerator = guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
IID_IMMDeviceEnumerator = guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
IID_IAudioClient = guid("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")

HRESULT = c_long


def vcall(pthis, index, restype, argtypes, *args):
    """手工调 COM 虚表第 index 个方法。"""
    vtbl = ctypes.cast(pthis, POINTER(POINTER(c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)
    fn = proto(vtbl[index])
    return fn(pthis, *args)


def main():
    hr = ole32.CoInitialize(None)
    p_enum = c_void_p()
    hr = ole32.CoCreateInstance(byref(CLSID_MMDeviceEnumerator), None, 1,
                               byref(IID_IMMDeviceEnumerator), byref(p_enum))
    if hr != 0:
        print("CoCreateInstance failed hr=0x%08X" % (hr & 0xFFFFFFFF))
        return

    for flow, fname in ((0, "render-out"), (1, "capture-in")):
        p_dev = c_void_p()
        hr = vcall(p_enum, 4, HRESULT, [c_uint32, c_uint32, POINTER(c_void_p)],
                   flow, 1, byref(p_dev))
        if hr != 0:
            print("%s GetDefaultAudioEndpoint hr=0x%08X" % (fname, hr & 0xFFFFFFFF))
            continue
        p_act = c_void_p()
        # IMMDevice: 0..2 IUnknown, 3 Activate, 4 OpenPropertyStore,
        # 5 GetId, 6 GetState —— 别写成 0（0 是 QueryInterface）
        hr = vcall(p_dev, 3, HRESULT,
                   [POINTER(GUID), c_uint32, c_void_p, POINTER(c_void_p)],
                   byref(IID_IAudioClient), 1, None, byref(p_act))
        if hr != 0:
            print("%s Activate hr=0x%08X" % (fname, hr & 0xFFFFFFFF))
            continue
        p_mix = POINTER(WAVEFORMATEX)()
        hr = vcall(p_act, 8, HRESULT, [POINTER(POINTER(WAVEFORMATEX))],
                   byref(p_mix))
        if hr != 0:
            print("%s GetMixFormat hr=0x%08X" % (fname, hr & 0xFFFFFFFF))
            continue
        f = p_mix.contents
        print("%-11s tag=%d channels=%d rate=%d bits=%d blockalign=%d"
              % (fname, f.wFormatTag, f.nChannels, f.nSamplesPerSec,
                 f.wBitsPerSample, f.nBlockAlign))


if __name__ == "__main__":
    main()
