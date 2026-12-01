# -*- coding: utf-8 -*-
"""Render a side-by-side mock-up of caption layout strategies.

A: what ships today   - single line, centred, tail kept. Every new char re-centres
                        the line, so the first char slides left by half a glyph.
B: already tried      - single line, left aligned, tail cut. First char is pinned,
                        but once the text is wider than the bar the whole line
                        scrolls left, so the eye has to jump back to the start.
C: proposal           - two lines, left aligned, roll-up (BBC live caption
                        standard). A line that has been written never moves
                        horizontally again; the block only moves down one row.
"""
import os
import sys

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)
os.chdir(BASE)

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QFontMetrics, QImage, QPainter, QPen,
)
from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv)
FONT_FILE = "C:/Windows/Fonts/msyh.ttc"
if os.path.exists(FONT_FILE):
    QFontDatabase.addApplicationFont(FONT_FILE)

W = 1043
PAD_X = 26
INNER = W - PAD_X * 2
FS = 27
font = QFont("Microsoft YaHei UI", FS)
fm = QFontMetrics(font)
LH = fm.height()
BG = QColor(28, 30, 36)
TEXT = QColor(255, 255, 255)
ACC = QColor(255, 96, 96)
GREY = QColor(120, 126, 138)

S = "\u6211\u4eec\u6765\u770b\u4e00\u4e0b\u8fd9\u4e2a\u5b58\u50a8\u5668\u7684\u4f4d\u6269\u5c55\u7535\u8def\u539f\u7406\u548c\u5b9e\u73b0\u65b9\u5f0f"
FRAMES = [
    S[:8],
    S[:17],
    S[:33],
    S + "\uff0c" + "\u5e76\u4e14\u8fd8\u8981\u8003\u8651\u5730\u5740\u7ebf\u7684\u8fde\u63a5",
]


def wrap(text, width):
    lines, cur = [], ""
    for ch in text:
        if fm.horizontalAdvance(cur + ch) <= width or not cur:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


BOX_H = int(LH * 2) + 24
FRAME_STRIDE = BOX_H + 14
PANEL_H = 34 + len(FRAMES) * FRAME_STRIDE + 18


def draw_panel(p, x, y, w, title, mode):
    p.setPen(GREY)
    p.setFont(QFont("Microsoft YaHei UI", 15))
    p.drawText(QRect(x, y, w, 26), Qt.AlignLeft | Qt.AlignVCenter, title)

    top = y + 34
    for i, txt in enumerate(FRAMES):
        box = QRect(x, top + i * FRAME_STRIDE, w, BOX_H)
        p.fillRect(box, BG)
        p.setFont(font)
        base_y = box.y() + box.height() - 12

        if mode in ("center", "leftcut"):
            shown = txt
            while fm.horizontalAdvance(shown) > INNER and len(shown) > 1:
                shown = shown[1:]
            if mode == "center":
                tw = fm.horizontalAdvance(shown)
                tx = box.x() + (w - tw) // 2
            else:
                tx = box.x() + PAD_X
            p.setPen(TEXT)
            p.drawText(QPoint(tx, base_y), shown)
            marker = tx
        else:
            lines = wrap(txt, INNER)[-2:]
            ty = base_y - (len(lines) - 1) * LH
            p.setPen(TEXT)
            first_x = None
            for ln in lines:
                p.drawText(QPoint(box.x() + PAD_X, ty), ln)
                if first_x is None:
                    first_x = box.x() + PAD_X
                ty += LH
            marker = first_x

        p.setPen(QPen(ACC, 2))
        p.drawLine(marker, box.y() + 6, marker, box.y() + box.height() - 6)
        p.setFont(QFont("Microsoft YaHei UI", 12))
        p.setPen(ACC)
        p.drawText(QPoint(marker + 5, box.y() + 18), "x=%d" % (marker - x))


img = QImage(W + 40, 46 + 3 * PANEL_H + 8, QImage.Format_RGB32)
img.fill(QColor(18, 19, 23))
p = QPainter(img)
p.setRenderHint(QPainter.Antialiasing, True)
p.setRenderHint(QPainter.TextAntialiasing, True)

p.setPen(QColor(230, 232, 238))
p.setFont(QFont("Microsoft YaHei UI", 18))
p.drawText(QRect(20, 8, W, 28), Qt.AlignLeft | Qt.AlignVCenter,
           "\u5b57\u5e55\u5e03\u5c40\u65b9\u6848\u5bf9\u6bd4\uff08\u7ea2\u7ebf = \u6bcf\u4e00\u5e27\u91cc\u9996\u5b57\u7684\u6a2a\u5750\u6807\uff09")

draw_panel(p, 20, 46, W,
           "A \u5f53\u524d\uff1a\u5355\u884c\u5c45\u4e2d \u2014 \u9996\u5b57 x \u4ece 413 \u4e00\u8def\u6ed1\u5230 89\uff0c\u773c\u775b\u8ddf\u7740\u8dd1", "center")
draw_panel(p, 20, 46 + PANEL_H, W,
           "B \u4e0a\u4e00\u7248\uff1a\u5355\u884c\u5de6\u5bf9\u9f50 \u2014 \u9996\u5b57\u9489\u6b7b\u5728 x=26\uff0c\u4f46\u5c3e\u5df4\u4e00\u51fa\u6841\uff0c\u6574\u884c\u5f00\u59cb\u5de6\u79fb", "leftcut")
draw_panel(p, 20, 46 + 2 * PANEL_H, W,
           "C \u5efa\u8bae\uff1a\u4e24\u884c\u6eda\u52a8\uff08BBC \u76f4\u64ad\u5b57\u5e55\u6807\u51c6\uff09\u2014 \u5199\u5b8c\u7684\u884c\u4e0d\u518d\u6a2a\u5411\u52a8", "rollup")

p.end()
os.makedirs("dev/shots", exist_ok=True)
out = "dev/shots/proposal_compare.png"
img.save(out)
print("saved", out, img.width(), "x", img.height())
print("chars per line = %.1f   last frame chars = %d" % (INNER / float(fm.horizontalAdvance("\u5b57")), len(FRAMES[-1])))
