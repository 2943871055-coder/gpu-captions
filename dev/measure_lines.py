# -*- coding: utf-8 -*-
"""Measure caption bar height for 1 vs 2 lines with the user's real config."""
import json
import os
import sys

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)
os.chdir(BASE)

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv)
for f in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf"):
    p = os.path.join("C:/Windows/Fonts", f)
    if os.path.exists(p):
        QFontDatabase.addApplicationFont(p)

import ui

bar = ui.CaptionBar()
bar.show()
app.processEvents()

cm = bar.root.contentsMargins()
inner = bar._inner_w()
print("cfg max_lines =", bar.cfg.get("max_lines"), " width =", bar.cfg.get("width"))
print("inner_w =", inner, " margins =", cm.left(), cm.top(), cm.right(), cm.bottom())

for n in (1, 2, 3):
    probe = "\n".join(["\u5b57" * 5] * n)
    h = bar._need_h(probe, inner)
    total = cm.top() + cm.bottom() + h + 2
    print("lines=%d  text_h=%d  window_h=%d" % (n, h, max(64, int(total))))

# real content: one full line of 40 CJK chars vs two lines
long1 = "\u6211\u4eec\u6765\u770b\u4e00\u4e0b\u8fd9\u4e2a\u5b58\u50a8\u5668\u7684\u4f4d\u6269\u5c55\u7535\u8def\u539f\u7406\u548c\u5b9e\u73b0\u65b9\u5f0f"
print("sample chars =", len(long1))
print("one-line text_h =", bar._need_h(long1, inner))
print("two-line text_h =", bar._need_h(long1 + "\n" + long1, inner))
bar.close()
