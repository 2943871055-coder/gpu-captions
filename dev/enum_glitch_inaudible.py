"""验证「采集中周期性枚举音频设备」是否是破音的来源。

用 19 kHz 正弦（成年人基本听不见，且设备原生 48k 支持）做测试信号，
避免干扰用户听课。采集用 48k（原生格式）以排除重采样因素。

四段对照：
  A 不枚举      B 每 2 秒枚举      C 每 0.5 秒枚举      D 不枚举（回归）

判定：
  - 10ms 能量塌陷（应恒为 0，正弦不该有静音）
  - 块间隔超限（> 130ms 说明采集线程被卡住）
  - soundcard "data discontinuity" 警告数
输出纯 ASCII。
"""
import time, threading, warnings
import numpy as np
import soundcard as sc

TONE_HZ = 19000.0     # 人耳听不见
AMP = 0.15


def esc(s):
    return s.encode("unicode_escape").decode()


def start_player():
    spk = sc.default_speaker()
    stop = threading.Event()

    def loop():
        t = np.arange(int(48000 * 0.5)) / 48000.0
        tone = (AMP * np.sin(2 * np.pi * TONE_HZ * t)).astype(np.float32)
        stereo = np.column_stack([tone, tone])
        try:
            with spk.player(samplerate=48000, channels=2) as p:
                while not stop.is_set():
                    p.play(stereo)
        except Exception as e:
            print("player died:", esc(str(e))[:100])

    threading.Thread(target=loop, daemon=True).start()
    time.sleep(0.5)
    return stop


def capture(secs, enum_every=None, sr=48000):
    mic = sc.get_microphone(id=str(sc.default_speaker().name), include_loopback=True)
    bl = int(sr * 0.1)
    chunks, gaps = [], []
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


def analyse(chunks, sr=48000):
    x = np.concatenate(chunks) if chunks else np.zeros(1, np.float32)
    win = int(sr * 0.01)
    n = len(x) // win
    if n < 3:
        return 0, 0.0
    e = np.array([float(np.abs(x[i * win:(i + 1) * win]).mean()) for i in range(n)])
    med = float(np.median(e))
    return int((e < max(med * 0.30, 1e-7)).sum()), med


def main():
    print("tone=19kHz (inaudible)  capture=48k native")
    print("phase           | drop10ms | medianE | maxgap | over130ms | discon")
    stop = start_player()
    try:
        for label, every in (("A no-enum", None),
                             ("B enum-2s", 2.0),
                             ("C enum-0.5s", 0.5),
                             ("D no-enum", None)):
            chunks, gaps, discon = capture(10.0, enum_every=every)
            drop, med = analyse(chunks)
            print("%-15s | %8d | %.6f | %.4f | %9d | %6d"
                  % (label, drop, med, float(gaps.max()),
                     int((gaps > 0.13).sum()), discon))
    finally:
        stop.set()


if __name__ == "__main__":
    main()
