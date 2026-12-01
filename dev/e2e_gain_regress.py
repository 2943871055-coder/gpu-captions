# -*- coding: utf-8 -*-
"""端到端回归：低电平设备（有线耳机）修复后是否恢复出字速度。

完整跑 capture_loop 的判句 + 派活链路（不含 GPU，Worker 换成记录桩），
对比「修复前电平」和「修复后（归一化）」两种输入下：
    - VAD 判出多少句（final 数）
    - 有没有 partial（实时追字能力）
    - 首字延迟
"""
import io
import sys
import time

sys.path.insert(0, r"D:\apps\GPUCaptions")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import numpy as np

import runner

# 桌面上可能还开着字幕条（处于暂停态），测试必须自己清掉暂停事件，
# 否则 capture_loop 一进循环就 return，什么都测不到。
runner.set_pause(False)

SR = runner.SR
rec = np.load(r"D:\apps\GPUCaptions\sample.npy").astype(np.float32)

fails = []


def check(name, cond, extra=""):
    print("  %-44s %s %s" % (name, "OK" if cond else "**FAIL**", extra))
    if not cond:
        fails.append(name)


def run_pipeline(x, label, normalize=True):
    """用真实 capture_loop 跑一遍，Worker 换成记录桩。"""
    finals = []
    partials = []
    t0 = [None]

    class RecWorker:
        def __init__(self, *a, **k):
            self.t_start = time.perf_counter()

        def start(self):
            self.t_start = time.perf_counter()

        def stop(self):
            pass

        def submit_final(self, a):
            finals.append((time.perf_counter() - self.t_start, len(a) / SR))

        def submit_line(self, a):
            pass

        def submit_partial(self, a):
            partials.append((time.perf_counter() - self.t_start, len(a) / SR))

    orig_norm = runner.normalize_gain
    if not normalize:
        runner.normalize_gain = lambda a, **k: (a, 1.0)
    try:
        blk = int(SR * runner.BLOCK_SECONDS)
        n = len(x) // blk
        blocks = [x[i * blk:(i + 1) * blk] for i in range(n)]
        # 尾部补静音，让最后一句能被 VAD 判出来
        blocks += [np.zeros(blk, dtype=np.float32)] * 15

        runner.capture_loop(RecWorker(), 999999, blocks=blocks)
    finally:
        runner.normalize_gain = orig_norm

    print("  %-16s final %2d 句  partial %2d 条  首字 %.1fs  定稿 %d"
          % (label, len(finals), len(partials),
             partials[0][0] if partials else -1,
             finals[0][0] if finals else -1))
    return len(finals), len(partials), (partials[0][0] if partials else -1)


print("=== A. 修复前（无归一化）：有线电平几乎没字 ===")
f_old, p_old, _ = run_pipeline(rec * 0.01, "有线 1/100 旧", normalize=False)
check("旧路径确实出字很少（bug 成立）", f_old <= 1, "(final %d)" % f_old)

print("\n=== B. 修复后（归一化）：有线电平恢复正常 ===")
f_new, p_new, d_new = run_pipeline(rec * 0.01, "有线 1/100 新", normalize=True)
check("有线能定稿", f_new >= 1, "(final %d)" % f_new)
check("有线能出 partial（实时追字）", p_new > 0, "(partial %d)" % p_new)

print("\n=== C. 无线电平不能被削弱 ===")
f_w, p_w, _ = run_pipeline(rec, "无线 1x", normalize=True)
check("无线仍能定稿", f_w >= 1, "(final %d)" % f_w)
check("无线仍能出 partial", p_w > 0, "(partial %d)" % p_w)

print("\n=== D. 有线修复后应接近无线水平 ===")
check("两者定稿句数接近", abs(f_new - f_w) <= 1, "(%d vs %d)" % (f_new, f_w))
check("两者都有 partial", p_new > 0 and p_w > 0, "(%d vs %d)" % (p_new, p_w))

print("\n=== E. 归一化不让真静音出字 ===")
f_s, p_s, _ = run_pipeline(np.zeros(SR * 5, dtype=np.float32), "纯静音",
                           normalize=True)
check("静音不出 final", f_s == 0, "(final %d)" % f_s)
check("静音不出 partial", p_s == 0, "(partial %d)" % p_s)

print("\n%s" % ("全部通过" if not fails else "失败: %s" % fails))
sys.exit(1 if fails else 0)
