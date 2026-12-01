"""测 loopback 采集采样率对 Windows 实时音频引擎（audiodg）的影响。

假设：设备混音格式是 48kHz，如果按 16kHz 打开 loopback，audiodg 必须在
      实时音频线程里做重采样 —— 机器弱的时候就会丢数据（"data discontinuity"），
      人耳听到的就是破音。

做法：后台线程循环播 440Hz 正弦（保证一直有信号），主线程按指定采样率采集，
      统计：掉块数、块间隔抖动、discontinuity 警告数、audiodg CPU。
输出纯 ASCII。
"""
import sys, time, threading, warnings, subprocess
import numpy as np
import soundcard as sc


def esc(s):
    return s.encode("unicode_escape").decode()


def audiodg_cpu():
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "(Get-CimInstance Win32_PerfFormattedData_PerfProc_Process | "
             "Where-Object {$_.Name -like 'audiodg*'} | "
             "Measure-Object -Property PercentProcessorTime -Sum).Sum"],
            text=True, timeout=25).strip()
        return float(out or 0)
    except Exception:
        return -1.0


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
    time.sleep(0.4)

    bl = int(sr_cap * 0.1)
    zeros, gaps = 0, []
    peak_max = 0.0
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with mic.recorder(samplerate=sr_cap, blocksize=bl) as r:
            cpu_before = audiodg_cpu()
            t0 = prev = time.perf_counter()
            n = 0
            while time.perf_counter() - t0 < secs:
                a = r.record(numframes=bl)
                now = time.perf_counter()
                gaps.append(now - prev)
                prev = now
                n += 1
                pk = float(np.abs(a).max())
                peak_max = max(peak_max, pk)
                if pk == 0.0:
                    zeros += 1
            cpu_after = audiodg_cpu()
    stop.set()
    time.sleep(0.3)

    g = np.array(gaps[1:])
    discon = sum(1 for c in caught if "discontinuity" in str(c.message))
    return dict(sr=sr_cap, n=n, zeros=zeros, peak=peak_max,
                medgap=float(np.median(g)), maxgap=float(g.max()),
                overrun=int((g > 0.13).sum()), discon=discon,
                cpu=(cpu_before, cpu_after))


def main():
    print("playback device:", esc(sc.default_speaker().name)[:60])
    print("audiodg idle CPU%% =", audiodg_cpu())
    for sr in (48000, 16000, 44100):
        try:
            d = run(sr)
            print("sr=%5d blocks=%3d peak=%.4f zeros=%2d medgap=%.4f maxgap=%.4f "
                  "overrun=%d discontinuity=%d audiodgCPU=%s"
                  % (d["sr"], d["n"], d["peak"], d["zeros"], d["medgap"],
                     d["maxgap"], d["overrun"], d["discon"], d["cpu"]))
        except Exception as e:
            print("sr=%5d FAILED %s" % (sr, esc(str(e))[:150]))
        time.sleep(1.0)


if __name__ == "__main__":
    main()
