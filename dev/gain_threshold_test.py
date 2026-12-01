# -*- coding: utf-8 -*-
"""验证：有线耳机音量偏低时，0.004 的静音阈值是否把 partial 全部挡掉。

用 sample.npy（昨天无线环境下录的饱满音频）按不同增益缩放，
复现「昨天的音量」和「今天的音量」两种情况，看 runner 的门槛命中情况。
"""
import io
import sys

sys.path.insert(0, r"D:\apps\GPUCaptions")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import numpy as np

import runner

SR = runner.SR
THRESH = 0.004

pcm = np.load(r"D:\apps\GPUCaptions\sample.npy").astype(np.float32)
print("sample.npy 时长 %.2fs  peak=%.4f  mean|.|=%.5f"
      % (len(pcm) / SR, np.abs(pcm).max(), np.abs(pcm).mean()))

BLK = int(SR * runner.BLOCK_SECONDS)


def profile(x, label):
    """按 runner 的规则逐块统计：多少块会被当成静音。"""
    n = len(x) // BLK
    means = np.array([np.abs(x[i * BLK:(i + 1) * BLK]).mean() for i in range(n)])
    peaks = np.array([np.abs(x[i * BLK:(i + 1) * BLK]).max() for i in range(n)])
    muted = int((means < THRESH).sum())
    print("  %-16s 块数 %3d  均值|.|中位 %.5f  峰值中位 %.4f  "
          "被当静音 %3d 块 (%.0f%%)"
          % (label, n, np.median(means), np.median(peaks), muted,
             muted / max(1, n) * 100))
    return muted, n


print("\n=== 不同增益下的「被当静音」比例（阈值 %.3f）===" % THRESH)
for gain, label in [(1.0, "无线 昨天(1x)"),
                    (0.1, "音量 1/10"),
                    (0.01, "有线 今天(1/100)"),
                    (0.02, "有线 今天(1/50)")]:
    profile(pcm * gain, label)

print("\n实测今日有线峰值范围 0.0021~0.0065，"
      "threshold=%.3f 正好压在它上面。" % THRESH)
print("\n=== 结论 ===")
g = 0.01
x = pcm * g
n = len(x) // BLK
means = np.array([np.abs(x[i * BLK:(i + 1) * BLK]).mean() for i in range(n)])
print("在 1/100 音量下，%.0f%% 的块 mean|.| < %.3f，"
      "runner.py:593 会全部 continue —— 一个 partial 都不会发。"
      % ((means < THRESH).sum() / n * 100, THRESH))
print("用户看到的就只剩 VAD 判句后的 final，所以「吐字明显变慢」。")
