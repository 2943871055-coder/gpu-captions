# -*- coding: utf-8 -*-
"""临时诊断 19：numpy 实现「保音高 2 倍速」，测各窗口质量。

重采样（把音高拉高八度）不等于播放器 2 倍速。播放器 2 倍速 = 语速快一倍、
音高不变。这里用「重叠相加 + 基频修正」的简化 WSOLA 实现保音高变速。
"""
import os
import subprocess
import sys

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

import numpy as np

CHILD = r'''
import os, sys
BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)
import numpy as np
import onnxruntime as ort
import engine as E
T = int(sys.argv[1]); SRC = sys.argv[2]; MODE = sys.argv[3]
SR = 16000
pcm = np.load(os.path.join(BASE, "dev", SRC)).astype(np.float32)

def speedup(a, factor=2.0, sr=SR):
    """保音高变速：重叠相加(OLA)把时长压到 1/factor，基频不变。"""
    win = int(sr * 0.02)          # 20ms
    hop_out = int(win / factor)
    n_out = int(len(a) / factor)
    out = np.zeros(n_out + win, np.float32)
    w = np.hanning(win).astype(np.float32)
    pos = 0
    for i in range(0, n_out, hop_out):
        seg = a[pos:pos + win]
        if len(seg) < win:
            break
        out[i:i + win] += seg * w
        pos += hop_out
    return out[:n_out]

if MODE == "2x":
    pcm = speedup(pcm, 2.0)
elif MODE == "2x+distort":
    pcm = speedup(pcm, 2.0)
    rng = np.random.default_rng(3)
    pcm = (pcm + rng.normal(0, 0.015, len(pcm))).astype(np.float32)
    k = 7
    pcm = np.convolve(pcm, np.ones(k)/k, mode="same").astype(np.float32)
elif MODE == "distort":
    rng = np.random.default_rng(3)
    pcm = (pcm + rng.normal(0, 0.015, len(pcm))).astype(np.float32)
    k = 7
    pcm = np.convolve(pcm, np.ones(k)/k, mode="same").astype(np.float32)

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
r.sess = ort.InferenceSession(os.path.join(BASE, "model", "model.onnx"), so,
                              providers=["DmlExecutionProvider"])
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

for mode in ("clean", "distort", "2x", "2x+distort"):
    print("=== %s ===" % mode, flush=True)
    for T in (34, 54, 80, 107):
        p = subprocess.run([sys.executable, "-c", CHILD, str(T), "_norm.npy", mode],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        out = p.stdout.strip().splitlines()
        print("  T=%3d  %s" % (T, out[-1] if out else "FAIL " + p.stderr[-150:]),
              flush=True)
    print(flush=True)
