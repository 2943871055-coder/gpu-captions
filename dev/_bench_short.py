# -*- coding: utf-8 -*-
"""临时诊断 12：短音频在「补静音」下的识别质量 + 补静音的位置。

两个问题：
  A. 0.2~0.5s 音频补静音到 4.8s 后，模型吐出的是真字还是幻觉？
     （幻觉的话就不能把首字门槛降到 0.3s）
  B. 静音补在前面还是后面，识别结果一样吗？
     现状（engine.run）：短音频补在**后面**（语音在前）；
     长音频：取最后 4.8s（语音在后）。两种对齐不一致。
"""
import os
import sys
import time

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

import numpy as np
import onnxruntime as ort

import engine as E

MODEL = os.path.join(BASE, "model", "model.onnx")
pcm = np.load(os.path.join(BASE, "sample.npy")).astype(np.float32)
SR = 16000
FS = 0.06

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


def feats(a, T, align):
    """align: 'back' 静音在前语音在后；'front' 语音在前静音在后"""
    need = int(round(T * FS * SR))
    if len(a) < need:
        pad = np.zeros(need - len(a), np.float32)
        a = np.concatenate([pad, a]) if align == "back" else np.concatenate([a, pad])
    else:
        a = a[-need:]
    lfr = r.fbank_lfr(a)
    x = r.normalize(lfr)
    if x.shape[0] < T:
        x = np.vstack([np.repeat(x[:1], T - x.shape[0], axis=0), x])
    else:
        x = x[-T:]
    return x[None, ...]


def go(a, T, align):
    x = feats(a, T, align)
    n = np.array([T], np.int32)
    t = time.time()
    lg = r.sess.run(None, {r.inp: x, r.in_len: n, "language": r.lang_id,
                           "text_norm": r.itn_id})[0]
    dt = time.time() - t
    return r.decode(lg[0]), dt


r.run(pcm, frames=80)      # 预热

print("参考(整段 9.2s, T=153):", go(pcm, 153, "back")[0], flush=True)
print()
for T in (40, 80):
    print("=== T=%d (%.1fs 窗) ===" % (T, T * FS), flush=True)
    for sec in (0.2, 0.4, 0.6, 0.9, 1.2, 2.0, 3.0, 4.5):
        a = pcm[:int(sec * SR)]
        fb, tb = go(a, T, "back")
        fk, tk = go(a, T, "front")
        print("  %.1fs  静音在前: %-22s %.3fs | 静音在后: %-22s %.3fs" %
              (sec, fb, tb, fk, tk), flush=True)
    print(flush=True)
