# -*- coding: utf-8 -*-
"""验证解决方向：进 VAD 之前做音量归一化（AGC），低音量设备是否恢复正常。

思路：silero VAD 和 SenseVoice 都是在正常录音电平上训练的。有线耳机这一路
只有无线耳机的 1/100 电平，直接喂进去 VAD 判不出句、模型也会吐垃圾。
所以在「进 VAD 之前」统一把电平拉到目标峰值，而不是靠调低静音阈值硬凑。
"""
import io
import sys

sys.path.insert(0, r"D:\apps\GPUCaptions")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import numpy as np
import sherpa_onnx

import runner

SR = runner.SR
pcm = np.load(r"D:\apps\GPUCaptions\sample.npy").astype(np.float32)


def vad_count(x):
    cfg = sherpa_onnx.VadModelConfig()
    cfg.silero_vad.model = runner.VAD_MODEL
    cfg.silero_vad.threshold = 0.45
    cfg.silero_vad.min_silence_duration = runner.END_SILENCE
    cfg.silero_vad.min_speech_duration = 0.25
    cfg.sample_rate = SR
    cfg.num_threads = 1
    vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=30)
    blk = int(SR * runner.BLOCK_SECONDS)
    n = len(x) // blk
    for i in range(n):
        vad.accept_waveform(x[i * blk:(i + 1) * blk])
    vad.accept_waveform(np.zeros(int(SR * 0.8), dtype=np.float32))
    segs = []
    while not vad.empty():
        segs.append(vad.front.start / SR)
        vad.pop()
    return len(segs)


print("=== A. 现状：直接喂，低音量 VAD 全盲 ===")
for g, label in [(1.0, "无线1x"), (0.1, "1/10"), (0.01, "有线1/100"),
                 (0.033, "1/33")]:
    print("  %-12s peak=%.5f  VAD 判出 %d 句"
          % (label, np.abs(pcm * g).max(), vad_count(pcm * g)))

print("\n=== B. AGC 归一化后：低音量应该恢复到无线水平 ===")


def normalize(x, target_peak=0.25, min_peak=1e-4):
    """把整段电平拉到目标峰值（简单峰值归一化，用于验证方向）。"""
    p = float(np.abs(x).max())
    if p < min_peak:
        return x
    return x * (target_peak / p)


for g, label in [(1.0, "无线1x"), (0.1, "1/10"), (0.01, "有线1/100"),
                 (0.033, "1/33"), (0.003, "1/333")]:
    x = pcm * g
    y = normalize(x)
    print("  %-12s peak %.5f -> %.3f   VAD 判出 %d 句"
          % (label, np.abs(x).max(), np.abs(y).max(), vad_count(y)))

print("\n=== C. 归一化不能把真静音放大成语音 ===")
sil = np.zeros(SR * 5, dtype=np.float32)
print("  纯零 -> VAD %d 句（应为 0）" % vad_count(normalize(sil)))
tiny = np.random.randn(SR * 5).astype(np.float32) * 1e-5
print("  极低噪声 peak=%.2e -> VAD %d 句（应为 0，靠 min_peak 拦住）"
      % (np.abs(tiny).max(), vad_count(normalize(tiny))))
