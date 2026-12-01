# -*- coding: utf-8 -*-
"""实时字幕条：圆角半透明置顶窗口，带工具栏 / 设置面板 / 托盘图标。

交互：
- 鼠标移到字幕条上 → 右上角出现工具栏（A- A+ 设置 关闭）
- 右键 → 菜单（设置 / 字号 / 鼠标穿透 / 隐藏）
- 拖动字幕条任意空白处 → 移动位置
- Ctrl+滚轮 → 缩放字号
- 托盘图标 → 显示 / 设置 / 退出
"""
import json
import socket
import sys
import threading
import ctypes

from PySide6.QtCore import (QEasingCurve, QEvent, QParallelAnimationGroup, QPoint,
                            QPropertyAnimation, QRect, QSize, Qt, QTimer, Signal)
from PySide6.QtGui import (QAction, QColor, QCursor, QFont, QFontMetrics, QIcon,
                           QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox,
                               QDialog, QHBoxLayout, QLabel, QMenu, QPushButton,
                               QSizePolicy, QSlider, QSpinBox, QSystemTrayIcon,
                               QToolButton, QVBoxLayout, QWidget)

CONFIG_PATH = r"D:\apps\GPUCaptions\config.json"
PORT = 23315

DEFAULTS = {
    "font_size": 30,
    "font_family": "Microsoft YaHei UI",
    "text_color": "#FFFFFF",
    "partial_color": "#9AA0AE",
    "bg_alpha": 78,
    "width": 900,
    "max_lines": 2,
    "show_partial": True,
    "click_through": False,
    "close_action": "background",   # "background" 关闭到后台 | "quit" 直接退出程序
    "pos_x": -1,
    "pos_y": -1,
}

BTN_QSS = """QToolButton {
    background: rgba(255,255,255,0.12);
    color: #F2F2F8;
    border: none;
    border-radius: 9px;
    padding: 4px 11px;
    font-size: 13px;
}
QToolButton:hover { background: rgba(255,255,255,0.28); color: #FFFFFF; }
QToolButton:pressed { background: rgba(255,255,255,0.40); }
"""


def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
    except Exception:
        return dict(DEFAULTS)


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _is_cjk(s):
    return any("\u4e00" <= ch <= "\u9fff" for ch in s)


def _join_sentences(parts):
    """把多句接成一段：中文直接相连，西文之间补空格。"""
    out = ""
    for p in parts:
        if not p:
            continue
        if out and not _is_cjk(out[-1] + p[:1]):
            out += " "
        out += p
    return out


class SettingsDialog(QDialog):
    """字号 / 字体 / 颜色 / 背景浓度 / 宽度 / 预览开关。改动立即生效。"""

    def __init__(self, bar):
        super().__init__(None)
        self.bar = bar
        self.setWindowTitle("字幕条设置")
        self.setModal(False)
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        self.setStyleSheet("""
            QDialog { background: #1C1C22; color: #EDEDF2; }
            QLabel { color: #C9C9D4; font-size: 13px; }
            QPushButton {
                background: #2E2E38; color: #EDEDF2; border: none;
                border-radius: 8px; padding: 7px 16px; font-size: 13px;
            }
            QPushButton:hover { background: #3C3C4A; }
            QSpinBox, QComboBox {
                background: #2A2A34; color: #EDEDF2; border: 1px solid #3A3A46;
                border-radius: 7px; padding: 5px 8px; font-size: 13px;
            }
            QSlider::groove:horizontal {
                height: 5px; background: #33333D; border-radius: 3px;
            }
            QSlider::sub-page:horizontal { background: #5B8CFF; border-radius: 3px; }
            QSlider::handle:horizontal {
                width: 15px; margin: -6px 0; border-radius: 7px; background: #FFFFFF;
            }
            QCheckBox { color: #C9C9D4; font-size: 13px; }
        """)
        self.setFixedWidth(400)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(14)

        # 字号
        row = QHBoxLayout()
        row.addWidget(QLabel("字号"))
        self.sl_size = QSlider(Qt.Horizontal)
        self.sl_size.setRange(14, 72)
        self.sl_size.setValue(self.bar.cfg["font_size"])
        self.sl_size.valueChanged.connect(self.on_size)
        row.addWidget(self.sl_size, 1)
        self.sp_size = QSpinBox()
        self.sp_size.setRange(14, 72)
        self.sp_size.setValue(self.bar.cfg["font_size"])
        self.sp_size.valueChanged.connect(self.on_size)
        row.addWidget(self.sp_size)
        root.addLayout(row)

        # 字体
        row = QHBoxLayout()
        row.addWidget(QLabel("字体"))
        self.cb_font = QComboBox()
        self.cb_font.addItems(["Microsoft YaHei UI", "Microsoft YaHei",
                               "SimHei", "SimSun", "KaiTi", "Segoe UI"])
        self.cb_font.setCurrentText(self.bar.cfg["font_family"])
        self.cb_font.currentTextChanged.connect(self.on_font)
        row.addWidget(self.cb_font, 1)
        root.addLayout(row)

        # 文字颜色
        row = QHBoxLayout()
        row.addWidget(QLabel("文字颜色"))
        self.btn_color = QPushButton("选择…")
        self.btn_color.clicked.connect(self.on_color)
        row.addWidget(self.btn_color, 1)
        self.lb_swatch = QLabel()
        self.lb_swatch.setFixedSize(48, 24)
        self.update_swatch()
        row.addWidget(self.lb_swatch)
        root.addLayout(row)

        # 背景浓度
        row = QHBoxLayout()
        row.addWidget(QLabel("背景浓度"))
        self.sl_bg = QSlider(Qt.Horizontal)
        self.sl_bg.setRange(0, 100)
        self.sl_bg.setValue(self.bar.cfg["bg_alpha"])
        self.sl_bg.valueChanged.connect(self.on_bg)
        row.addWidget(self.sl_bg, 1)
        self.sp_bg = QSpinBox()
        self.sp_bg.setRange(0, 100)
        self.sp_bg.setValue(self.bar.cfg["bg_alpha"])
        self.sp_bg.valueChanged.connect(self.on_bg)
        row.addWidget(self.sp_bg)
        root.addLayout(row)

        # 尺寸
        row = QHBoxLayout()
        row.addWidget(QLabel("窗口宽度"))
        self.sp_width = QSpinBox()
        self.sp_width.setRange(260, 1600)
        self.sp_width.setSingleStep(40)
        self.sp_width.setValue(self.bar.width())
        self.sp_width.valueChanged.connect(self.on_width)
        row.addWidget(self.sp_width)
        row.addSpacing(12)
        row.addWidget(QLabel("最多行数"))
        self.sp_lines = QSpinBox()
        self.sp_lines.setRange(1, 6)
        self.sp_lines.setValue(self.bar.cfg["max_lines"])
        self.sp_lines.valueChanged.connect(self.on_lines)
        row.addWidget(self.sp_lines)
        root.addLayout(row)

        # 开关
        self.cb_partial = QCheckBox("显示实时预览（识别中的句子）")
        self.cb_partial.setChecked(self.bar.cfg["show_partial"])
        self.cb_partial.toggled.connect(self.on_partial)
        root.addWidget(self.cb_partial)

        self.cb_through = QCheckBox("鼠标穿透（完全不挡视频点击）")
        self.cb_through.setChecked(self.bar.cfg["click_through"])
        self.cb_through.toggled.connect(self.on_through)
        root.addWidget(self.cb_through)

        # 关闭按钮的行为
        row = QHBoxLayout()
        row.addWidget(QLabel("点关闭按钮时"))
        self.cb_close = QComboBox()
        self.cb_close.addItem("转到后台（暂停识别，释放占用）", "background")
        self.cb_close.addItem("直接退出程序", "quit")
        cur = self.bar.cfg.get("close_action", "background")
        self.cb_close.setCurrentIndex(1 if cur == "quit" else 0)
        self.cb_close.currentIndexChanged.connect(self.on_close_action)
        row.addWidget(self.cb_close, 1)
        root.addLayout(row)

        tip = QLabel("提示：拖动字幕条可移动位置，Ctrl+滚轮可快速缩放字号。\n"
                     "「—」最小化到任务栏，识别继续；从托盘点图标可随时恢复。")
        tip.setStyleSheet("color:#6F6F80; font-size:12px;")
        tip.setWordWrap(True)
        root.addWidget(tip)

        row = QHBoxLayout()
        btn_reset = QPushButton("恢复默认")
        btn_reset.clicked.connect(self.on_reset)
        row.addWidget(btn_reset)
        row.addStretch(1)
        btn_ok = QPushButton("完成")
        btn_ok.clicked.connect(self.close)
        row.addWidget(btn_ok)
        root.addLayout(row)

    def _apply(self):
        save_config(self.bar.cfg)
        self.bar.apply_style()

    def on_size(self, v):
        self.bar.cfg["font_size"] = int(v)
        self.sl_size.blockSignals(True); self.sl_size.setValue(int(v)); self.sl_size.blockSignals(False)
        self.sp_size.blockSignals(True); self.sp_size.setValue(int(v)); self.sp_size.blockSignals(False)
        self._apply()

    def on_font(self, name):
        self.bar.cfg["font_family"] = name
        self._apply()

    def on_bg(self, v):
        self.bar.cfg["bg_alpha"] = int(v)
        self.sp_bg.blockSignals(True); self.sp_bg.setValue(int(v)); self.sp_bg.blockSignals(False)
        self._apply()

    def on_width(self, v):
        self.bar.cfg["width"] = int(v)
        self.bar.resize(int(v), self.bar.height())
        save_config(self.bar.cfg)

    def on_lines(self, v):
        self.bar.cfg["max_lines"] = int(v)
        save_config(self.bar.cfg)
        self.bar.render_caption()

    def on_partial(self, v):
        self.bar.cfg["show_partial"] = bool(v)
        self.bar.refresh_text()
        save_config(self.bar.cfg)

    def on_through(self, v):
        self.bar.cfg["click_through"] = bool(v)
        self.bar.set_through(bool(v))
        save_config(self.bar.cfg)

    def on_close_action(self, idx):
        self.bar.cfg["close_action"] = ("quit" if idx == 1 else "background")
        save_config(self.bar.cfg)

    def on_color(self):
        c = QColorDialog.getColor(QColor(self.bar.cfg["text_color"]), self,
                                  "选择文字颜色")
        if c.isValid():
            self.bar.cfg["text_color"] = c.name()
            self.update_swatch()
            self._apply()

    def update_swatch(self):
        self.lb_swatch.setStyleSheet(
            "background:%s; border:1px solid #4A4A58; border-radius:6px;"
            % self.bar.cfg["text_color"])

    def on_reset(self):
        self.bar.cfg.update({k: v for k, v in DEFAULTS.items()
                             if k not in ("pos_x", "pos_y")})
        self.sl_size.setValue(self.bar.cfg["font_size"])
        self.sp_size.setValue(self.bar.cfg["font_size"])
        self.sl_bg.setValue(self.bar.cfg["bg_alpha"])
        self.sp_bg.setValue(self.bar.cfg["bg_alpha"])
        self.sp_width.setValue(self.bar.cfg["width"])
        self.sp_lines.setValue(self.bar.cfg["max_lines"])
        self.cb_font.setCurrentText(self.bar.cfg["font_family"])
        self.cb_partial.setChecked(self.bar.cfg["show_partial"])
        self.cb_through.setChecked(self.bar.cfg["click_through"])
        self.cb_close.setCurrentIndex(
            1 if self.bar.cfg.get("close_action") == "quit" else 0)
        self.update_swatch()
        self._apply()
        self.bar.resize(self.bar.cfg["width"], self.bar.height())


class ControlPanel(QWidget):
    """悬停时从字幕条上沿弹起的小圆角控制胶囊。

    独立悬浮窗（Qt.Tool），可以画在字幕条外面，也不占字幕文字的显示面积。
    """

    SHADOW = 10       # 留给柔和阴影的边距

    def __init__(self, bar):
        super().__init__(bar, Qt.Tool | Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.bar = bar
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setStyleSheet(BTN_QSS)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(self.SHADOW + 8, self.SHADOW + 5,
                               self.SHADOW + 8, self.SHADOW + 5)
        lay.setSpacing(6)
        for text, tip, slot in (
                ("复制", "复制当前这句字幕", bar.copy_text),
                ("A−", "缩小字号", lambda: bar.nudge_size(-2)),
                ("A+", "放大字号", lambda: bar.nudge_size(2)),
                ("设置", "打开设置", bar.open_settings),
                ("—", "最小化到任务栏（识别继续）", bar.minimize_bar),
                ("✕", "关闭（按设置：退出程序或转后台）", bar.close_bar)):
            b = QToolButton(self)
            b.setText(text)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(slot)
            lay.addWidget(b)
        self.adjustSize()

        self._anim_pos = QPropertyAnimation(self, b"pos", self)
        self._anim_pos.setDuration(240)
        self._anim_pos.setEasingCurve(QEasingCurve.OutBack)
        self._anim_op = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim_op.setDuration(150)
        self._anim_op.finished.connect(self._after_fade)
        self._group = QParallelAnimationGroup(self)
        self._group.addAnimation(self._anim_pos)
        self._group.addAnimation(self._anim_op)
        self._hiding = False
        self.setWindowOpacity(0.0)
        self.hide()

    def target_pos(self):
        """贴在字幕条正上方居中；上方没空间就翻到下面。"""
        bar = self.bar
        g = bar.mapToGlobal(QPoint(0, 0))
        x = g.x() + (bar.width() - self.width()) // 2
        y = g.y() - self.height() + 10
        scr = bar.screen().availableGeometry()
        if y < scr.top():
            y = g.y() + bar.height() - 10
        x = max(scr.left() + 4, min(x, scr.right() - self.width() - 4))
        return QPoint(x, y)

    def pop_up(self):
        if self.isVisible() and not self._hiding:
            return
        self._hiding = False
        self.adjustSize()
        tgt = self.target_pos()
        self._group.stop()
        self._anim_op.setDuration(150)
        self._anim_pos.setStartValue(QPoint(tgt.x(), tgt.y() + 14))
        self._anim_pos.setEndValue(tgt)
        self._anim_op.setStartValue(0.0)
        self._anim_op.setEndValue(1.0)
        self.move(tgt.x(), tgt.y() + 14)
        self.show()
        self.raise_()
        self._group.start()

    def fade_out(self):
        if not self.isVisible() or self._hiding:
            return
        self._hiding = True
        self._group.stop()
        self._anim_op.setDuration(130)
        self._anim_op.setStartValue(self.windowOpacity())
        self._anim_op.setEndValue(0.0)
        self._anim_op.start()

    def follow(self):
        """字幕条移动 / 改高度时贴着它走。"""
        if self.isVisible() and not self._hiding:
            self.move(self.target_pos())

    def _after_fade(self):
        if self._hiding:
            self.hide()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        pill = QRect(0, 0, self.width(), self.height()).adjusted(
            self.SHADOW, self.SHADOW, -self.SHADOW, -self.SHADOW)
        for i, alpha in ((6, 12), (4, 18), (2, 24)):      # 柔和外阴影
            sp = QPainterPath()
            sp.addRoundedRect(pill.adjusted(-i, -i + 1, i, i + 1),
                              14 + i, 14 + i)
            p.fillPath(sp, QColor(0, 0, 0, alpha))
        path = QPainterPath()
        path.addRoundedRect(pill, 14, 14)
        p.fillPath(path, QColor(26, 26, 33, 243))
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawPath(path)


class CaptionBar(QWidget):
    message_received = Signal(dict)

    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.finals = []
        self.partial = ""
        self.status = "等待开始…"
        self.settings_dlg = None
        self.tray = None
        self._hover = False
        self._full = ""
        self._color = "#FFFFFF"
        self._pause_ev = None          # 暂停事件句柄，进程内只创建一次（见 set_pause）
        self._dirty = False            # 最小化期间有新字幕，还原后要补一次重绘

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setWindowTitle("实时字幕")
        self.setMinimumSize(260, 64)
        self.resize(int(self.cfg["width"]), 100)

        # 字幕文字（只显示当前这一句：识别中灰色，定稿变白色）
        # 窗口宽度越大 / 字号越小，显示的字越多；放不下时只保留最新尾部。
        self.lbl_main = QLabel(self)
        self.lbl_main.setWordWrap(True)
        self.lbl_main.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
        self.lbl_main.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.lbl_main.setMinimumWidth(40)
        self.lbl_main.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(26, 12, 26, 12)
        self.root.setSpacing(0)
        self.root.addWidget(self.lbl_main)

        # 控制胶囊（第二层悬浮窗，悬停才从上方弹起，不占字幕布局）
        self.panel = ControlPanel(self)

        self.apply_style()
        self.reposition()
        self.setup_tray()

        # 拖动/拉伸结束后把几何信息落盘
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._save_geometry)

        # 定时重申置顶，避免被其他窗口压下去
        self._top_timer = QTimer(self)
        self._top_timer.timeout.connect(self.force_topmost)
        self._top_timer.start(2000)

        # 鼠标离开字幕条/胶囊后自动收起胶囊
        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(160)
        self._hover_timer.timeout.connect(self._check_hover)

    def force_topmost(self):
        # 最小化/隐藏时不要碰窗口：SetWindowPos(TOPMOST) 作用在最小化窗口上
        # 会和任务栏还原互相冲突，而且最小化期间置顶毫无意义。
        if not self.isVisible() or self.isMinimized():
            return
        scr = self.screen().availableGeometry()
        if self.width() > scr.width() - 24 or not self.geometry().intersects(scr):
            self.reposition()          # 屏幕旋转 / 换屏后自动收回可见范围
        try:
            hwnd = int(self.winId())
            HWND_TOPMOST = -1
            SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
            ctypes.windll.user32.SetWindowPos(
                hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
        except Exception:
            pass

    # ---------------- 外观 ----------------
    def apply_style(self):
        f = QFont(self.cfg["font_family"])
        f.setPixelSize(int(self.cfg["font_size"]))
        f.setWeight(QFont.DemiBold)
        self.lbl_main.setFont(f)
        self.refresh_text()

    def _compose(self):
        """把最近几句连成一段，让文字框尽量填满、上下文不断。

        只保留尾部（最新的话），前端多出来的部分由 _fit_text 按像素裁掉。
        """
        text = _join_sentences(self.finals[-12:])
        text = text[-600:]
        if self.partial and self.cfg.get("show_partial", True):
            text += self.partial
        return text

    def refresh_text(self):
        # 识别中的预览和定稿都用正文颜色：字幕清晰优先
        if self.partial or self.finals:
            self._full, self._color = self._compose(), self.cfg["text_color"]
        else:
            self._full, self._color = self.status, self.cfg["partial_color"]
        self.render_caption()

    # ---------------- 排版：高度永远贴合文字 ----------------
    def _inner_w(self):
        cm = self.root.contentsMargins()
        return max(80, self.width() - cm.left() - cm.right())

    def _need_h(self, text, inner):
        """这段文字在宽度 inner 下需要的高度（不含内边距）。"""
        self.lbl_main.setText(text)
        h = self.lbl_main.heightForWidth(inner)
        return h if h > 0 else QFontMetrics(self.lbl_main.font()).lineSpacing()

    def _fit_text(self, text, inner, avail):
        """放不下时只保留最尾部（最新的话），前面加省略号。"""
        if not text or self._need_h(text, inner) <= avail:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self._need_h("…" + text[-mid:], inner) <= avail:
                lo = mid
            else:
                hi = mid - 1
        return ("…" + text[-lo:]) if lo else text

    def render_caption(self):
        """按当前宽度 / 行数上限渲染文字，并把窗口高度收紧到文字实际高度。"""
        if getattr(self, "_rendering", False):
            return
        self._rendering = True
        try:
            cm = self.root.contentsMargins()
            inner = self._inner_w()
            line_h = QFontMetrics(self.lbl_main.font()).lineSpacing()
            lines = max(1, int(self.cfg.get("max_lines", 2)))
            # 用真实多行文本量高度：Qt 多行比 lineSpacing 每行多几个像素
            avail = self._need_h("\n".join(["字"] * lines), inner)
            text = self._fit_text(self._full, inner, avail)
            self.lbl_main.setStyleSheet(
                "background: transparent; color: %s;" % self._color)
            self.lbl_main.setText(text)
            self.root.invalidate()
            need = cm.top() + cm.bottom() + min(self._need_h(text, inner), avail)
            need = max(64, int(need) + 2)
            if need != self.height():
                self._resize_keep_bottom(need)
            if getattr(self, "_place_pending", False) and self.isVisible():
                self._place_pending = False
                self.reposition()          # 高度定稿后再定位，避免初始偏移
            self.panel.follow()
            self.update()
        finally:
            self._rendering = False

    def _resize_keep_bottom(self, h):
        """改高度时固定底边，窗口向上生长，不往视频上多压。"""
        old = self.height()
        self.resize(self.width(), int(h))
        if self.isVisible() and self.height() != old:
            self.move(self.x(), self.y() + old - self.height())

    def showEvent(self, e):
        super().showEvent(e)
        self.render_caption()
        if not getattr(self, "_placed", False):
            self._placed = True
            self._place_pending = True

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "panel"):
            self.panel.follow()
        if not getattr(self, "_rendering", False):
            self.render_caption()      # 宽度变了立刻重排，显示的字数随之变化

    def moveEvent(self, e):
        super().moveEvent(e)
        if hasattr(self, "panel"):
            self.panel.follow()
        if getattr(self, "_placed", False):
            self._save_timer.start()

    def _save_geometry(self):
        self.cfg["pos_x"] = self.x()
        self.cfg["pos_y"] = self.y()
        self.cfg["width"] = self.width()
        save_config(self.cfg)

    def reposition(self):
        """放到屏幕底部居中（全部用 Qt 逻辑坐标，避免 DPI 换算错位）。"""
        scr = self.screen().availableGeometry()
        maxw = max(260, scr.width() - 24)
        if self.width() > maxw:            # 竖屏 / 小屏时不许超出屏幕
            self.resize(maxw, self.height())
        if self.cfg["pos_x"] >= 0 and self.cfg["pos_y"] >= 0:
            x, y = self.cfg["pos_x"], self.cfg["pos_y"]
        else:
            x = scr.center().x() - self.width() // 2
            y = scr.bottom() - self.height() - 60
        x = max(scr.left(), min(x, scr.right() - self.width()))
        y = max(scr.top(), min(y, scr.bottom() - self.height()))
        self.move(int(x), int(y))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRect(0, 0, self.width(), self.height())
        path = QPainterPath()
        path.addRoundedRect(r.adjusted(1, 1, -1, -1), 18, 18)
        a = int(self.cfg["bg_alpha"] * 2.55)
        p.fillPath(path, QColor(16, 16, 20, a))
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.drawPath(path)

    # ---------------- 鼠标：拖动/拉伸交给系统（Qt 官方无边框窗口做法） ----------------
    EDGE = 10         # 左右边缘拉伸热区

    def _edges_at(self, pos):
        edges = Qt.Edges()
        if pos.x() <= self.EDGE:
            edges |= Qt.LeftEdge
        elif pos.x() >= self.width() - self.EDGE:
            edges |= Qt.RightEdge
        return edges

    def enterEvent(self, e):
        self._hover = True
        self.panel.pop_up()
        self._hover_timer.start()

    def leaveEvent(self, e):
        self._hover = False
        self.unsetCursor()

    def _check_hover(self):
        """鼠标在字幕条或胶囊上时保持胶囊，离开则淡出收起。"""
        pos = QCursor.pos()
        over_bar = self.rect().contains(self.mapFromGlobal(pos))
        over_panel = self.panel.isVisible() and self.panel.rect().contains(
            self.panel.mapFromGlobal(pos))
        if over_bar:
            self.panel.follow()
        elif not over_panel:
            self.panel.fade_out()
            self._hover_timer.stop()

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.show_menu(e.globalPosition().toPoint())
            return
        if e.button() != Qt.LeftButton:
            return
        wh = self.windowHandle()
        if wh is None:
            return
        edges = self._edges_at(e.position().toPoint())
        if edges:
            wh.startSystemResize(edges)     # 系统拉伸：宽度变化后文字自动重排
        else:
            wh.startSystemMove()            # 整条任意位置都能拖动

    def mouseMoveEvent(self, e):
        if self._edges_at(e.position().toPoint()):
            self.setCursor(Qt.SizeHorCursor)
        else:
            self.setCursor(Qt.SizeAllCursor)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.nudge_size(2 if e.angleDelta().y() > 0 else -2)

    # ---------------- 菜单 / 动作 ----------------
    def show_menu(self, pos):
        m = QMenu(self)
        m.setStyleSheet("""
            QMenu { background:#22222A; color:#EDEDF2; border:1px solid #3A3A46;
                    border-radius:8px; padding:6px; }
            QMenu::item { padding:6px 22px; border-radius:6px; }
            QMenu::item:selected { background:#3C3C4A; }
        """)
        m.addAction("设置…", self.open_settings)
        sub = m.addMenu("字号")
        sub.addAction("放大", lambda: self.nudge_size(2))
        sub.addAction("缩小", lambda: self.nudge_size(-2))
        sub.addSeparator()
        for s in (16, 20, 24, 28, 30, 36, 44, 56):
            sub.addAction(str(s), lambda s=s: self.set_size(s))
        m.addSeparator()
        m.addAction("复制当前字幕", self.copy_text)
        act_through = m.addAction("鼠标穿透")
        act_through.setCheckable(True)
        act_through.setChecked(self.cfg["click_through"])
        act_through.triggered.connect(self.set_through)
        m.addAction("回到屏幕底部中间", self.reset_pos)
        m.addSeparator()
        m.addAction("关闭字幕条", self.close_bar)
        m.exec(pos)

    def nudge_size(self, delta):
        self.set_size(self.cfg["font_size"] + delta)

    def set_size(self, v):
        self.cfg["font_size"] = max(14, min(72, int(v)))
        save_config(self.cfg)
        self.apply_style()
        if self.settings_dlg:
            self.settings_dlg.sl_size.setValue(self.cfg["font_size"])
            self.settings_dlg.sp_size.setValue(self.cfg["font_size"])

    def copy_text(self):
        txt = self.lbl_main.text().lstrip("…")
        if not txt:
            txt = self._compose()
        if txt:
            QApplication.clipboard().setText(txt)

    def set_through(self, on):
        self.cfg["click_through"] = bool(on)
        save_config(self.cfg)
        self.setWindowFlag(Qt.WindowTransparentForInput, bool(on))
        self.show()
        if on:
            self.panel.hide()
            self.panel.setWindowOpacity(0.0)
            if self.tray:
                self.tray.showMessage("实时字幕", "已开启鼠标穿透，可在托盘图标里关闭",
                                      QSystemTrayIcon.Information, 2500)
        if self.settings_dlg:
            self.settings_dlg.cb_through.setChecked(bool(on))

    def reset_pos(self):
        self.cfg["pos_x"] = -1
        self.cfg["pos_y"] = -1
        save_config(self.cfg)
        self.reposition()

    def open_settings(self):
        if self.settings_dlg is None:
            self.settings_dlg = SettingsDialog(self)
        self.settings_dlg.show()
        self.settings_dlg.raise_()
        self.settings_dlg.activateWindow()

    def close_bar(self):
        """✕ 按钮：按设置决定「关闭程序」还是「到后台」。"""
        if self.cfg.get("close_action", "background") == "quit":
            self.quit_all()
            return
        self.hide_to_background()

    def hide_to_background(self):
        """进后台：藏起 UI 并让引擎进程整个退出，真正做到零占用。"""
        self.panel.hide()
        self.hide()
        self.set_pause(True)
        if self.tray:
            self.tray.showMessage(
                "实时字幕",
                "已转入后台，识别已暂停。点击托盘图标可恢复。",
                QSystemTrayIcon.Information, 2500)

    def set_pause(self, on):
        """置位/清除暂停事件，通知监督进程停止或拉起引擎。

        两个坑：
        1) ctypes.windll 默认把句柄当 c_int（64 位截断）、字符串走 ANSI 版，
           必须显式声明 argtypes/restype，否则 OpenEventW 恒失败。
        2) 命名内核对象在最后一个句柄关闭时销毁，所以句柄要常驻本进程，
           不能设完就关——否则引擎那边永远等不到这个事件。
        """
        try:
            from ctypes import wintypes
            k32 = ctypes.windll.kernel32
            k32.CreateEventW.restype = wintypes.HANDLE
            k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL,
                                         wintypes.BOOL, wintypes.LPCWSTR]
            k32.SetEvent.restype = wintypes.BOOL
            k32.SetEvent.argtypes = [wintypes.HANDLE]
            k32.ResetEvent.restype = wintypes.BOOL
            k32.ResetEvent.argtypes = [wintypes.HANDLE]

            if getattr(self, "_pause_ev", None) is None:
                self._pause_ev = k32.CreateEventW(
                    None, True, False, "Local\\GPUCaptionsPause")
            ev = self._pause_ev
            if not ev:
                return
            if on:
                k32.SetEvent(ev)
            else:
                k32.ResetEvent(ev)
        except Exception:
            pass

    def minimize_bar(self):
        """最小化到任务栏（不是后台）：引擎继续跑，切回来字幕就是最新的。"""
        self.panel.hide()
        self.showMinimized()

    # ---------------- 托盘 ----------------
    def make_icon(self):
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRect(2, 10, 60, 44), 12, 12)
        p.fillPath(path, QColor(28, 28, 36))
        p.setPen(QPen(QColor(120, 160, 255), 3))
        p.drawPath(path)
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(26)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255))
        p.drawText(QRect(2, 10, 60, 44), Qt.AlignCenter, "字")
        p.end()
        return QIcon(pm)

    def setup_tray(self):
        self.tray = QSystemTrayIcon(self.make_icon(), self)
        self.tray.setToolTip("实时字幕")
        m = QMenu()
        m.setStyleSheet("""
            QMenu { background:#22222A; color:#EDEDF2; border:1px solid #3A3A46;
                    border-radius:8px; padding:6px; }
            QMenu::item { padding:6px 22px; border-radius:6px; }
            QMenu::item:selected { background:#3C3C4A; }
        """)
        m.addAction("显示字幕条", self.show_bar)
        m.addAction("设置…", self.open_settings)
        m.addSeparator()
        m.addAction("退出", self.quit_all)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(
            lambda reason: self.show_bar()
            if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def show_bar(self):
        # 从托盘/任务栏恢复：先解除暂停，监督进程会自动把引擎拉起来
        self.set_pause(False)
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        # 最小化期间攒下的新字幕在这里补画：minimized 状态下 resizeEvent
        # 不触发，不补这一下就会停在最小化那一刻的旧文本（表现为「卡死」）
        if self._dirty:
            self._dirty = False
        self.refresh_text()

    def changeEvent(self, e):
        """从最小化还原时补重绘。"""
        super().changeEvent(e)
        if (e.type() == QEvent.WindowStateChange
                and not self.isMinimized() and self._dirty):
            self._dirty = False
            self.refresh_text()

    def closeEvent(self, e):
        """窗口关闭（Alt+F4 / 任务栏关闭）：按设置决定退出还是转后台。

        转后台时不能真的走 Qt 的默认关闭，否则进程结束、托盘没了；
        这里拦下来改成隐藏。
        """
        if self.cfg.get("close_action", "background") == "quit":
            save_config(self.cfg)
            e.accept()
            return
        e.ignore()
        self.hide_to_background()

    def quit_all(self):
        save_config(self.cfg)
        self.set_pause(True)          # 让监督进程别再拉起引擎
        if self.tray:
            self.tray.hide()
        QApplication.quit()

    # ---------------- 收消息 ----------------
    def _caption_changed(self):
        """有新字幕。最小化/隐藏时只记脏标记，还原时补重绘。

        最小化状态下 render_caption 里的 resize/move 都是无谓开销，
        而且 Windows 对最小化窗口处理这些调用容易把窗口状态弄乱。
        """
        if self.isMinimized() or not self.isVisible():
            self._dirty = True
            return
        self.refresh_text()

    def on_message(self, msg):
        if "final" in msg:
            t = str(msg["final"]).strip()
            if t:
                self.finals.append(t)
                self.finals = self.finals[-20:]
                self.partial = ""
                self._caption_changed()
        elif "partial" in msg:
            t = str(msg["partial"]).strip()
            if t and t != self.partial:
                self.partial = t
                self._caption_changed()
        elif "status" in msg:
            self.status = str(msg["status"])
            if not self.finals and not self.partial:
                self._caption_changed()

    def start_server(self):
        def serve():
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", PORT))
            srv.listen(4)
            while True:
                conn, _ = srv.accept()
                buf = b""
                while True:
                    data = conn.recv(8192)
                    if not data:
                        break
                    buf += data
                    while b"\n" in buf:
                        raw, buf = buf.split(b"\n", 1)
                        try:
                            msg = json.loads(raw.decode("utf-8"))
                        except Exception:
                            continue
                        self.message_received.emit(msg)
                conn.close()

        threading.Thread(target=serve, daemon=True).start()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("实时字幕")
    app.setQuitOnLastWindowClosed(False)   # 关掉窗口不退出，托盘还在
    bar = CaptionBar()
    bar.message_received.connect(bar.on_message)
    bar.show()
    bar.start_server()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
