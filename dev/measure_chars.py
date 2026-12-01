# -*- coding: utf-8 -*-
"""Measure at the user's real window width (1043) how many CJK chars fit per line."""
import os
import sys

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)
os.chdir(BASE)

from PySide6.QtGui import QFontDatabase, QFontMetrics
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

print("window width now =", bar.width(), " cfg width =", bar.cfg.get("width"))
cm = bar.root.contentsMargins()
# force the real width the user configured
bar.resize(int(bar.cfg.get("width", 1043)), bar.height())
app.processEvents()
inner = bar._inner_w()
print("inner_w at cfg width =", inner, " margins L/R =", cm.left(), cm.right())

fm = QFontMetrics(bar.lbl_main.font())
adv = fm.horizontalAdvance("\u5b57")
print("one CJK char advance =", adv, "px, font size =", bar.lbl_main.font().pointSize())
print("chars per line = %.1f" % (inner / float(adv)))

for w in (1043, 900, 1400, 1600):
    bar.resize(w, bar.height())
    app.processEvents()
    iw = bar._inner_w()
    print("  width=%4d  inner=%4d  chars/line=%.1f  chars/2lines=%.1f"
          % (w, iw, iw / float(adv), 2 * iw / float(adv)))

bar.resize(1043, bar.height())
app.processEvents()
iw = bar._inner_w()
h1 = bar._need_h("\u5b57" * 10, iw)
h2 = bar._need_h("\u5b57" * 10 + "\n" + "\u5b57" * 10, iw)
print("1-line text_h=%d  2-line text_h=%d  delta=%d" % (h1, h2, h2 - h1))
bar.close()
