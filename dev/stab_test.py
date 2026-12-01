# -*- coding: utf-8 -*-
"""稳定化算法回归：模拟一连串 partial，检查已上屏的字是否会被改动。

只测 ui.Stabilizer（纯逻辑，不需要 QApplication）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ui

ok = 0
bad = 0


def check(name, cond, extra=""):
    global ok, bad
    if cond:
        ok += 1
        print("  [OK] %s" % name)
    else:
        bad += 1
        print("  [FAIL] %s %s" % (name, extra))


print("== 1. 已钉死的字不会被后续 partial 改掉 ==")
s = ui.Stabilizer()
seq = [
    "我们来看",
    "我们来看一下这个",
    "我们来看一下这个存储器",
    "我们来看一下这个存储器的",
    "我们来看一下这个存储器的位",
    "我们来看一下这个存储器的位扩展",
]
shown = ""
changed = 0
grew = 0
for t in seq:
    c, v = s.process(t)
    if shown and not c.startswith(shown):
        changed += 1
    if len(c) > len(shown):
        grew += 1
    if not (t.startswith(c) and c + v == t):
        changed += 1
    shown = c
    print("    in=%-22s committed=%-10s tail=%s" % (t, c, v))
check("已钉死前缀从不回退", changed == 0, "changed=%d" % changed)
check("committed 会随识别推进增长", grew >= 2, "grew=%d" % grew)
check("committed+tail 恰好还原原句", (s.committed + seq[-1][len(s.committed):]) == seq[-1])

print()
print("== 2. 强边界够 4 字就提交到边界 ==")
s2 = ui.Stabilizer()
s2.process("我们先看第一个问题。")
c1, v1 = s2.process("我们先看第一个问题。好的")
check("句号边界提交", c1 == "我们先看第一个问题。", c1)

print()
print("== 3. 尾巴太短不提交，继续攒 ==")
s3 = ui.Stabilizer()
c3a, _ = s3.process("存储")
c3b, _ = s3.process("存储器")
c3c, _ = s3.process("存储器阵列")
check("不到长度不提交", c3a == "" and c3b == "", "c3a=%r c3b=%r c3c=%r" % (c3a, c3b, c3c))

print()
print("== 4. 长段无标点，也要按 -4 提交（中文没有空格） ==")
s4 = ui.Stabilizer()
long_text = "这一句完全没有标点符号但是非常长需要提交"
s4.process(long_text)
c4, v4 = s4.process(long_text + "好")
check("长段提交 len-4", len(c4) == len(long_text) - 4,
      "len=%d c=%r" % (len(c4), c4))
check("尾巴保留 4 字", v4 == long_text[-4:] + "好", repr(v4))

print()
print("== 5. 模型整体改写时不卡住（committed 重置） ==")
s5 = ui.Stabilizer()
s5.process("我们来看一下存储器的位扩展")
c5, v5 = s5.process("完全不同的另一句话")
check("改写后不挂旧字", c5 == "" or "完全" in (c5 + v5), "c=%r v=%r" % (c5, v5))
check("改写后尾巴非空", v5 != "", repr(v5))

print()
print("== 6. reset 后重新开始 ==")
s6 = ui.Stabilizer()
s6.process("第一句话内容")
s6.reset()
c6, v6 = s6.process("第二")
check("reset 清空 committed", s6.committed == "", repr(s6.committed))

print()
print("== 7. 空输入安全 ==")
s7 = ui.Stabilizer()
check("空串返回空", s7.process("") == ("", ""))

print()
print("通过 %d 项，失败 %d 项" % (ok, bad))
sys.exit(0 if bad == 0 else 1)
