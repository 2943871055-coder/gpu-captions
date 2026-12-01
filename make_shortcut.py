# -*- coding: utf-8 -*-
"""生成图标并在桌面建「实时字幕」快捷方式。

双击本文件（或用 python 执行）即可重建快捷方式，换机器 / 迁移目录后重跑一次。
产物：D:\\ProgramData\\GPUCaptions\\caption.ico 与 桌面\\实时字幕.lnk
"""
import os
import subprocess
import sys

BASE = r"D:\apps\GPUCaptions"
ICO = BASE + r"\caption.ico"
LNK_NAME = "实时字幕.lnk"


def build_icon():
    """离屏画一枚圆角「字」图标，导出多尺寸 ICO。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen

    app = QGuiApplication.instance() or QGuiApplication(sys.argv)

    sizes = (256, 128, 64, 48, 32, 16)
    images = []
    for s in sizes:
        img = QImage(s, s, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)
        # 圆角底板
        path = QPainterPath()
        m = max(1, s // 32)
        path.addRoundedRect(QRect(m, m, s - 2 * m, s - 2 * m), s * 0.22, s * 0.22)
        p.fillPath(path, QColor(24, 24, 32))
        p.setPen(QPen(QColor(96, 146, 255), max(1.0, s / 42)))
        p.drawPath(path)
        # 下沿字幕线
        p.setPen(QPen(QColor(96, 146, 255, 210), max(1.0, s / 32)))
        p.drawLine(int(s * 0.22), int(s * 0.76), int(s * 0.78), int(s * 0.76))
        # 字
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(int(s * 0.52))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255))
        p.drawText(QRect(0, int(-s * 0.04), s, int(s * 0.86)), Qt.AlignCenter, "字")
        p.end()
        images.append(img)

    # ICO 容器：每个尺寸塞一张 PNG（Vista 起支持）
    from PySide6.QtCore import QBuffer, QByteArray
    blobs = []
    for img in images:
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QBuffer.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        blobs.append((img.width(), bytes(ba)))

    head = bytearray()
    head += (0).to_bytes(2, "little")            # reserved
    head += (1).to_bytes(2, "little")            # type=icon
    head += len(blobs).to_bytes(2, "little")     # count
    offset = 6 + 16 * len(blobs)
    data = bytearray()
    for w, blob in blobs:
        head += bytes([0 if w >= 256 else w, 0 if w >= 256 else w, 0, 0])
        head += (1).to_bytes(2, "little")        # planes
        head += (32).to_bytes(2, "little")       # bpp
        head += len(blob).to_bytes(4, "little")
        head += offset.to_bytes(4, "little")
        data += blob
        offset += len(blob)
    with open(ICO, "wb") as f:
        f.write(bytes(head) + bytes(data))
    del app
    print("图标已生成：%s（%d 字节）" % (ICO, os.path.getsize(ICO)))


def make_shortcut():
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        cand = exe[:-len("python.exe")] + "pythonw.exe"
        if os.path.exists(cand):
            exe = cand
    runner = BASE + r"\runner.py"
    desk = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
        capture_output=True, text=True).stdout.strip()
    lnk = os.path.join(desk, LNK_NAME)
    ps = """
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut('%s')
$s.TargetPath = '%s'
$s.Arguments = '"%s"'
$s.WorkingDirectory = '%s'
$s.IconLocation = '%s'
$s.Description = '实时字幕（系统音频 GPU 识别）'
$s.WindowStyle = 1
$s.Save()
Write-Output ('OK ' + $s.TargetPath)
""" % (lnk, exe, runner, BASE, ICO)
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, text=True)
    print((r.stdout or "").strip() or (r.stderr or "").strip())
    print("快捷方式：%s" % lnk)
    return lnk


if __name__ == "__main__":
    build_icon()
    make_shortcut()
