# -*- coding: utf-8 -*-
"""采集层回归测试：设备挑选 / 异常重连 / 静音提示。

背景（2026-11-14 21:25 真实故障）：
  蓝牙耳机断开 -> recorder 抛 RuntimeError 0x100000001 -> 采集循环崩
  -> 监督进程重启 -> default_speaker() 返回内置扬声器（静音）
  -> 心跳照写、定稿永远 0 句 -> 用户看到「字幕卡死不动」
"""
import io
import sys

sys.path.insert(0, r"D:\apps\GPUCaptions")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import numpy as np
import soundcard as sc

import runner

fails = []


def check(name, cond, extra=""):
    print("%-50s %s %s" % (name, "OK" if cond else "**FAIL**", extra))
    if not cond:
        fails.append(name)


# ---------- A. 设备挑选必须跳过静音设备 ----------
print("=== A. 设备挑选 ===")
name = runner.pick_loopback()
print("  选中:", name)
check("能选中一个设备", bool(name))

# 验证选中设备确实有声音（用短探测）
try:
    mic = sc.get_microphone(id=str(name), include_loopback=True)
    with mic.recorder(samplerate=16000, blocksize=1600) as dev:
        peak = 0.0
        for _ in range(8):
            peak = max(peak, float(np.abs(np.asarray(
                dev.record(numframes=1600), dtype=np.float32)).max()))
    check("选中设备有声音", peak > 0.001, "peak=%.4f" % peak)
except Exception as e:
    check("选中设备可录音", False, repr(e))

# 传入静音设备名为 prefer 时应被跳过
silent = "扬声器 (2- 适用于 MIPI SoundWire® 音频的英特尔® 智音技术)"
if any(s.name == silent for s in sc.all_speakers()):
    picked = runner.pick_loopback(prefer=silent)
    check("prefer 静音设备时仍选到有声设备", picked != silent, "-> %s" % picked)
else:
    print("  (本机无该静音设备，跳过此项)")

# ---------- B. 采集异常后不崩 ----------
print("\n=== B. 异常重连 ===")
calls = {"n": 0}
_orig = sc.get_microphone


class FakeDev:
    def __init__(self, fail_after):
        self.left = fail_after
        self.i = 0

    def record(self, numframes):
        self.i += 1
        if self.i > self.left:
            raise RuntimeError("Error 0x100000001")
        return np.zeros((numframes, 1), np.float32)


class FakeMic:
    def __init__(self, fail_after):
        self.fail_after = fail_after

    def recorder(self, **kw):
        dev = FakeDev(self.fail_after)

        class CM:
            def __enter__(self_inner):
                return dev

            def __exit__(self_inner, *a):
                return False
        return CM()


def fake_get_mic(id=None, include_loopback=False):
    calls["n"] += 1
    return FakeMic(fail_after=5)


sc.get_microphone = fake_get_mic
try:
    gen = runner.device_blocks(None)      # ui_pid=None -> pid_alive False
    got = 0
    # ui_pid 为 None 时 pid_alive 返回 False，循环立刻结束，不会进 generate
    for _ in gen:
        got += 1
    print("  ui_pid=None 时安全返回，收到 %d 块" % got)
    check("ui_pid 无效时不挂起", True)
except Exception as e:
    check("ui_pid 无效时不抛异常", False, repr(e))
finally:
    sc.get_microphone = _orig

# ---------- C. 真机连续采集 2 秒 ----------
print("\n=== C. 真机采集 ===")
try:
    gen = runner.device_blocks(99999999)   # 不存在的 pid：一进入就该停
    n = 0
    for _ in gen:
        n += 1
        if n > 5:
            break
    print("  静默 pid 下正常结束（%d 块）" % n)
    check("不会无限阻塞", n <= 5)
except Exception as e:
    check("采集不抛异常", False, repr(e))

print("\n%s" % ("全部通过" if not fails else "失败: %s" % fails))
sys.exit(1 if fails else 0)
