# -*- coding: utf-8 -*-
"""临时诊断 14：算子按 provider 分类 + dispatch 成本能否靠并行压下去。

上一轮发现 enable_graph_capture 报错说「有节点没被 DML 接管」，
说明确实有一部分算子跑在 CPU 上。要看是哪些、有多贵。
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


def build(exec_mode=ort.ExecutionMode.ORT_SEQUENTIAL, threads=1, inter=1,
          profile=False):
    so = ort.SessionOptions()
    so.log_severity_level = 3
    so.enable_mem_pattern = False
    so.execution_mode = exec_mode
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = inter
    so.add_session_config_entry("session.intra_op.allow_spinning", "0")
    so.add_session_config_entry("session.inter_op.allow_spinning", "0")
    so.add_session_config_entry("ep.dml.enable_cpu_sync_spinning", "0")
    if profile:
        so.enable_profiling = True
        so.profile_file_prefix = os.path.join(BASE, "dev", "_pp")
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


def bench(r, T, n=4):
    r.run(pcm, frames=T)
    w = c = 0.0
    for _ in range(n):
        t = time.time()
        c0 = time.process_time()
        r.run(pcm, frames=T)
        w += time.time() - t
        c += time.process_time() - c0
    return w / n, c / n


print("=== dispatch 成本：执行模式 / 线程数 (T=80) ===", flush=True)
for label, kw in [
    ("SEQUENTIAL threads=1", {}),
    ("SEQUENTIAL threads=4", {"threads": 4}),
    ("PARALLEL inter=1", {"exec_mode": ort.ExecutionMode.ORT_PARALLEL}),
    ("PARALLEL inter=4", {"exec_mode": ort.ExecutionMode.ORT_PARALLEL, "inter": 4}),
    ("PARALLEL inter=8", {"exec_mode": ort.ExecutionMode.ORT_PARALLEL, "inter": 8}),
]:
    try:
        r = build(**kw)
        w, c = bench(r, 80)
        print("  %-22s 墙 %.3fs  CPU %.3fs" % (label, w, c), flush=True)
        del r
    except Exception as e:
        print("  %-22s 失败 %r" % (label, e), flush=True)

print("\n=== 算子按 provider 分类 ===", flush=True)
r = build(profile=True)
r.run(pcm, frames=80)
pf = r.sess.end_profiling()
with open(pf, encoding="utf-8") as f:
    ev = json.load(f)
nodes = [e for e in ev if e.get("cat") == "Node"]
by_prov = {}
for e in nodes:
    p = e.get("args", {}).get("provider", "?")
    by_prov.setdefault(p, [0, 0.0])
    by_prov[p][0] += 1
    by_prov[p][1] += e.get("dur", 0)
for p, (n, d) in sorted(by_prov.items(), key=lambda kv: -kv[1][1]):
    print("  %-28s %6d 个  %8.1f ms" % (p, n, d / 1000.0), flush=True)

cpu_ops = {}
for e in nodes:
    p = e.get("args", {}).get("provider", "?")
    if "CPU" in p:
        op = e.get("args", {}).get("op_name", "?")
        cpu_ops[op] = cpu_ops.get(op, 0) + e.get("dur", 0)
print("\n  CPU 上的算子 top10:", flush=True)
for k, v in sorted(cpu_ops.items(), key=lambda kv: -kv[1])[:10]:
    print("    %-22s %8.1f ms" % (k, v / 1000.0), flush=True)
try:
    os.remove(pf)
except OSError:
    pass
