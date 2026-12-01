# -*- coding: utf-8 -*-
"""验证自适应静音判据：低音量设备（有线耳机）也能吐出 partial。

复现核心 bug：
  旧代码用写死的 0.004 判静音，无线设备 peak=0.259 正常，
  有线设备 peak=0.0032 被 100% 判成静音 → partial 全灭 → 只剩 final
  → 用户感受是「吐字慢很多」。

断言：
  A. 无线音量（1x）：partial 能发
  B. 有线音量（1/100）：partial 也要能发（本次修复目标）
  C. 两种音量的判定比例接近（说明真的自适应，不是碰巧）
  D. 真静音（纯零）：不发 partial
"""
import io
import sys

sys.path.insert(0, r"D:\apps\GPUCaptions")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import numpy as np

import runner

SR = runner.SR
pcm = np.load(r"D:\apps\GPUCaptions\sample.npy").astype(np.float32)

fails = []


def check(name, cond, extra=""):
    print("  %-44s %s %s" % (name, "OK" if cond else "**FAIL**", extra))
    if not cond:
        fails.append(name)


def simulate(x, label):
    """复刻 runner.capture_loop 的静音判据，返回 (partial 数, 静音比例, 底噪)。"""
    blk = int(SR * runner.BLOCK_SECONDS)
    n = len(x) // blk
    blocks = [x[i * blk:(i + 1) * blk] for i in range(n)]

    noise_floor = None
    quiet = []

    def is_silent(b):
        m = float(np.abs(b).mean())
        if m <= 0.0:
            return True
        if noise_floor is None or noise_floor <= 0:
            return False
        return m < max(noise_floor * 3.0, 1e-6)

    minspeech = int(runner.PARTIAL_MIN_SECONDS * SR)
    every = runner.PARTIAL_EVERY
    abuf_len = 0
    t = 0.0
    next_partial = 0.0
    n_partial = 0
    n_silent = 0
    for b in blocks:
        bm = float(np.abs(b).mean())
        if bm > 0.0:
            quiet.append(bm)
            if len(quiet) > 200:
                del quiet[:len(quiet) - 200]
        if len(quiet) >= 30:
            noise_floor = max(1e-7, float(np.percentile(quiet, 10)))

        silent = is_silent(b)
        if silent:
            n_silent += 1
        abuf_len += len(b)
        t += blk / SR
        if t >= next_partial and abuf_len >= minspeech and not silent:
            n_partial += 1
            next_partial = t + every
    ratio = n_silent / n * 100
    print("  %-14s 块 %3d 静音 %3d (%2.0f%%) partial %2d  底噪 %s"
          % (label, n, n_silent, ratio, n_partial,
             ("%.2e" % noise_floor) if noise_floor else "None"))
    return n_partial, ratio


print("=== A/B. 两种音量都要能出 partial ===")
p_wifi, r_wifi = simulate(pcm, "无线 1x")
check("无线能发 partial", p_wifi > 0, "(%d 条)" % p_wifi)

p_wire, r_wire = simulate(pcm * 0.01, "有线 1/100")
check("有线能发 partial", p_wire > 0, "(%d 条)" % p_wire)

print("\n=== C. 自适应一致性（判定不能随音量漂移）===")
check("两种音量静音比例接近", abs(r_wifi - r_wire) < 10,
      "(%.0f%% vs %.0f%%)" % (r_wifi, r_wire))
check("无线没有过度静音", r_wifi < 75, "(%.0f%%)" % r_wifi)
check("有线没有过度静音", r_wire < 75, "(%.0f%%)" % r_wire)

print("\n=== D. 真静音不该浪费 GPU ===")
p_zero, _ = simulate(np.zeros(SR * 5, dtype=np.float32), "纯零")
check("纯零不发 partial", p_zero == 0, "(%d 条)" % p_zero)

print("\n=== E. 关键回归：证明旧 bug 真实存在 ===")
x = pcm * 0.01
blk = int(SR * runner.BLOCK_SECONDS)
n = len(x) // blk
means = np.array([np.abs(x[i * blk:(i + 1) * blk]).mean() for i in range(n)])
old_muted = int((means < 0.004).sum())
print("  旧写死阈值 0.004: %d/%d 块被判静音" % (old_muted, n))
check("旧逻辑有线全灭（bug 成立）", old_muted == n)
check("新逻辑有线可出字（已修复）", p_wire > 0, "(%d 条)" % p_wire)

print("\n%s" % ("全部通过" if not fails else "失败: %s" % fails))
sys.exit(1 if fails else 0)
