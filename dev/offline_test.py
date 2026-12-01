# -*- coding: utf-8 -*-
"""离线跑真实管线：注入音频块，不播放、不出声。

用法（在 D:\\ProgramData\\GPUCaptions 下）：
    python dev\\offline_test.py [重复遍数]

复用 runner.capture_loop，所以测的是线上同一份代码：VAD 判句、切块、GPU 推理、
partial/final 输出、GPU 占空比与 CPU 占用。音频取自 sample.npy（9.2 秒中文）。
"""
import os
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import numpy as np

import runner
from engine import Recognizer

REPS = int(sys.argv[1]) if len(sys.argv) > 1 else 6
pcm_all = np.load(os.path.join(BASE, "sample.npy")).astype(np.float32)
gap = np.zeros(int(0.8 * runner.SR), np.float32)
stream = np.concatenate([np.concatenate([pcm_all, gap]) for _ in range(REPS)])

model = runner.MODEL_FP16 if os.path.exists(runner.MODEL_FP16) else runner.MODEL_FP32
rec = Recognizer(model, runner.TOKENS, runner.MVN, threads=1,
                 provider="DmlExecutionProvider", frames=runner.WIN_FRAMES)
rec.warmup()

busy = {"t": 0.0, "n": 0, "len": 0}
_orig = rec.run


def timed(pcm, frames=None):
    t = time.time()
    try:
        return _orig(pcm, frames)
    finally:
        dt = time.time() - t
        busy["t"] += dt
        busy["n"] += 1
        print("   GPU %5.3fs  %.1fs音频" % (dt, len(np.asarray(pcm)) / runner.SR),
              flush=True)


rec.run = timed

_msgs = []


def fake_send(msg):
    if "partial" in msg:
        print("   预览: %s" % msg["partial"][-40:], flush=True)
    elif "final" in msg:
        print("  ★定稿: %s" % msg["final"], flush=True)
    _msgs.append(msg)


runner.send = fake_send
worker = runner.Worker(rec)
BLOCK = int(runner.SR * 0.2)


def blocks():
    """按 0.2 秒一块、跟随真实时间推进，模拟采集节奏。"""
    pos = 0
    t0 = time.time()
    while pos < len(stream):
        b = stream[pos:pos + BLOCK]
        pos += BLOCK
        if len(b) < BLOCK:
            b = np.pad(b, (0, BLOCK - len(b)))
        ahead = t0 + pos / runner.SR - time.time()
        if ahead > 0:
            time.sleep(ahead)
        yield b


print("模型 %s，窗口 %.1fs，音频 %.1fs" %
      (os.path.basename(model), runner.WIN_SECONDS, len(stream) / runner.SR),
      flush=True)
t0 = time.time()
c0 = time.process_time()
runner.capture_loop(worker, 0, blocks=blocks())
wall = time.time() - t0
cpu = time.process_time() - c0
print("音频 %.1fs，墙钟 %.1fs" % (len(stream) / runner.SR, wall))
print("GPU 调用 %d 次，累计 %.1fs，占空比 %.0f%%，进程 CPU %.1fs（%.0f%% 单核）" %
      (busy["n"], busy["t"], 100 * busy["t"] / max(wall, 0.01),
       cpu, 100 * cpu / max(wall, 0.01)))
print("定稿 %d 句" % sum(1 for m in _msgs if "final" in m))
