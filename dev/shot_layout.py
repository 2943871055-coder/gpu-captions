# -*- coding: utf-8 -*-
"""把字幕条在几种状态下渲染成 PNG，用来肉眼检查排版。

用 offscreen 平台渲染，不弹窗；字体从 C:/Windows/Fonts 显式加载，
否则 offscreen 平台找不到字体，中文全是方块。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QImage, QPainter, QFontDatabase
from PySide6.QtWidgets import QApplication

import ui

app = QApplication(sys.argv)

for fn in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc"):
    p = "C:/Windows/Fonts/" + fn
    if os.path.exists(p):
        QFontDatabase.addApplicationFont(p)

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
os.makedirs(OUT, exist_ok=True)


def shot(bar, name):
    bar.render_caption()
    app.processEvents()
    img = QImage(bar.width(), bar.height(), QImage.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    # 字幕条背景是半透明的，垫一层深色底才看得清白字
    p.fillRect(0, 0, bar.width(), bar.height(), QColor(28, 30, 36))
    bar.render(p, QPoint(0, 0))
    p.end()
    path = os.path.join(OUT, name + ".png")
    img.save(path)
    print("saved", path, img.width(), "x", img.height())
    print("   text = %r" % bar.lbl_main.text())


# 用用户真实的设置：宽 1043、1 行、字号 27
bar = ui.CaptionBar()
bar.cfg["width"] = 1043
bar.cfg["max_lines"] = 1
bar.cfg["font_size"] = 27
bar.apply_style()
bar.show()

bar.on_message({"final": "这张图给出了用四片二幺幺四扩展后的存储集阵列。"})
shot(bar, "1_one_final")

bar.on_message({"partial": "我们来看一下这个存储器的位扩展电路"})
shot(bar, "2_partial_short")

bar.on_message({"partial": "我们来看一下这个存储器的位扩展电路原理和实现方式"})
shot(bar, "3_partial_long")

bar.on_message({"final": "我们来看一下这个存储器的位扩展电路原理和实现方式。"})
shot(bar, "4_two_finals")

bar.on_message({"final": "最后我们再总结一下前面讲过的三种扩展方法及其适用范围。"})
shot(bar, "5_three_finals")

bar.close()
print("done")
