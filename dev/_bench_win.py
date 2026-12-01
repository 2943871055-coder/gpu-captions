# -*- coding: utf-8 -*-
"""临时诊断 15：窗口大小 -> 单次耗时 / 质量 / 首字延迟的权衡表。

必须在**每个独立会话**里测（一个会话只能有一种形状，见根因二）。
"""
import os
import subprocess
import sys

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

import numpy as np

CHILD = r'''
import os, sys, time
BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)
import numpy as np
import engine as E
import onnxruntime as ort
T = int(sys.argv[1])
MODEL = os.path.join(BASE, "model", "model.onnx")
pcm = np.load(os.path.join(BASE, "sample.npy")).astype(np.float32)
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
def feats(a):
    need = int(round(T * 0.06 * 16000))
    a = a[-need:] if len(a) >= need else np.concatenate([a, np.zeros(need-len(a), np.float32)])
    lfr = r.fbank_lfr(a)
    x = r.normalize(lfr)
    if x.shape[0] < T:
        x = np.vstack([np.repeat(x[:1], T-x.shape[0], axis=0), x])
    else:
        x = x[-T:]
    return x[None, ...]
x = feats(pcm)
n = np.array([T], np.int32)
args = {r.inp: x, r.in_len: n, "language": r.lang_id, "text_norm": r.itn_id}
for _ in range(3):
    lg = r.sess.run(None, args)[0]
w = []
for _ in range(5):
    t = time.time(); r.sess.run(None, args); w.append(time.time()-t)
w.sort()
print("%.3f" % w[len(w)//2])
'''

for T in (20, 27, 34, 40, 54, 80):
    p = subprocess.run([sys.executable, "-c", CHILD, str(T)],
                       capture_output=True, text=True)
    try:
        med = float(p.stdout.strip().splitlines()[-1])
    except Exception:
        med = float("nan")
    print("T=%3d (%4.1fs 窗)  单次中位 %.3fs   占空比@0.4s刷新 %.0f%%" %
          (T, T * 0.06, med, 100 * med / 0.4), flush=True)
