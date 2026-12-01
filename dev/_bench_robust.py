# -*- coding: utf-8 -*-
"""临时诊断 17：2 倍速 / 失真音频下，各窗口的识别质量。

2 倍速 = 语音时长压缩一半（音高也变高，模型未必吃得消）。
失真 = 加噪声 / 加低通（模拟录屏二次编码）。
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
MODE = sys.argv[2]
MODEL = os.path.join(BASE, "model", "model.onnx")
pcm = np.load(os.path.join(BASE, "sample.npy")).astype(np.float32)
SR = 16000
rng = np.random.default_rng(7)

def degrade(a):
    if MODE == "2x":
        # 2 倍速：时间压缩一半，音高升八度（简单重采样）
        n = len(a)//2
        idx = (np.arange(n) * 2).clip(0, len(a)-1)
        return a[idx].astype(np.float32)
    if MODE == "noise":
        return (a + rng.normal(0, 0.02, len(a))).astype(np.float32)
    if MODE == "lowpass":
        # 粗略低通：移动平均
        k = 5
        return np.convolve(a, np.ones(k)/k, mode="same").astype(np.float32)
    if MODE == "2x+noise":
        n = len(a)//2
        idx = (np.arange(n) * 2).clip(0, len(a)-1)
        b = a[idx].astype(np.float32)
        return (b + rng.normal(0, 0.02, len(b))).astype(np.float32)
    return a

pcm = degrade(pcm)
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

def dec(a):
    need = int(round(T * 0.06 * SR))
    a = a[-need:] if len(a) >= need else np.concatenate([a, np.zeros(need-len(a), np.float32)])
    lfr = r.fbank_lfr(a)
    x = r.normalize(lfr)
    if x.shape[0] < T:
        x = np.vstack([np.repeat(x[:1], T-x.shape[0], axis=0), x])
    else:
        x = x[-T:]
    lg = r.sess.run(None, {r.inp: x[None,...], r.in_len: np.array([T], np.int32),
                           "language": r.lang_id, "text_norm": r.itn_id})[0]
    return r.decode(lg[0])

print(dec(pcm))
'''

for mode in ("clean", "2x", "noise", "lowpass", "2x+noise"):
    print("=== %s ===" % mode, flush=True)
    for T in (34, 54, 80, 107):
        p = subprocess.run([sys.executable, "-c", CHILD, str(T), mode],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        out = p.stdout.strip().splitlines()
        print("  T=%3d  %s" % (T, out[-1] if out else "FAIL"), flush=True)
    print(flush=True)
