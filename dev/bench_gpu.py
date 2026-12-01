# -*- coding: utf-8 -*-
"""单次推理耗时（GPU）。

用法（在 D:\\ProgramData\\GPUCaptions 下）：
    python dev\\bench_gpu.py

重要：DirectML 在同一个会话里只有**第一个**编译出来的形状是快的；再试第二个
形状，之后所有推理都会退化到 0.9~1.2s（GPU 只有 14% 利用率、CPU 占满）。
所以这里只测 runner 实际在用的那一个形状，别再加 200/400/800 了。
"""
import os
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import numpy as np

import runner
from engine import Recognizer

pcm = np.load(os.path.join(BASE, "sample.npy")).astype(np.float32)
model = os.path.join(BASE, "model", "model.onnx")

t0 = time.time()
rec = Recognizer(model, os.path.join(BASE, "model", "tokens.txt"),
                 os.path.join(BASE, "model", "am.mvn"),
                 threads=1, provider="DmlExecutionProvider",
                 frames=runner.WIN_FRAMES)
print("load %.1fs, providers=%s, 窗口 %.1fs" %
      (time.time() - t0, rec.sess.get_providers(), runner.WIN_SECONDS))

rec.warmup()
for i in range(4):
    t = time.time()
    txt = rec.run(pcm)
    print("  第%d次  %.3fs  -> %s" % (i, time.time() - t, txt[:30]))
