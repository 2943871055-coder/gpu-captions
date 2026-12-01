# -*- coding: utf-8 -*-
"""验证 silero VAD 在低音量（有线耳机 1/100 音量）下是否还能判句。

如果 VAD 也被音量击穿，那连 final 都不会出现，用户看到的是「彻底没字」，
而不只是「慢」。这个测试把两种音量分别过一遍 VAD，比较判出的句数。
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


def vad_segments(x, threshold=0.45, end_sil=runner.END_SILENCE):
    cfg = sherpa_onnx.VadModelConfig()
    cfg.silero_vad.model = runner.VAD_MODEL
    cfg.silero_vad.threshold = threshold
    cfg.silero_vad.min_silence_duration = end_sil
    cfg.silero_vad.min_speech_duration = 0.25
    cfg.sample_rate = SR
    cfg.num_threads = 1
    vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=30)

    blk = int(SR * runner.BLOCK_SECONDS)
    n = len(x) // blk
    for i in range(n):
        vad.accept_waveform(x[i * blk:(i + 1) * blk])
    # 冲尾
    vad.accept_waveform(np.zeros(int(SR * 0.8), dtype=np.float32))

    segs = []
    while not vad.empty():
        s = vad.front
        segs.append((s.start / SR, (s.start + len(s.samples)) / SR))
        vad.pop()
    return segs, vad


print("VAD 模型:", runner.VAD_MODEL)
print("sample 时长 %.2fs peak=%.4f" % (len(pcm) / SR, np.abs(pcm).max()))

for gain, label in [(1.0, "无线 1x"), (0.1, "1/10"),
                    (0.01, "有线 1/100"), (0.03, "1/33")]:
    x = pcm * gain
    segs, vad = vad_segments(x)
    print("\n%-12s peak=%.5f  判出 %d 句" % (label, np.abs(x).max(), len(segs)))
    for st, en in segs[:6]:
        print("    [%6.2f - %6.2f] %.2fs" % (st, en, en - st))

print("\n=== 纯静音 ===")
segs, _ = vad_segments(np.zeros(SR * 5, dtype=np.float32))
print("静音判出 %d 句（应为 0）" % len(segs))
