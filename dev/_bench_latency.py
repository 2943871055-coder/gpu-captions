# -*- coding: utf-8 -*-
"""临时诊断 13：拆解首字延迟的四个等待点。

时间线：
  t0  音频块到达采集循环
  t1  VAD 判定「有语音」
  t2  音频攒够 PARTIAL_MIN_SECONDS（当前 1.2s 门槛）
  t3  推理开始
  t4  推理结束 -> 消息发出
  t5  UI 收到并渲染

量出每段的耗时，才能知道该动哪一个。
"""
import os
import sys
import time

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

import numpy as np

import runner
from engine import Recognizer

pcm_all = np.load(os.path.join(BASE, "sample.npy")).astype(np.float32)
SR = runner.SR
LEAD = 1.5
BLOCK = int(SR * 0.2)

model = runner.MODEL_FP32
rec = Recognizer(model, runner.TOKENS, runner.MVN, threads=1,
                 provider="DmlExecutionProvider", frames=runner.WIN_FRAMES)
rec.warmup()

marks = []
t_open = [None]


def fake_send(msg):
    if "partial" in msg:
        marks.append(("send_partial", time.time(), msg["partial"]))
    elif "final" in msg:
        marks.append(("send_final", time.time(), msg["final"]))


runner.send = fake_send

# 记录推理起止
_infer = []
_orig = rec.run


def timed(pcm, frames=None):
    t = time.time()
    try:
        return _orig(pcm, frames)
    finally:
        _infer.append((time.time(), time.time() - t))


rec.run = timed

# 记录采集循环里每个块的处理时刻
_block_t = []
_orig_pick = runner.pick_cut


def blocks():
    n = int(LEAD / 0.2)
    pos = 0
    t0 = time.time()
    while pos < len(pcm_all):
        b = pcm_all[pos:pos + BLOCK]
        pos += BLOCK
        if len(b) < BLOCK:
            b = np.pad(b, (0, BLOCK - len(b)))
        if len(_block_t) == n:
            t_open[0] = time.time()
        _block_t.append(time.time())
        ahead = t0 + pos / SR - time.time()
        if ahead > 0:
            time.sleep(ahead)
        yield b


runner.capture_loop(runner.Worker(rec), 0, blocks=blocks())

print("\n=== 各段耗时 ===", flush=True)
if _infer:
    inf = _infer[0]
    print("推理耗时        %.3fs" % inf[1], flush=True)
    print("推理结束 - 开口 %.3fs" % (inf[0] - t_open[0]), flush=True)
if marks:
    print("消息发出 - 开口 %.3fs" % (marks[0][1] - t_open[0]), flush=True)
    print("消息发出 - 推理结束 %.3fs" % (marks[0][1] - _infer[0][0]), flush=True)
print("首块处理时刻 - 开口 %.3fs" % (_block_t[len(_block_t) // 2] - t_open[0]
                                    if len(_block_t) > 1 else 0), flush=True)
print("\n=== 推理调用列表（相对开口）===")
for t0i, dt in _infer:
    print("  %+.3fs  耗时 %.3fs" % (t0i - t_open[0], dt), flush=True)
