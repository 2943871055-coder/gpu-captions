# -*- coding: utf-8 -*-
"""界面自动验证：显示字幕条 + 打开设置面板，供截图检查"""
import sys
sys.path.insert(0, r"D:\apps\GPUCaptions")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import ui

app = QApplication(sys.argv)
bar = ui.CaptionBar()
bar.message_received.connect(bar.on_message)
bar.show()
bar.on_message({"final": "同学们好，这节课我们学习数据结构的基本概念，首先看什么是线性表。"})
bar.on_message({"partial": "线性表的定义是：由零个或多个数据元素组成的有限序列，逻辑上相邻"})
QTimer.singleShot(1200, bar.open_settings)
QTimer.singleShot(60000, app.quit)
app.exec()
