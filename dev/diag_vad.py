# -*- coding: utf-8 -*-
"""VAD 自查：确认分段样本非空，并打印每句长度。

用法（在 D:\\ProgramData\\GPUCaptions 下）：
    python dev\\diag_vad.py

这个脚本专门守着一条坑：sherpa_onnx 的 vad.pop() 会清空该段音频，
所以 seg.samples 必须在 pop() 之前取。若打印出「pop 后长度=0」，
说明谁又把顺序写反了。
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import numpy as np
import sherpa_onnx

import runner

pcm = np.load(os.path.join(BASE, "sample.npy")).astype(np.float32)
cfg = sherpa_onnx.VadModelConfig()
cfg.silero_vad.model = runner.VAD_MODEL
cfg.silero_vad.threshold = 0.45
cfg.silero_vad.min_silence_duration = 0.5
cfg.silero_vad.min_speech_duration = 0.25
cfg.sample_rate = runner.SR

vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=30)
BLOCK = int(runner.SR * 0.2)
n = 0
for i in range(0, len(pcm) - BLOCK, BLOCK):
    vad.accept_waveform(pcm[i:i + BLOCK])
    while not vad.empty():
        seg = vad.front
        before = len(seg.samples)                  # 正确：pop 之前取
        vad.pop()
        after = len(seg.samples)                   # 错的位置，这里恒为 0
        n += 1
        print("第 %d 段：pop 前 %.2fs（正确），pop 后 %.2fs（错读会得到这个）" %
              (n, before / runner.SR, after / runner.SR))
print("共 %d 段。若「pop 前」都是 0，说明模型或音频不对。" % n)
