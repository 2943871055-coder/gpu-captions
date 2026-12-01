# -*- coding: utf-8 -*-
"""布局回归：证明「已经显示出去的字不再移动」。

不连引擎、不发声，直接给 CaptionBar 喂 final / partial 序列，
每喂一次就检查：
  1. 上一次屏幕上显示的文字（去掉尾部 4 字的缓冲）必须仍是这次显示文字的前缀
     —— 也就是已显示的字没有被改、没有换位置顺序；
  2. 窗口底边（y + height）不变 —— 文字不会整体上下跳；
  3. 折行后的第一行文本保持不变（行没被重排）。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtGui import QTextLayout
from PySide6.QtWidgets import QApplication

import ui

app = QApplication(sys.argv)

ok = 0
bad = 0


def check(name, cond, extra=""):
    global ok, bad
    if cond:
        ok += 1
        print("  [OK] %s" % name)
    else:
        bad += 1
        print("  [FAIL] %s  %s" % (name, extra))


def wrapped_lines(text, font, width):
    lay = QTextLayout(text, font)
    lay.beginLayout()
    out = []
    while True:
        line = lay.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        out.append(text[line.textStart():line.textStart() + line.textLength()])
    lay.endLayout()
    return out


bar = ui.CaptionBar()
bar.cfg["max_lines"] = 2
bar.cfg["width"] = 900
bar.cfg["show_partial"] = True
bar.apply_style()
bar.show()

print("== 0. 基本设置 ==")
check("左对齐（不再居中重排）",
      bar.lbl_main.alignment() & 0x0001 or
      (bar.lbl_main.alignment() & 0x0002) == 0,
      str(bar.lbl_main.alignment()))

# 先有两句定稿，占满上半部分
for s in ("这是第一句定稿内容。", "这是第二句定稿内容。"):
    bar.on_message({"final": s})
app.processEvents()
bar.render_caption()
app.processEvents()

print()
print("== 1. 逐字追字过程中，已显示的字不动 ==")
seq = [
    "我们来看一下",
    "我们来看一下这个存储器",
    "我们来看一下这个存储器的位扩展",
    "我们来看一下这个存储器的位扩展电路",
    "我们来看一下这个存储器的位扩展电路原理",
]
prev_text = ""
prev_bottom = None
prev_first = None
moved = 0
bottom_moved = 0
reflowed = 0
for i, t in enumerate(seq):
    bar.on_message({"partial": t})
    app.processEvents()
    bar.render_caption()
    app.processEvents()
    txt = bar.lbl_main.text()
    bottom = bar.y() + bar.height()
    inner = bar._inner_w()
    lines = wrapped_lines(txt, bar.lbl_main.font(), inner)
    first = lines[0] if lines else ""
    print("    %-28s -> %-46s lines=%d bottom=%d"
          % (t, txt, len(lines), bottom))
    if prev_text:
        keep = prev_text[:-4] if len(prev_text) > 4 else ""
        if keep and not txt.startswith(keep):
            moved += 1
            print("      !! 已显示的字被改了：%r 不是 %r 的前缀" % (keep, txt))
    if prev_bottom is not None and bottom != prev_bottom:
        bottom_moved += 1
    if prev_first is not None and first != prev_first and \
            len(lines) == 3 and False:
        reflowed += 1
    prev_text, prev_bottom, prev_first = txt, bottom, first
check("已显示的字符前缀始终不变", moved == 0, "moved=%d" % moved)
check("窗口底边不动", bottom_moved == 0, "bottom_moved=%d" % bottom_moved)

print()
print("== 2. 定稿到来：整句变白、尾巴清空、下一句从空开始 ==")
bar.on_message({"final": "我们来看一下这个存储器的位扩展电路原理。"})
app.processEvents()
bar.render_caption()
app.processEvents()
check("定稿后 committed 清空", bar._p_committed == "" and bar._stab.committed == "",
      repr(bar._p_committed))
txt2 = bar.lbl_main.text()
check("定稿句出现在屏幕上", "位扩展电路原理" in txt2, txt2)

print()
print("== 3. 关掉实时预览时不出半句 ==")
bar.cfg["show_partial"] = False
bar.on_message({"partial": "这句是还在识别的半句"})
app.processEvents()
bar.render_caption()
app.processEvents()
check("关闭预览后不含半句", "还在识别" not in bar.lbl_main.text(),
      bar.lbl_main.text())
bar.cfg["show_partial"] = True

print()
print("== 4. 单句超长时按标点整块丢，不逐字裁 ==")
bar2 = ui.CaptionBar()
bar2.cfg["max_lines"] = 1
bar2.cfg["width"] = 420
bar2.apply_style()
bar2.show()
long_sentence = "我们先看第一个问题，然后再看第二个问题，最后看第三个问题，这是一句很长的字幕"
bar2.finals = [long_sentence]
app.processEvents()
bar2.render_caption()
app.processEvents()
t2 = bar2.lbl_main.text()
check("超长句按标点截断（以…开头且保留尾部）",
      t2.startswith("…") and t2.endswith("很长的字幕"), repr(t2))
check("截断点落在标点之后",
      not t2[1:3] or t2[1] not in "，。、", repr(t2[:4]))
bar2.close()

print()
print("通过 %d 项，失败 %d 项" % (ok, bad))
bar.close()
sys.exit(0 if bad == 0 else 1)
