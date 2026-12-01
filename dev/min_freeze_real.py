# -*- coding: utf-8 -*-
"""用真实 Windows 窗口复现：最小化后持续来 partial，看窗口是否被 resize/move 打断。

真实场景的关键差异：partial 每 0.4s 一条，每条都 render_caption ->
_resize_keep_bottom -> resize()+move()，而 force_topmost 每 2s 还 SetWindowPos。
最小化状态下反复 resize/move 是 Windows 上窗口状态错乱的经典触发条件。
"""
import os
import sys
import time
import traceback

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

from PySide6.QtWidgets import QApplication

errs = []
sys.excepthook = lambda t, v, tb: errs.append(
    "".join(traceback.format_exception(t, v, tb)))

app = QApplication(sys.argv)
import ui

bar = ui.CaptionBar()
bar.show()
app.processEvents()

stat = {"resize": 0, "move": 0, "topmost": 0}
_orig_resize = bar.resize
_orig_move = bar.move


def rs(*a, **k):
    stat["resize"] += 1
    return _orig_resize(*a, **k)


def mv(*a, **k):
    stat["move"] += 1
    return _orig_move(*a, **k)


bar.resize = rs
bar.move = mv

_orig_top = bar.force_topmost


def top():
    stat["topmost"] += 1
    return _orig_top()


bar._top_timer.timeout.disconnect()
bar._top_timer.timeout.connect(top)

print("最小化前 geo:", bar.geometry())
bar.minimize_bar()
app.processEvents()
time.sleep(0.6)
app.processEvents()
print("最小化后 isMinimized:", bar.isMinimized())

t0 = time.time()
n = 0
MIN = 6.0
while time.time() - t0 < MIN:
    # 每 0.4s 一条 partial，模拟真实引擎
    if (time.time() - t0) * 2.5 > n:
        n += 1
        bar.on_message({"partial": "正在识别的第%d个片段文本" % n})
        bar.on_message({"final": "定稿句子%d号内容" % n})
    app.processEvents()
    time.sleep(0.01)

print("最小化 %.0fs 内 partial 条数: %d" % (MIN, n))
print("  resize 调用 =", stat["resize"])
print("  move   调用 =", stat["move"])
print("  topmost调用 =", stat["topmost"])
print("  isMinimized =", bar.isMinimized(), " (期望 True)")
print("  isVisible   =", bar.isVisible())
print("  异常数      =", len(errs))
for e in errs[:1]:
    print(e[:600])

bar.on_message({"final": "还原前的最后一句"})
app.processEvents()
print("还原前 label 尾部:", repr(bar.lbl_main.text()[-14:]))
bar.show_bar()
app.processEvents()
time.sleep(0.4)
app.processEvents()
print("还原后 isMinimized:", bar.isMinimized(), "visible:", bar.isVisible())
bar.on_message({"final": "还原后的新句子"})
app.processEvents()
time.sleep(0.15)
app.processEvents()
print("还原后 label 尾部:", repr(bar.lbl_main.text()[-16:]))
