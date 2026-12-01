# -*- coding: utf-8 -*-
"""实时字幕启动器（桌面快捷方式指向本文件）。

分工：
    runner.py（监督进程）
     ├─ ui.py               字幕条界面（独立进程，不 import 引擎）
     └─ runner.py --engine  引擎进程
           ├─ 采集线程：soundcard loopback + silero VAD 判句
           └─ GPU 线程：DirectML 推理

性能铁律（本机实测，别改回去）
--------------------------------
1. DirectML 在一个会话里只有**第一个**编译出来的输入形状是快的（4.8s 窗约
   0.22s/次）。一旦出现第二种形状，之后**所有**推理都会退化到 0.9~1.2s，
   GPU 利用率只剩 14%、CPU 全程占满；试过 mem_pattern / ORT_PARALLEL /
   关图融合 / 关显存 arena 都绕不开。所以全局只允许一种形状 WIN_FRAMES。
2. LFR 帧移是 60ms，不是 10ms。旧代码把「1 秒 = 100 帧」，2 秒的预览窗被
   补到 200 帧（真实只有 34 帧），多算了 6 倍位置、注意力还是 O(T^2)，
   这是之前「CPU 吃得多、GPU 突发高峰」的主因。
3. 补静音要补波形，不要补特征零值（见 engine.run 注释）。
4. DML 等 fence 时默认在 CPU 自旋，已用 ep.dml.enable_cpu_sync_spinning=0 关掉。

于是：所有推理都是 4.8 秒窗。短句整句一次出；超过 4.8 秒的长句在停顿处切块，
逐块累加，预览只解码「还没定稿的那段尾巴」。
"""
import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
from collections import deque

BASE = r"D:\apps\GPUCaptions"
MODEL_FP16 = BASE + r"\model\model_fp16.onnx"     # 若存在则优先（实际已删）
MODEL_FP32 = BASE + r"\model\model.onnx"
TOKENS = BASE + r"\model\tokens.txt"
MVN = BASE + r"\model\am.mvn"
VAD_MODEL = BASE + r"\model\silero_vad.onnx"
LOG = BASE + r"\run.log"

SR = 16000
UI_PORT = 23315
MUTEX_NAME = "Local\\GPUCaptionsRealtime"

WIN_FRAMES = 80                 # 全局唯一输入形状；80 帧 * 60ms = 4.8s
WIN_SECONDS = WIN_FRAMES * 0.06

# 延迟相关参数：目标是「一开口就有字」。
# 实测 2 倍速 / 失真音频下 T=80 仍然最准，窗口不能压小，所以延迟只能从
# 「攒音频阈值」和「刷新间隔」里挤。单次推理 0.20s 是 GPU 实算时间
# （已核实：推理期间主线程 CPU 时间为 0），所以刷新频率 ≈ GPU 占空比。
#   0.4s 刷新 → 约 50% GPU 占空比；上限是持续 80% / 短时 95%，留足余量。
BLOCK_SECONDS = 0.1             # 采集块。record() 是阻塞的，块长就是「开口」到
                                # 「VAD 看到」的最坏等待，0.2s 块要多等 200ms。
PARTIAL_EVERY = 0.4             # 预览间隔（原 1.0s）
PARTIAL_MIN_SECONDS = 0.35      # 首字门槛：说 0.35s 就开始出字（原 1.2s）
END_SILENCE = 0.4               # 句末静音判据，越小定稿越快（原 0.45s）

UI_PROC = None
UI_EXE = None
_MUTEX = None


# ----------------------------------------------------------------- 基础工具
def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%m-%d %H:%M:%S] ") + str(msg) + "\n")
    except OSError:
        pass


def send(msg):
    try:
        s = socket.create_connection(("127.0.0.1", UI_PORT), timeout=2)
        s.sendall((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        s.close()
    except OSError:
        pass


def send_retry(msg, times=6, gap=0.4):
    """界面还没起来时也能把状态送到。"""
    for _ in range(times):
        send(msg)
        time.sleep(gap)


# ----------------------------------------------------------------- 控制通道
# UI 关闭字幕条时要「真正不占任何资源」：靠文件标记让引擎空转轮询是错的做法
# （慢一个块周期、崩溃会留脏标记）。这里直接用命名事件 + 进程退出：
#   UI 写 PAUSE_EVENT  -> 引擎采集循环立刻退出 -> 进程消失，GPU/采集/内存归零
# 监督进程看到「主动退出」的返回码就不再重启，等 UI 再次要求恢复时才拉起。
PAUSE_EVENT = "Local\\GPUCaptionsPause"
_EVENT_HANDLE = None


def _k32():
    """拿到声明好原型的 kernel32。

    必须显式声明 argtypes/restype：ctypes.windll 默认按 c_int 返回句柄，
    64 位下会被截断；字符串默认走 ANSI 版（OpenEventA），传 str 被编码成
    ANSI 去找 Unicode 创建的事件 → 恒返回 NULL、GetLastError=2。
    """
    from ctypes import wintypes

    k = ctypes.windll.kernel32
    k.CreateEventW.restype = wintypes.HANDLE
    k.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL,
                               wintypes.LPCWSTR]
    k.OpenEventW.restype = wintypes.HANDLE
    k.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.SetEvent.restype = wintypes.BOOL
    k.SetEvent.argtypes = [wintypes.HANDLE]
    k.ResetEvent.restype = wintypes.BOOL
    k.ResetEvent.argtypes = [wintypes.HANDLE]
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    return k


def _event():
    """取常驻事件句柄（本进程内只创建一次，永不关闭）。

    关键：命名内核对象在**最后一个句柄关闭时立即销毁**。之前每次用完就
    CloseHandle，对象随之消失，另一个进程 OpenEventW 必然拿到 NULL，
    表现为「暂停怎么设都不生效」。句柄随进程存活，进程一退对象自然没了，
    也就不会留下陈旧状态。
    """
    global _EVENT_HANDLE
    if _EVENT_HANDLE:
        return _EVENT_HANDLE
    k = _k32()
    h = k.CreateEventW(None, True, False, PAUSE_EVENT)
    if h:
        _EVENT_HANDLE = h
    return _EVENT_HANDLE


def set_pause(on):
    """置位/清除暂停事件（手动复位事件）。

    CreateEventW 的 bInitialState 只在**首次创建**时生效，事件已存在时忽略，
    所以一律显式 SetEvent/ResetEvent，否则只有第一次暂停能用。
    """
    h = _event()
    if not h:
        return
    k = _k32()
    if on:
        k.SetEvent(h)
    else:
        k.ResetEvent(h)


def pause_requested():
    """检查暂停事件是否被置位。

    WaitForSingleObject 需要 SYNCHRONIZE(0x00100000)，只请求
    EVENT_MODIFY_STATE(0x0002) 会打开成功但等待失败。
    """
    if _event():
        # 本进程已有句柄，直接等；省一次 OpenEventW
        return _k32().WaitForSingleObject(_EVENT_HANDLE, 0) == 0
    k = _k32()
    h = k.OpenEventW(0x00100002, False, PAUSE_EVENT)
    if not h:
        return False
    try:
        return k.WaitForSingleObject(h, 0) == 0
    finally:
        k.CloseHandle(h)


def pid_alive(pid):
    if not pid:
        return False
    STILL_ACTIVE = 259
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, int(pid))     # QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_ulong(0)
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


def acquire_single_instance():
    """命名互斥体：已经在跑就不再开第二份。"""
    global _MUTEX
    _MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)
    return ctypes.windll.kernel32.GetLastError() != 183      # ERROR_ALREADY_EXISTS


def ui_python():
    """优先用 pythonw.exe：不开黑色控制台窗口。"""
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        pyw = exe[:-len("python.exe")] + "pythonw.exe"
        if os.path.exists(pyw):
            return pyw
    return exe


# ----------------------------------------------------------------- 推理线程
class Worker(threading.Thread):
    """独占 ONNX session 的推理线程。

    line   ：一句里已经说满 4.8s 的块，按顺序识别并累加进当前行
    final  ：句末尾巴，拿到后把「已累加 + 尾巴」作为整句定稿发出去
    partial：当前行还没定稿的尾巴，只保留最新一份，正忙时来了新的就替换

    line / final 走同一条先进先出队列（顺序不能乱），partial 永远让路。
    """

    def __init__(self, rec):
        super().__init__(daemon=True, name="infer")
        self.rec = rec
        self.cv = threading.Condition()
        self.jobs = deque()          # (kind, pcm)，kind in {"line", "final"}
        self.partial = None
        self.line_text = ""          # 当前句已定稿部分的文字
        self.last_partial = ""
        self.busy = False
        self.stopped = False

    def submit_line(self, pcm):
        with self.cv:
            self.jobs.append(("line", pcm))
            self.partial = None
            self.cv.notify()

    def submit_final(self, pcm):
        with self.cv:
            self.jobs.append(("final", pcm))
            self.partial = None
            self.cv.notify()

    def submit_partial(self, pcm):
        with self.cv:
            self.partial = pcm            # 只留最新一份，绝不排队
            self.cv.notify()

    def stop(self):
        with self.cv:
            self.stopped = True
            self.cv.notify()

    def run(self):
        while True:
            with self.cv:
                while not (self.jobs or self.partial is not None or self.stopped):
                    self.cv.wait()
                if self.stopped:
                    return
                if self.jobs:
                    kind, pcm = self.jobs.popleft()
                else:
                    kind, pcm = "partial", self.partial
                    self.partial = None
                self.busy = True
            try:
                text = self.rec.run(pcm)
            except Exception:
                # session 被 DML 弄坏时不再强撑，退出引擎让监督进程重启
                log("推理异常，重启引擎：\n" + traceback.format_exc())
                send({"status": "识别异常，正在重启引擎…"})
                time.sleep(0.2)
                os._exit(3)
            finally:
                with self.cv:
                    self.busy = False

            if kind == "line":
                # 静默累加：下一次预览/定稿会把它一起显示出来，避免文字闪一下变短
                self.line_text += text
            elif kind == "final":
                full = self.line_text + text
                with self.cv:
                    self.line_text = ""
                    self.last_partial = ""
                if full:
                    send({"final": full})
                    log("定稿：%s" % full[:60])
            else:
                full = self.line_text + text
                if full and full != self.last_partial:
                    with self.cv:
                        self.last_partial = full
                    send({"partial": full})


# ----------------------------------------------------------------- 引擎
def normalize_gain(a, target_peak=0.25, min_peak=1e-4, max_gain=60.0):
    """把一块音频的电平拉到目标峰值，返回 (新音频, 增益)。

    **为什么必须在进 VAD 之前做**：silero VAD 和 SenseVoice 都是在正常录音
    电平上训练的。有线耳机这一路实测 peak 仅 0.002~0.007，只有无线耳机的
    1/100，直接喂进去：
        - VAD 判不出任何句子（实测 1x 判 2 句，1/100 判 0 句）
        - 模型即使被喂到也会吐乱码
    实测同样一段语音归一化到 0.25 后，1/333 的音量也能恢复判 2 句。

    只放大不缩小（本来够大声的不动，避免削顶失真）；peak 低于 min_peak
    视为真静音，保持原样，别把底噪放大成语音。
    """
    import numpy as np

    p = float(np.abs(a).max()) if len(a) else 0.0
    if p < min_peak or p >= target_peak:
        return a, 1.0
    g = min(target_peak / p, max_gain)
    return (a * g).astype(np.float32), g


def _frame_energy(a, w):
    """按 w 样本分帧的均值能量（尾部不足一帧的丢掉）。"""
    import numpy as np

    n = len(a) // w
    if n < 1:
        return np.zeros(0, dtype=np.float32)
    return np.abs(a[:n * w].reshape(n, w)).mean(axis=1)


def trim_lead(a, thresh=None):
    """去掉开头的静音。

    句间停顿里如果攒了 1~2 秒静音再开始新的一句，模型会把这段静音当成内容，
    在句首多吐一个字（实测出现「哎」「分别」）。按 20ms 帧找第一个有声位置。

    thresh=None 时按本段自己的能量分布定阈值（峰值的 8%）。原来是写死
    0.004，在低电平设备（有线耳机 peak≈0.003）上永远找不到「有声」位置，
    静音一刀都裁不掉，模型对着整段静音乱吐字。
    """
    import numpy as np

    if len(a) == 0:
        return a
    w = int(0.02 * SR)
    n = len(a) // w
    if n < 2:
        return a
    e = _frame_energy(a, w)
    if not len(e):
        return a
    if thresh is None:
        thresh = max(float(e.max()) * 0.08, 1e-7)
    hit = np.nonzero(e > thresh)[0]
    if not len(hit) or hit[0] == 0:
        return a
    return a[int(hit[0]) * w:]


def pick_cut(a, win, slack=0.6):
    """在 [win-slack, win] 里挑能量最低的 20ms 落刀，别把字切两半。"""
    import numpy as np

    lo = max(int(0.3 * SR), win - int(slack * SR))
    hi = min(len(a), win)
    w = int(0.02 * SR)
    n = (hi - lo) // w
    if n < 2:
        return hi
    e = np.abs(a[lo:lo + n * w].reshape(n, w)).mean(axis=1)
    return lo + int(e.argmin()) * w + w // 2


def device_rank(name):
    """给 loopback 设备名打优先级分（分越高越优先）。

    **不要用「此刻有没有声音」判断设备可用性**：启动那一刻往往还没开始
    放音，所有设备都是静音，探测必然全部失败，只能退回「列表第一个」，
    而那通常是内置扬声器（静音通道），一开机就抓错 —— 2026-11-15 09:19
    就是这么挂的，要等 90 秒静音检测才纠正。

    插拔耳机会让设备名本身变化（蓝牙 / 有线都是），所以按名称语义排序
    才是稳的：耳机类 > 其它 > 明确带「扬声器/Speaker」的内置输出。
    """
    n = (name or "").lower()
    head = 2 if any(k in n for k in ("耳机", "headphone", "headset", "耳麥",
                                     "耳麦")) else 0
    builtin = -2 if any(k in n for k in ("扬声器", "speaker")) else 0
    # 蓝牙 Hands-Free 是通话通道，音质差且常常是静音（实测 peak=0.0083，
    # 立体声 0.2421）。必须比内置扬声器还低，否则会抓上一路没声音的。
    hfp = -5 if any(k in n for k in ("hands-free", "hands free", "hfp")) else 0
    return head + builtin + hfp


def pick_loopback(prefer=None, probe_seconds=0.3):
    """挑一个 loopback 设备。

    排序：上次选中的 > 名称语义（耳机优先）> 默认设备 > 其余。
    只有在**当前确实有声音**时才用得着探测：探测到有声的设备可以直接
    插队提到最前面（说明它就是正在出声的那一路）。探测不到声音不做
    惩罚 —— 启动时没放音是常态，不是设备不可用。
    """
    import numpy as np
    import soundcard as sc

    try:
        speakers = [s.name for s in sc.all_speakers()]
    except Exception:
        speakers = []
    if not speakers:
        return None

    try:
        dflt = sc.default_speaker().name
    except Exception:
        dflt = None

    def sort_key(nm):
        return (-device_rank(nm), 0 if nm == dflt else 1, nm)

    order = sorted(speakers, key=sort_key)
    if prefer and prefer in order:
        order.remove(prefer)
        order.insert(0, prefer)

    # 有声音的设备插队（只是优化，不是判断可用性的依据）
    probe_n = int(SR * probe_seconds)
    sounding = []
    for name in order[:3]:
        try:
            mic = sc.get_microphone(id=str(name), include_loopback=True)
            with mic.recorder(samplerate=SR, blocksize=probe_n) as dev:
                peak = 0.0
                for _ in range(2):
                    d = dev.record(numframes=probe_n)
                    peak = max(peak, float(np.abs(np.asarray(
                        d, dtype=np.float32)).max()))
            if peak > 0.01:
                sounding.append(name)
        except Exception:
            continue
    if sounding:
        rest = [n for n in order if n not in sounding]
        return (sounding + rest)[0]

    return order[0] if order else None


def _speaker_names():
    """当前所有输出设备名（失败时返回空列表）。"""
    import soundcard as sc

    try:
        return [s.name for s in sc.all_speakers()]
    except Exception:
        return []


def device_revision():
    """设备列表 + 默认设备的指纹，用来发现「插上/拔掉耳机」。

    比轮询单一设备是否静音可靠得多：插耳机时列表立刻变化，
    没有任何音频播放也能检测到。
    """
    import soundcard as sc

    try:
        names = tuple(sorted(s.name for s in sc.all_speakers()))
    except Exception:
        return None
    try:
        dflt = sc.default_speaker().name
    except Exception:
        dflt = None
    return (names, dflt)


def device_blocks(ui_pid):
    """系统音频（WASAPI loopback）的固定小块，零驱动。

    record(numframes=N) 是阻塞调用，必须等 N 帧到齐才返回；所以块长就是
    「一句话已经说了多久、VAD 才第一次看到它」的上界，用 BLOCK_SECONDS。

    设备异常（蓝牙断开、设备切换）会让 recorder 抛 RuntimeError，例如
    `Error 0x100000001`。原来的写法没有捕获，整个采集循环直接崩，
    靠监督进程重启；重启后又可能选到静音设备。这里改成持续重连：
    出错就重新挑设备，永不把异常抛给上层。
    """
    import numpy as np
    import soundcard as sc

    block_len = max(160, int(SR * BLOCK_SECONDS))
    chosen = None
    silent_rounds = 0
    changed_rounds = 0
    # 设备插拔检测：每 2 秒对比一次设备列表 + 默认设备名。
    # 插上耳机时列表立刻多一项，不必等「静音 90 秒」才发现。
    REV_EVERY = int(2.0 / BLOCK_SECONDS)
    last_rev = None
    rounds = 0

    while pid_alive(ui_pid):
        name = pick_loopback(prefer=chosen)
        if not name:
            log("找不到可用 loopback 设备，2 秒后重试")
            time.sleep(2.0)
            continue
        if name != chosen:
            chosen = name
            log("loopback: " + str(name))
            send({"status": "正在监听：" + str(name)})
            silent_rounds = 0
        try:
            mic = sc.get_microphone(id=str(name), include_loopback=True)
            with mic.recorder(samplerate=SR, blocksize=block_len) as dev:
                while pid_alive(ui_pid):
                    data = dev.record(numframes=block_len)
                    if data.shape[1] > 1:
                        data = data.mean(axis=1, keepdims=True)
                    mono = data.reshape(-1).astype(np.float32)
                    if float(np.abs(mono).max()) < 1e-4:
                        silent_rounds += 1
                    else:
                        silent_rounds = 0
                    rounds += 1

                    # 一插上耳机就换过去（最多 2 秒延迟），别等 90 秒
                    if rounds % REV_EVERY == 0:
                        rev = device_revision()
                        if last_rev is None:
                            last_rev = rev
                        elif rev != last_rev:
                            last_rev = rev
                            log("检测到设备变化，重新挑选 loopback")
                            chosen = None
                            break
                        # 当前设备持续静音：**只有存在更优设备时**才换路。
                        # 语义排序已保证首次就选最优，若无条件「静音就换」
                        # 只会重开同一个设备（日志里 09:24:43 换路 → 09:24:45
                        # 又抓回同一副耳机），白丢 2 秒音频、还多一次 3.2s
                        # 模型加载的崩溃风险。所以这里只提示，不折腾。
                        if silent_rounds * BLOCK_SECONDS > 12:
                            better = [n for n in _speaker_names()
                                      if device_rank(n) > device_rank(name)]
                            if better:
                                log("当前设备静音 12 秒，换到更优设备 %s"
                                    % better[0])
                                chosen = None
                                silent_rounds = 0
                                break
                            silent_rounds = 0
                            send({"status":
                                  "没检测到声音，确认播放设备是「%s」" % name})
                    yield mono
        except Exception as e:
            log("采集异常（%r），1 秒后重连设备" % (e,))
            chosen = None
            time.sleep(1.0)


def capture_loop(worker, ui_pid, blocks=None, end_silence=END_SILENCE):
    """判句 + 派活。blocks 可注入（离线测试用），默认取系统音频。

    当前句从头到尾都留在 abuf 里；说满一个窗口就在**能量最低点**切一块送去
    识别（不是固定位置切，固定切会把字切两半，实测「io控制逻辑」被切成
    「哦控制逻辑」）。所以再长的一句话也不会一次性塞进 GPU，单次峰值恒定。
    """
    import numpy as np
    import sherpa_onnx

    send({"status": "正在监听系统音频…"})

    cfg = sherpa_onnx.VadModelConfig()
    cfg.silero_vad.model = VAD_MODEL
    cfg.silero_vad.threshold = 0.45
    cfg.silero_vad.min_silence_duration = end_silence
    cfg.silero_vad.min_speech_duration = 0.25
    cfg.sample_rate = SR
    vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=120)

    win_samples = int(round(WIN_SECONDS * SR))
    min_speech = int(PARTIAL_MIN_SECONDS * SR)

    abuf = np.zeros(0, dtype=np.float32)     # 当前句的音频（从上一句结束算起）
    sealed = False                           # 这一句是否已经切过块

    # 自适应静音判据。原来是写死的 0.004，那是在无线耳机上定的：
    # 同一段语音无线 peak=0.259、有线 peak=0.0032，差 100 倍，写死必然
    # 把有线设备判成「全程静音」，partial 一个都不发，只剩 final ——
    # 表现就是「换了耳机之后吐字慢很多」。这里改成跟本机噪声底走。
    #
    # 注意两点坑：
    #  1) 必须先剔掉「全零块」再估底。WASAPI loopback 没声音时吐的是精确
    #     0，零块占了 1/3，算进分位会把底噪估成 0。
    #  2) 绝对下限只能取 1e-6 这种量级。我一开始写了 1e-5，结果有线设备
    #     真实底噪是 6e-7，被这个下限顶掉了 16 倍，又变回「全判静音」。
    noise_floor = None       # 本底噪声（非零块均值的低分位）
    quiet_means = []         # 最近若干块的均值，用来估底
    gain_acc = []            # 归一化增益样本，写进心跳便于诊断设备电平

    def is_silent(block):
        """这块是不是静音（相对本机本底噪声判断）。"""
        m = float(np.abs(block).mean())
        if m <= 0.0:
            return True       # WASAPI 没声音时吐精确 0，一定是静音
        if noise_floor is None or noise_floor <= 0:
            # 暖机期还没估出底噪：不要拿写死的绝对阈值去挡，那等于又把
            # 音量当成常量（有线设备会被整段挡掉）。先放行，VAD 自己会判。
            return False
        return m < max(noise_floor * 3.0, 1e-6)

    worker.start()
    next_partial = time.time()
    last_beat = time.time()
    n_final = 0
    silent_secs = 0.0

    for pcm in (blocks if blocks is not None else device_blocks(ui_pid)):
        if blocks is None and not pid_alive(ui_pid):
            break
        # 设备切换的瞬间 record() 可能返回空数组；直接丢，别让它把引擎打死
        # （之前 np.abs(pcm).max() 对零长数组抛 ValueError，引擎崩了要重载模型 3.2s）
        if pcm is None or len(pcm) == 0:
            continue

        # ---- 电平归一化：必须在 VAD 之前 ---------------------------------
        # 有线耳机这一路只有无线耳机的 1/100 电平（peak 0.002 vs 0.259），
        # 直接喂 VAD 会一句都判不出来，也就几乎没有字幕。统一拉到目标峰值后，
        # 实测 1/333 的音量也能正常判句。增益顺带记录到日志，方便诊断设备。
        pcm, gain = normalize_gain(pcm)
        if gain > 1.0:
            gain_acc.append(gain)
            if len(gain_acc) > 400:
                del gain_acc[:200]

        # 关闭字幕条后要「不再占用任何资源」：这里立刻退出整个引擎进程，
        # 而不是留着空转轮询。GPU session、采集线程、内存随进程一起归零。
        if pause_requested():
            worker.stop()
            log("收到暂停请求，引擎退出")
            return 0

        # 更新本底噪声：只用**非零块**，取最近 20 秒的低分位。
        # 全零块是 WASAPI 没声音时的精确 0，算进去会把底噪估成 0。
        bm = float(np.abs(pcm).mean())
        if bm > 0.0:
            quiet_means.append(bm)
            if len(quiet_means) > 200:
                del quiet_means[:len(quiet_means) - 200]
        if len(quiet_means) >= 30:
            est = float(np.percentile(quiet_means, 10))
            noise_floor = max(1e-7, est)

        vad.accept_waveform(pcm)
        abuf = np.concatenate([abuf, pcm])

        # 记录「多久没收到任何声音」，用于在字幕条上提示设备静音
        if not is_silent(pcm):
            silent_secs = 0.0
        else:
            silent_secs += len(pcm) / SR

        # 句末：整句剩余的音频做定稿（前面切走的块已在 Worker 里累加好）。
        # 已经切过块时只能用 abuf 当尾巴，绝不能拿 seg_pcm（那是整句，会重复）。
        while not vad.empty():
            seg = vad.front
            seg_pcm = np.asarray(seg.samples, dtype=np.float32)   # pop 之前取
            vad.pop()
            audio = abuf
            if not sealed and len(seg_pcm) > len(audio):
                audio = seg_pcm
            audio = trim_lead(audio)
            if len(audio) >= int(0.15 * SR):
                worker.submit_final(np.ascontiguousarray(audio))
                n_final += 1
            abuf = np.zeros(0, dtype=np.float32)
            sealed = False
            next_partial = time.time() + 0.5

        # 说满一个窗口就切一块，单次 GPU 代价恒定，长句不涨峰
        if len(abuf) >= win_samples:
            if is_silent(abuf):
                abuf = np.zeros(0, dtype=np.float32)      # 纯静音，别浪费 GPU
            else:
                cut = pick_cut(abuf, win_samples)
                worker.submit_line(np.ascontiguousarray(trim_lead(abuf[:cut])))
                abuf = np.ascontiguousarray(abuf[cut:])
                sealed = True
                next_partial = time.time() + PARTIAL_EVERY

        now = time.time()
        if now - last_beat > 60:
            last_beat = now
            gm = ("%.1fx" % float(np.median(gain_acc))) if gain_acc else "无"
            log("运行中，已定稿 %d 句（本次运行最长静音 %.0fs，"
                "电平增益中位 %s）" % (n_final, silent_secs, gm))
            # 连续很久一点声音都收不到：多半是选错设备 / 系统音被静音了，
            # 直接在字幕条上提示，别让用户对着不动的字干等
            if silent_secs > 45:
                send({"status": "没检测到声音，检查输出设备是否在播放"})
                silent_secs = 0

        if now < next_partial or len(abuf) < min_speech:
            continue
        if is_silent(pcm):                # 静音不猜词（相对本底）
            continue
        next_partial = now + PARTIAL_EVERY
        worker.submit_partial(np.ascontiguousarray(trim_lead(abuf)))

    worker.stop()
    log("界面已关闭，引擎退出")


def engine_main(ui_pid):
    from engine import Recognizer

    send({"status": "正在加载 GPU 模型…"})
    t0 = time.time()
    model = MODEL_FP16 if os.path.exists(MODEL_FP16) else MODEL_FP32
    try:
        rec = Recognizer(model, TOKENS, MVN, threads=1,
                         provider="DmlExecutionProvider", frames=WIN_FRAMES)
        rec.warmup()            # 先把这唯一一种形状的图编译好
    except Exception as e:
        log("GPU 初始化失败：%r\n%s" % (e, traceback.format_exc()))
        send({"status": "GPU 初始化失败：%s" % e})
        return 2
    log("GPU(DirectML) 就绪 %.1fs，模型 %s，窗口 %.1fs"
        % (time.time() - t0, os.path.basename(model), WIN_SECONDS))
    send({"status": "监听中…"})
    capture_loop(Worker(rec), ui_pid)
    return 0


# ----------------------------------------------------------------- 监督进程
def start_ui():
    global UI_PROC
    UI_PROC = subprocess.Popen([UI_EXE, BASE + r"\ui.py"], cwd=BASE)
    log("UI 已启动 pid=%d" % UI_PROC.pid)


def ui_alive():
    return UI_PROC is not None and UI_PROC.poll() is None


def supervisor():
    global UI_EXE
    open(LOG, "w", encoding="utf-8").close()
    if not acquire_single_instance():
        log("已有实例在运行，本次退出")
        send_retry({"status": "字幕已在运行"}, times=3, gap=0.3)
        return

    UI_EXE = ui_python()
    start_ui()
    time.sleep(1.2)

    engine_py = ui_python()
    tries = 0
    while ui_alive():
        # 暂停中不拉引擎：进程根本不存在，才叫「不占任何资源」
        if pause_requested():
            if not ui_alive():
                break
            time.sleep(0.4)
            continue
        t0 = time.time()
        proc = subprocess.Popen([engine_py, os.path.abspath(__file__),
                                 "--engine", str(UI_PROC.pid)], cwd=BASE)
        log("引擎已启动 pid=%d" % proc.pid)
        while proc.poll() is None and ui_alive():
            time.sleep(0.4)
        if not ui_alive():
            if proc.poll() is None:
                proc.terminate()
            break
        # 主动暂停：不是崩溃，不计失败次数，直接回到循环顶等待恢复
        if pause_requested():
            log("引擎因暂停退出 code=0，等待界面恢复")
            continue
        # 引擎自己退出（崩溃或异常）：满 30 秒算一次有效运行，重新计数
        if time.time() - t0 > 30:
            tries = 0
        tries += 1
        log("引擎退出 code=%s（第 %d 次异常退出），2 秒后重启" % (proc.returncode, tries))
        send({"status": "识别引擎重启中（第 %d 次）…" % tries})
        time.sleep(2.0)
        if tries > 6:
            log("连续失败过多，停止重试")
            send({"status": "引擎反复失败，请查看 run.log"})
            break
    log("界面已关闭，监督进程退出")


if __name__ == "__main__":
    try:
        if "--engine" in sys.argv:
            idx = sys.argv.index("--engine")
            sys.exit(engine_main(int(sys.argv[idx + 1])))
        supervisor()
    except Exception:
        log(traceback.format_exc())
        raise
