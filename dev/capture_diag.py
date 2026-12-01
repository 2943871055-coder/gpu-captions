# -*- coding: utf-8 -*-
"""实测 loopback 采集连续性与块时长。

目的：确认「吐字变慢」是不是因为采集停摆（换设备 / 重连期间音频被丢弃）。
输出每个 block 的到达时刻、长度、峰值，以及最大的间隔空洞。
"""
import io
import sys
import time

sys.path.insert(0, r"D:\apps\GPUCaptions")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import numpy as np
import soundcard as sc

import runner

SR = runner.SR
BLK = max(160, int(SR * runner.BLOCK_SECONDS))
print("SR=%d  BLOCK_SECONDS=%.3f  每块 %d 样本 (%.1f ms)"
      % (SR, runner.BLOCK_SECONDS, BLK, BLK / SR * 1000))
print("WIN_SECONDS=%s  WIN_FRAMES=%s  PARTIAL_EVERY=%s  PARTIAL_MIN_SECONDS=%s"
      % (getattr(runner, "WIN_SECONDS", "?"), getattr(runner, "WIN_FRAMES", "?"),
         getattr(runner, "PARTIAL_EVERY", "?"),
         getattr(runner, "PARTIAL_MIN_SECONDS", "?")))
print("END_SILENCE=%s" % getattr(runner, "END_SILENCE", "?"))

name = runner.pick_loopback()
print("\n选中的设备:", name)

mic = sc.get_microphone(id=str(name), include_loopback=True)
gaps = []
lens = []
peaks = []
t_prev = None
t0 = time.perf_counter()

print("\n采集 15 秒...")
with mic.recorder(samplerate=SR, blocksize=BLK) as dev:
    while time.perf_counter() - t0 < 15.0:
        t = time.perf_counter()
        d = dev.record(numframes=BLK)
        if d.shape[1] > 1:
            d = d.mean(axis=1, keepdims=True)
        m = d.reshape(-1).astype(np.float32)
        lens.append(len(m))
        peaks.append(float(np.abs(m).max()) if len(m) else -1.0)
        if t_prev is not None:
            gaps.append((t - t_prev) * 1000)
        t_prev = t

el = time.perf_counter() - t0
print("实际耗时 %.2fs，块数 %d，理论块数 %.0f"
      % (el, len(lens), el / runner.BLOCK_SECONDS))
print("块长: min=%d max=%d 零长块=%d"
      % (min(lens), max(lens), sum(1 for x in lens if x == 0)))
if gaps:
    a = np.array(gaps)
    print("块间隔 ms: 中位 %.1f  90分位 %.1f  最大 %.1f"
          % (np.median(a), np.percentile(a, 90), a.max()))
    slow = int((a > runner.BLOCK_SECONDS * 1000 * 1.5).sum())
    print("超时块(>1.5倍) %d 个，累计多等 %.1f ms" % (slow, (a[a > BLK / SR * 1000 * 1.5]).sum() if slow else 0))
p = np.array(peaks)
print("峰值: 中位 %.4f  最大 %.4f  全零块 %d/%d"
      % (np.median(p), p.max(), int((p < 1e-4).sum()), len(p)))
