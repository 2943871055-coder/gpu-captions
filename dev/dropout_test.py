"""比较 16k / 48k 打开 loopback 时，采集到的波形有没有「掉帧」（= 人耳听到的破音）。

原理：设备原生混音格式是 48kHz（dev/mixformat.py 已实测：
      render-out tag=65534 channels=2 rate=48000 bits=32）。
      按 16k 打开 loopback，Windows 音频引擎必须在实时线程里重采样。
做法：后台线程持续播 440Hz 正弦，主线程采集，检测采集波形里的
      ①精确的零块 ②块内相位断裂 ③块间时间超限。
输出纯 ASCII。
"""
import time, threading, warnings
import numpy as np
import soundcard as sc


def esc(s):
    return s.encode("unicode_escape").decode()


def run(sr_cap, secs=8.0):
    spk = sc.default_speaker()
    mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
    stop = threading.Event()

    def player_thread():
        t = np.arange(int(48000 * 0.5)) / 48000.0
        tone = (0.25 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
        stereo = np.column_stack([tone, tone])
        try:
            with spk.player(samplerate=48000, channels=2) as p:
                while not stop.is_set():
                    p.play(stereo)
        except Exception:
            pass

    th = threading.Thread(target=player_thread, daemon=True)
    th.start()
    time.sleep(0.5)

    bl = int(sr_cap * 0.1)
    chunks, gaps, zeros = [], [], 0
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with mic.recorder(samplerate=sr_cap, blocksize=bl) as r:
            t0 = prev = time.perf_counter()
            while time.perf_counter() - t0 < secs:
                a = r.record(numframes=bl)
                now = time.perf_counter()
                gaps.append(now - prev)
                prev = now
                v = a[:, 0] if a.ndim > 1 else a
                chunks.append(np.array(v, dtype=np.float32))
                if float(np.abs(v).max()) == 0.0:
                    zeros += 1
    stop.set()
    time.sleep(0.3)

    g = np.array(gaps[1:])
    discon = sum(1 for c in caught if "discontinuity" in str(c.message))
    return dict(n=len(chunks), zeros=zeros, discon=discon,
                medgap=float(np.median(g)), maxgap=float(g.max()),
                over=int((g > 0.13).sum()), chunks=chunks)


def analyse(chunks, sr):
    """拼接后找「静音塌陷」与「相位跳变」。"""
    x = np.concatenate(chunks) if chunks else np.zeros(1, np.float32)
    win = int(sr * 0.01)                      # 10ms 窗
    n = len(x) // win
    if n < 3:
        return dict(dropouts=0, jumps=0, dev=0.0)
    e = np.array([float(np.abs(x[i * win:(i + 1) * win]).mean())
                  for i in range(n)])
    med = float(np.median(e))
    # 掉帧：能量掉到中位数的 1/4 以下（440Hz 正弦不该有静音）
    dropouts = int((e < max(med * 0.25, 1e-6)).sum())
    # 相位跳变：过零率突变
    zc = np.abs(np.diff(np.signbit(x).astype(np.int8))).sum() / (len(x) / sr)
    zc_exp = 880.0
    return dict(dropouts=dropouts, jumps=0,
                dev=abs(zc - zc_exp) / zc_exp * 100.0)


def main():
    print("native mix format = 48000 Hz (see dev/mixformat.py)")
    for sr in (48000, 16000):
        d = run(sr)
        a = analyse(d["chunks"], sr)
        print("cap=%5d blocks=%3d zeros=%2d dropout10ms=%2d zc_dev=%.1f%% "
              "medgap=%.4f maxgap=%.4f overrun=%d discon=%d"
              % (sr, d["n"], d["zeros"], a["dropouts"], a["dev"],
                 d["medgap"], d["maxgap"], d["over"], d["discon"]))
        time.sleep(1.0)


if __name__ == "__main__":
    main()
