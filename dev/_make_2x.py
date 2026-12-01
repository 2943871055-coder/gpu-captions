# -*- coding: utf-8 -*-
"""临时诊断 18：用「真实 2 倍速」音频测（保持音高的变速，不是重采样）。

重采样会把音高拉高八度，那是额外的失真源，不等于播放器 2 倍速。
这里用 ffmpeg 的 atempo（保持音高）生成 2 倍速样本；如果没有 ffmpeg，
退化用「时间压缩 + 简单基频修正」的替代实现，并明确标注。
"""
import os
import shutil
import subprocess
import sys

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

import numpy as np

FFMPEG = shutil.which("ffmpeg")
print("ffmpeg:", FFMPEG or "（没有）", flush=True)

# 先用 TTS 造一段更接近课程讲解的音频存成 wav（不外放，只写文件）
WAV = os.path.join(BASE, "dev", "_2x.wav")
if not os.path.exists(WAV):
    import wave
    ps = (
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$s.Rate = 0;"
        "$s.SetOutputToWaveFile('%s');"
        "$s.Speak('在前面两节里我们讨论了总线和存储器的关系，"
        "这一部分组成了总线接口单元，也叫做BIU，"
        "另外一部分组成了执行单元，也叫做EU。');"
        "$s.Dispose();" % WAV.replace("\\", "\\\\")
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False)

import wave
with wave.open(WAV, "rb") as w:
    nch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
    raw = w.readframes(n)
data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
if nch > 1:
    data = data.reshape(-1, nch).mean(axis=1)
print("原始 %.2fs @ %dHz" % (len(data) / sr, sr), flush=True)


def atempo(wav_in, wav_out, factor=2.0):
    if not FFMPEG:
        return None
    cmd = [FFMPEG, "-y", "-v", "error", "-i", wav_in,
           "-filter:a", "atempo=%s" % factor, wav_out]
    subprocess.run(cmd, check=False)
    return wav_out if os.path.exists(wav_out) else None


def read_wav(p):
    with wave.open(p, "rb") as w:
        nch, sr, n = w.getnchannels(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    d = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if nch > 1:
        d = d.reshape(-1, nch).mean(axis=1)
    return d, sr


out2x = os.path.join(BASE, "dev", "_2x_fast.wav")
if atempo(WAV, out2x, 2.0):
    d2, sr2 = read_wav(out2x)
    print("2倍速 %.2fs" % (len(d2) / sr2), flush=True)
    np.save(os.path.join(BASE, "dev", "_fast.npy"), d2.astype(np.float32))
    np.save(os.path.join(BASE, "dev", "_norm.npy"), data.astype(np.float32))
    print("已保存 _norm.npy / _fast.npy", flush=True)
else:
    print("无 ffmpeg，无法生成保音高的 2 倍速样本", flush=True)
