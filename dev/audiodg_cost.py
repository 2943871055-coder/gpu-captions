"""A/B：本程序开 loopback 采集（16k）与完全不采集时，audiodg 的 CPU 差多少。

audiodg 是受保护进程，OpenProcess 会被拒，所以用性能计数器
Win32_PerfFormattedData_PerfProc_Process 取 PercentProcessorTime
（该值是相对单核的百分比）在长窗口内取平均，抵消采样噪声。

输出纯 ASCII。
"""
import subprocess, time
import numpy as np
import soundcard as sc


def ps(cmd):
    try:
        return subprocess.check_output(["powershell", "-NoProfile", "-Command", cmd],
                                       text=True, timeout=40).strip()
    except Exception:
        return ""


def audiodg_pct():
    v = ps("(Get-CimInstance Win32_PerfFormattedData_PerfProc_Process | "
           "Where-Object {$_.Name -like 'audiodg*'} | "
           "Measure-Object -Property PercentProcessorTime -Average).Average")
    try:
        return float(v)
    except Exception:
        return -1.0


def sample_over(secs, collector, gap=1.0):
    vals = []
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < secs:
        vals.append(collector())
        time.sleep(gap)
    vals = [v for v in vals if v >= 0]
    return (float(np.mean(vals)) if vals else -1.0, len(vals))


def run_capture(sr, secs):
    spk = sc.default_speaker()
    mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
    bl = int(sr * 0.1)
    t0 = time.perf_counter()
    with mic.recorder(samplerate=sr, blocksize=bl) as r:
        while time.perf_counter() - t0 < secs:
            r.record(numframes=bl)


def main():
    print("audiodg CPU = % of one core (20s average per phase)\n")
    idle, n1 = sample_over(10, audiodg_pct)
    print("A) no capture at all        : %.1f%%  (n=%d)" % (idle, n1))

    for sr in (48000, 16000):
        base = audiodg_pct()
        import threading
        th = threading.Thread(target=run_capture, args=(sr, 14), daemon=True)
        th.start()
        time.sleep(2.0)
        avg, n = sample_over(10, audiodg_pct)
        th.join()
        print("B) loopback capture @%5d  : %.1f%%  (n=%d, delta vs idle %+.1f)"
              % (sr, avg, n, avg - idle))
        time.sleep(1.0)


if __name__ == "__main__":
    main()
