# -*- coding: utf-8 -*-
"""端到端延迟测量：开口 -> 第一个字出现在界面。

用法（在 D:\\ProgramData\\GPUCaptions 下）：
    python dev\\latency_test.py

做法：按真实时间喂一段音频（前面先垫 1.5 秒静音，模拟「刚开口」的时刻），
记录每条 partial/final 消息到达的时刻，算出：
    首字延迟 = 第一条 partial 时刻 - 开口时刻
    更新间隔 = 相邻两条 partial 的间隔
    定稿延迟 = final 时刻 - 开口时刻
不出声，纯注入。
"""
import os
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import numpy as np

import runner
from engine import Recognizer

pcm_all = np.load(os.path.join(BASE, "sample.npy")).astype(np.float32)
LEAD = 1.5                      # 开口前的静音
GAP = 0.8
REPS = int(sys.argv[1]) if len(sys.argv) > 1 else 3

model = runner.MODEL_FP32
rec = Recognizer(model, runner.TOKENS, runner.MVN, threads=1,
                 provider="DmlExecutionProvider", frames=runner.WIN_FRAMES)
rec.warmup()

events = []                      # (kind, 相对开口的秒数, 文本)
t_open = [None]


def fake_send(msg):
    if "partial" in msg:
        events.append(("partial", time.time() - t_open[0], msg["partial"]))
    elif "final" in msg:
        events.append(("final", time.time() - t_open[0], msg["final"]))
    elif "status" in msg:
        pass


runner.send = fake_send

stream = np.concatenate([pcm_all, np.zeros(int(GAP * runner.SR), np.float32)] * REPS)
BLOCK = int(runner.SR * 0.2)
lead_blocks = int(LEAD / 0.2)

state = {"i": 0, "t0": None}


def blocks():
    pos = 0
    t0 = time.time()
    while pos < len(stream):
        b = stream[pos:pos + BLOCK]
        pos += BLOCK
        if len(b) < BLOCK:
            b = np.pad(b, (0, BLOCK - len(b)))
        # 开口时刻 = 静音垫完之后第一块语音
        if state["i"] == lead_blocks:
            t_open[0] = time.time()
        state["i"] += 1
        ahead = t0 + pos / runner.SR - time.time()
        if ahead > 0:
            time.sleep(ahead)
        yield b


print("窗口 %.1fs，预览间隔 %.2fs，最小预览 %.1fs" %
      (runner.WIN_SECONDS, runner.PARTIAL_EVERY, runner.PARTIAL_MIN_SECONDS),
      flush=True)
runner.capture_loop(runner.Worker(rec), 0, blocks=blocks())

if not events:
    print("没有事件")
    sys.exit()

first = events[0]
parts = [e for e in events if e[0] == "partial"]
print("\n首字延迟   %.2fs   (%s)" % (first[1], first[2][:26]), flush=True)
if len(parts) > 1:
    gaps = [parts[i + 1][1] - parts[i][1] for i in range(len(parts) - 1)]
    print("更新间隔   最小 %.2fs  最大 %.2fs  平均 %.2fs  (共 %d 次预览)" %
          (min(gaps), max(gaps), sum(gaps) / len(gaps), len(parts)), flush=True)
fin = [e for e in events if e[0] == "final"]
if fin:
    print("定稿延迟   %.2fs   %d 句" % (fin[0][1], len(fin)), flush=True)
print("\n时间线：")
for k, t, txt in events[:18]:
    print("  %+6.2fs %-8s %s" % (t, k, txt[:34]))
