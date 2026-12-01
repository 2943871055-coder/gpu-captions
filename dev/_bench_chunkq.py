# -*- coding: utf-8 -*-
"""临时诊断 16：小窗口下长句切块的质量。

对比 T=80（4.8s 单块）与 T=27/T=34（切多块）在同一段长音频上的结果。
每个 T 单独一个会话（单形状铁律）。
"""
import os
import subprocess
import sys

BASE = r"D:\apps\GPUCaptions"
CHILD = r'''
import os, sys, time
BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)
import numpy as np
import onnxruntime as ort
import engine as E
T = int(sys.argv[1])
MODEL = os.path.join(BASE, "model", "model.onnx")
pcm = np.load(os.path.join(BASE, "sample.npy")).astype(np.float32)
SR = 16000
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
    need = int(round(T * 0.06 * SR))
    a = a[-need:] if len(a) >= need else np.concatenate([a, np.zeros(need-len(a), np.float32)])
    lfr = r.fbank_lfr(a)
    x = r.normalize(lfr)
    if x.shape[0] < T:
        x = np.vstack([np.repeat(x[:1], T-x.shape[0], axis=0), x])
    else:
        x = x[-T:]
    return x[None, ...]

def dec(a):
    x = feats(a)
    lg = r.sess.run(None, {r.inp: x, r.in_len: np.array([T], np.int32),
                           "language": r.lang_id, "text_norm": r.itn_id})[0]
    return r.decode(lg[0])

def pick_cut(a, win, slack=0.6):
    lo = max(int(0.3*SR), win-int(slack*SR)); hi = min(len(a), win)
    w = int(0.02*SR); n = (hi-lo)//w
    if n < 2: return hi
    e = np.abs(a[lo:lo+n*w].reshape(n,w)).mean(axis=1)
    return lo + int(e.argmin())*w + w//2

dec(pcm)   # 预热
win = int(round(T*0.06*SR))
out = ""
i = 0
while i < len(pcm):
    seg = pcm[i:i+win]
    if len(seg) >= win:
        cut = pick_cut(seg, win)
        out += dec(seg[:cut])
        i += cut
    else:
        out += dec(seg)
        break
print("%d" % len(out))
print(out)
'''

for T in (20, 27, 34, 54, 80):
    p = subprocess.run([sys.executable, "-c", CHILD, str(T)],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    lines = p.stdout.strip().splitlines()
    if len(lines) >= 2:
        n = lines[0].split("|")[0]
        print("T=%3d (%4.1fs)  长度 %s" % (T, T * 0.06, n), flush=True)
        print("     %s" % lines[-1], flush=True)
    else:
        print("T=%3d 失败: %s" % (T, (p.stderr or "")[-200:]), flush=True)
