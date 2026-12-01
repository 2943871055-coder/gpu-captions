# -*- coding: utf-8 -*-
"""确认当前默认输出设备，以及各 loopback 设备的实际能量。"""
import io
import sys

sys.path.insert(0, r"D:\apps\GPUCaptions")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import numpy as np
import soundcard as sc

print("=== 默认扬声器 ===")
try:
    spk = sc.default_speaker()
    print("  name =", spk.name)
    print("  id   =", spk.id)
except Exception as e:
    print("  失败:", e)

print("\n=== 所有扬声器 ===")
names = []
for s in sc.all_speakers():
    names.append(s.name)
    print("  -", s.name)

print("\n=== 每个设备试录 1.5 秒（看实际能量）===")
for name in names:
    try:
        mic = sc.get_microphone(id=str(name), include_loopback=True)
        with mic.recorder(samplerate=16000, blocksize=1600) as dev:
            peak = 0.0
            tot = 0.0
            for _ in range(15):
                d = dev.record(numframes=1600)
                a = np.abs(np.asarray(d, dtype=np.float32))
                peak = max(peak, float(a.max()))
                tot += float(a.mean())
            tot /= 15
        flag = "有声" if peak > 0.01 else "静音"
        print("  %-50s peak=%.4f mean=%.5f  %s" % (name[:50], peak, tot, flag))
    except Exception as e:
        print("  %-50s 失败: %r" % (name[:50], e))
