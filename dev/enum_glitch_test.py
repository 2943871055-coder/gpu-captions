"""测「采集中周期性枚举音频设备」是否会让 Windows 音频引擎掉帧（= 人耳破音）。

背景：今天新加的 device_revision() 每 2 秒调一次 sc.all_speakers()，
      同时 loopback 采集一直在跑。设备枚举走 MediaFoundation，
      会短暂进入 audio engine 的共享状态 —— 如果它在实时线程里制造停顿，
      播放端就会听到咔哒/破音。

做法：后台线程持续播 440Hz（保证一直有信号），主线程按 16k 采集。
      A 段不枚举，B 段每 2 秒枚举，C 段每 0.5 秒枚举（放大效应）。
      统计每段：10ms 能量塌陷数、块间隔超限数、soundcard 的
      "data discontinuity" 警告数。

输出纯 ASCII。
"""
import time, threading, warnings
import numpy as np
import soundcard as sc


def esc(s):
    return s.encode("unicode_escape").decode()


def start_player():
    spk = sc.default_speaker()
    stop = threading.Event()

    def loop():
        t = np.arange(int(48000 * 0.5)) / 48000.0
        tone = (0.25 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
        stereo = np.column_stack([tone, tone])
        try:
            with spk.player(samplerate=48000, channels=2) as p:
                while not stop.is_set():
                    p.play(stereo)
        except Exception:
            pass

    th = threading.Thread(target=loop, daemon=True)
    th.start()
    time.sleep(0.5)
    return stop


def capture(secs, enum_every=None, sr=16000):
    mic = sc.get_microphone(id=str(sc.default_speaker().name), include_loopback=True)
    bl = int(sr * 0.1)
    chunks, gaps = [], []
    discon = 0
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with mic.recorder(samplerate=sr, blocksize=bl) as r:
            t0 = prev = time.perf_counter()
            i = 0
            while time.perf_counter() - t0 < secs:
                a = r.record(numframes=bl)
                now = time.perf_counter()
                gaps.append(now - prev)
                prev = now
                v = a[:, 0] if a.ndim > 1 else a
                chunks.append(np.array(v, dtype=np.float32))
                i += 1
                if enum_every and i % max(1, int(round(enum_every / 0.1))) == 0:
                    try:
                        sc.all_speakers()
                        sc.all_microphones(include_loopback=True)
                    except Exception:
                        pass
        discon = sum(1 for c in caught if "discontinuity" in str(c.message))
    return chunks, np.array(gaps[1:]), discon


def analyse(chunks, sr=16000):
    x = np.concatenate(chunks) if chunks else np.zeros(1, np.float32)
    win = int(sr * 0.01)
    n = len(x) // win
    if n < 3:
        return 0, 0.0
    e = np.array([float(np.abs(x[i * win:(i + 1) * win]).mean()) for i in range(n)])
    med = float(np.median(e))
    dropouts = int((e < max(med * 0.30, 1e-6)).sum())
    return dropouts, med


def main():
    print("capture 16k loopback while a 440Hz tone plays forever")
    print("phase            | 10ms-dropouts | median energy | maxgap | overrun | discon")
    stop = start_player()
    try:
        for label, every in (("A no-enum", None),
                             ("B enum-2s", 2.0),
                             ("C enum-0.5s", 0.5),
                             ("D no-enum(again)", None)):
            chunks, gaps, discon = capture(10.0, enum_every=every)
            drop, med = analyse(chunks)
            print("%-16s | %13d | %13.5f | %.4f | %7d | %6d"
                  % (label, drop, med, float(gaps.max()),
                     int((gaps > 0.13).sum()), discon))
    finally:
        stop.set()


if __name__ == "__main__":
    main()
