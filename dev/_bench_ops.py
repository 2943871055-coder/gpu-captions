# -*- coding: utf-8 -*-
"""临时诊断 21：T=80 下一次推理的 GPU 时间分布（按层/按句柄）。

上一轮 profile 是在 T=200 下做的，现在窗口是 T=80，重新看一遍。
重点找：能不能靠 ORT 优化级别 / 图重写把它压下去。
"""
import json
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


def build(graph_opt=ort.GraphOptimizationLevel.ORT_ENABLE_ALL, profile=False):
    so = ort.SessionOptions()
    so.log_severity_level = 3
    so.enable_mem_pattern = False
    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    so.intra_op_num_threads = 1
    so.inter_op_num_threads = 1
    so.graph_optimization_level = graph_opt
    so.add_session_config_entry("session.intra_op.allow_spinning", "0")
    so.add_session_config_entry("session.inter_op.allow_spinning", "0")
    so.add_session_config_entry("ep.dml.enable_cpu_sync_spinning", "0")
    if profile:
        so.enable_profiling = True
        so.profile_file_prefix = os.path.join(BASE, "dev", "_q")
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


print("=== 图优化级别对 T=80 单次耗时的影响 ===", flush=True)
for name, lvl in [("ORT_DISABLE_ALL", ort.GraphOptimizationLevel.ORT_DISABLE_ALL),
                  ("ORT_ENABLE_BASIC", ort.GraphOptimizationLevel.ORT_ENABLE_BASIC),
                  ("ORT_ENABLE_EXTENDED", ort.GraphOptimizationLevel.ORT_ENABLE_EXTENDED),
                  ("ORT_ENABLE_ALL(现状)", ort.GraphOptimizationLevel.ORT_ENABLE_ALL)]:
    try:
        r = build(lvl)
        r.run(pcm, frames=80)
        w = []
        for _ in range(4):
            t = time.time()
            r.run(pcm, frames=80)
            w.append(time.time() - t)
        w.sort()
        print("  %-22s 中位 %.3fs" % (name, w[len(w) // 2]), flush=True)
        del r
    except Exception as e:
        print("  %-22s 失败 %r" % (name, e), flush=True)

print("\n=== T=80 节点级 profile ===", flush=True)
r = build(profile=True)
r.run(pcm, frames=80)
pf = r.sess.end_profiling()
with open(pf, encoding="utf-8") as f:
    ev = json.load(f)
nodes = [e for e in ev if e.get("cat") == "Node"]
tot = sum(e.get("dur", 0) for e in nodes) / 1000.0
print("节点数 %d，累计 %.0f ms" % (len(nodes), tot), flush=True)

ops, layers = {}, {}
for e in nodes:
    a = e.get("args", {})
    op = a.get("op_name", "?")
    ops[op] = ops.get(op, 0) + e.get("dur", 0)
    nm = e.get("name", "")
    # 粗分模块名
    key = "encoder" if "encoders" in nm else ("fsmn" if "fsmn" in nm else
          ("ctc" if "ctc" in nm else ("pre" if "pre" in nm.lower() else "other")))
    layers[key] = layers.get(key, 0) + e.get("dur", 0)

print("按算子 top12:", flush=True)
for k, v in sorted(ops.items(), key=lambda kv: -kv[1])[:12]:
    print("  %-22s %8.1f ms" % (k, v / 1000.0), flush=True)
print("\n按模块:", flush=True)
for k, v in sorted(layers.items(), key=lambda kv: -kv[1]):
    print("  %-12s %8.1f ms (%2.0f%%)" % (k, v / 1000.0, 100 * v / (tot * 1000)),
          flush=True)
try:
    os.remove(pf)
except OSError:
    pass
