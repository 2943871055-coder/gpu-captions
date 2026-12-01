# -*- coding: utf-8 -*-
"""确认有线耳机 loopback 能否录到声音：主动播放一段音再录。

不外放：用 winmm 的 PSR 或直接写静音设备？——不行，必须有声音输出才能测 loopback。
这里用最低音量播放 1 秒 440Hz 正弦，音量压到 3%，测完立刻停。
"""
import io
import math
import sys
import threading
import time
import wave

sys.path.insert(0, r"D:\apps\GPUCaptions")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import numpy as np
import soundcard as sc

SR = 16000
DUR = 1.5
WAV = r"D:\apps\GPUCaptions\dev\_tone.wav"

# 1. 生成 440Hz 正弦 wav
n = int(SR * DUR)
t = np.arange(n) / SR
sig = (0.05 * np.sin(2 * math.pi * 440 * t) * 32767).astype(np.int16)
with wave.open(WAV, "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(sig.tobytes())

# 2. 后台播放
import winsound
th = threading.Thread(
    target=lambda: winsound.PlaySound(WAV, winsound.SND_FILENAME | winsound.SND_ASYNC),
    daemon=True)
th.start()
time.sleep(0.15)

# 3. 每个设备录 1 秒
print("=== 播放 440Hz 时的 loopback 能量 ===")
for name in [s.name for s in sc.all_speakers()]:
    try:
        mic = sc.get_microphone(id=str(name), include_loopback=True)
        with mic.recorder(samplerate=SR, blocksize=1600) as dev:
            peak = 0.0
            for _ in range(10):
                d = dev.record(numframes=1600)
                peak = max(peak, float(np.abs(np.asarray(d, dtype=np.float32)).max()))
        print("  %-52s peak=%.4f  %s" %
              (name[:52], peak, "有声" if peak > 0.01 else "静音"))
    except Exception as e:
        print("  %-52s 失败: %r" % (name[:52], e))

winsound.PlaySound(None, winsound.SND_PURGE)
print("\n默认扬声器:", sc.default_speaker().name)
