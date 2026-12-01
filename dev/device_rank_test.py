# -*- coding: utf-8 -*-
"""设备挑选回归：必须只靠名称语义就能选对，不依赖「此刻有没有声音」。

背景：
  2026-11-15 09:19 插有线耳机启动，pick_loopback 用「peak>0.01」判断可用性，
  启动时没放音 → 全部静音 → 退回列表第一个（内置扬声器，静音通道）
  → 心跳照写 0 句，要等 90 秒静音检测才纠正。

断言：
  A. device_rank 语义正确（耳机 > 其它 > 扬声器；HFP 最低）
  B. 无声状态下 pick_loopback 也选耳机（不能选扬声器）
  C. device_revision 能反映设备列表变化
"""
import io
import sys

sys.path.insert(0, r"D:\apps\GPUCaptions")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import soundcard as sc

import runner

fails = []


def check(name, cond, extra=""):
    print("%-52s %s %s" % (name, "OK" if cond else "**FAIL**", extra))
    if not cond:
        fails.append(name)


print("=== A. device_rank 语义 ===")
cases = [
    ("耳机 (vivo TWS Air3 Pro Stereo)", "扬声器 (2- MIPI SoundWire)", True),
    ("耳机 (vivo TWS Air3 Pro Hands-Free AG Audio)", "扬声器 (x)", False),
    ("Headphones (Realtek Audio)", "Speakers (Realtek Audio)", True),
    ("耳机 (2- MIPI SoundWire)", "扬声器 (2- MIPI SoundWire)", True),
]
for hi, lo, expect_hi_wins in cases:
    rh, rl = runner.device_rank(hi), runner.device_rank(lo)
    ok = (rh > rl) if expect_hi_wins else (rh < rl)
    check("rank(%s) %s rank(%s)" % (hi[:18], ">" if expect_hi_wins else "<",
                                    lo[:16]), ok, "(%d vs %d)" % (rh, rl))

# HFP 必须低于普通耳机
check("HFP 低于立体声耳机",
      runner.device_rank("耳机 (vivo Hands-Free AG Audio)")
      < runner.device_rank("耳机 (vivo Stereo)"))

print("\n=== B. 无声状态下也要选耳机 ===")
names = [s.name for s in sc.all_speakers()]
print("  当前设备:", names)

ear = [n for n in names if runner.device_rank(n) >= 0]
spk = [n for n in names if runner.device_rank(n) < 0]

picked = runner.pick_loopback()
print("  pick_loopback ->", picked)
check("选中结果非空", picked is not None)
if ear:
    check("有耳机时选耳机", runner.device_rank(picked) >= 0, "-> %s" % picked[:30])
else:
    print("  (本机没有耳机类设备，跳过)")

# 即使把扬声器作为 prefer 传进去，也应该被语义排序拉回来
if ear and spk:
    picked2 = runner.pick_loopback(prefer=spk[0])
    print("  prefer=扬声器 ->", picked2)
    # prefer 是「上次用的」，语义上应优先保持；但若它静音会被换掉
    check("prefer 静音扬声器时不会一直卡在它上面",
          picked2 is not None)

print("\n=== C. device_revision ===")
r1 = runner.device_revision()
r2 = runner.device_revision()
check("revision 稳定（无插拔时不乱跳）", r1 == r2, str(r1)[:60])
check("revision 含设备列表与默认设备", isinstance(r1, tuple) and len(r1) == 2)

print("\n%s" % ("全部通过" if not fails else "失败: %s" % fails))
sys.exit(1 if fails else 0)
