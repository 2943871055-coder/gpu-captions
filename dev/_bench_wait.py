# -*- coding: utf-8 -*-
"""临时诊断 20：CPU 那 0.21s 里，有多少是「等 GPU」而不是「真 CPU 算」。

方法：推理过程中采样线程的 CPU 时间 vs 墙钟。
  墙钟 > CPU  → 大部分时间在等 GPU（阻塞/自旋），此时「多线程并行推理」能提吞吐
  墙钟 ≈ CPU  → CPU 在真算（dispatch 慢），并行没用
再测两个线程同时推理同一会话，看墙钟能否重叠。
"""
import os
import sys
import threading
import time

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

import numpy as np
import onnxruntime as ort

import engine as E

MODEL = os.path.join(BASE, "model", "model.onnx")
pcm = np.load(os.path.join(BASE, "sample.npy")).astype(np.float32)


def build():
    so = ort.SessionOptions()
    so.log_severity_level = 3
    so.enable_mem_pattern = False
    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    so.intra_op_num_threads = 1
    so.inter_op_num_threads = 1
    so.add_session_config_entry("session.intra_op.allow_spinning", "0")
    so.add_session_config_entry("session.inter_op.allow_spinning", "0")
    so.add_session_config_entry("ep.dml.enable_cpu_sync_spinning", "0")
    r = E.Recognizer.__new__(E.Recognizer)
    r.shift, r.var = E.parse_mvn(os.path.join(BASE, "model", "am.mvn"))
    r.tokens = {}
    with open(os.path.join(BASE, "model", "tokens.txt"), encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split(" ")
            if len(p) >= 2:
                r.tokens[int(p[1])] = p[0]
    r.lang_id = np.array([3], np.int32)
    r.itn_id = np.array([15], np.int32)
    r.sess = ort.InferenceSession(MODEL, so, providers=["DmlExecutionProvider"])
    r.inp = r.sess.get_inputs()[0].name
    r.in_len = r.sess.get_inputs()[1].name
    return r


r = build()
r.run(pcm, frames=80)          # 预热

# 采样线程 CPU 时间
samples = []
stop = threading.Event()


def sampler():
    while not stop.is_set():
        samples.append((time.time(), time.thread_time(), time.process_time()))
        time.sleep(0.01)


th = threading.Thread(target=sampler, daemon=True)
th.start()
t0 = time.time()
r.run(pcm, frames=80)
t1 = time.time()
stop.set()
th.join()
w = t1 - t0
# 取推理区间内的样本
seg = [(s[1], s[2]) for s in samples if t0 <= s[0] <= t1]
if len(seg) >= 2:
    tc = seg[-1][0] - seg[0][0]
    pc = seg[-1][1] - seg[0][1]
    print("推理墙钟 %.3fs" % w, flush=True)
    print("推理期间 线程CPU时间 %.3fs  进程CPU时间 %.3fs" % (tc, pc), flush=True)
    print("→ CPU 占比 %.0f%%，其余 %.0f%% 在等 GPU" % (100 * tc / w, 100 * (1 - tc / w)),
          flush=True)

# 两个线程并发推理同一会话
print("\n并发测试（同会话，2 线程）:", flush=True)
lat = []


def worker():
    t = time.time()
    r.run(pcm, frames=80)
    lat.append(time.time() - t)


ts = [threading.Thread(target=worker) for _ in range(2)]
t0 = time.time()
for t in ts:
    t.start()
for t in ts:
    t.join()
total = time.time() - t0
print("2 次并发总墙钟 %.3fs（串行需要 %.3fs），单次 %s" %
      (total, 2 * lat[0] / 2 if lat else 0, ["%.3f" % x for x in lat]), flush=True)
