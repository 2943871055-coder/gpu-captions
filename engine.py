# -*- coding: utf-8 -*-
"""GPU 识别引擎：loopback 采集 -> VAD -> fbank/LFR/CMVN -> DirectML 推理 -> 字幕管道

独立进程运行（onnxruntime DirectML 必须与 UI 进程隔离）。
字幕行通过 localhost socket 发给字幕条 UI。
"""
import json
import math
import socket
import sys
import threading
import time
import kaldi_native_fbank as knf
import numpy as np
import onnxruntime as ort
import sherpa_onnx
import soundcard as sc

SR = 16000
FRAME_SHIFT_S = 0.06        # LFR(窗 7 / 移 6) 之后，一帧覆盖 6*10ms = 60ms
WIN_FRAMES = 80             # 全局唯一输入形状：80 帧 = 4.8 秒


def parse_mvn(path):
    """解析 kaldi am.mvn: <AddShift> 后 <LearnRateCoef> 行为偏移，
    <Rescale> 后 <LearnRateCoef> 行为缩放系数。"""
    shift = var = None
    cur = None
    buf = []

    def take(cur, buf):
        vals = np.array([float(x) for x in buf], dtype=np.float32)
        return vals

    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("<AddShift>"):
                cur = "shift"
            elif line.startswith("<Rescale>"):
                cur = "var"
            elif cur and "<LearnRateCoef>" in line:
                buf = []
                body = line.split("[", 1)
                if len(body) == 2:
                    rest = body[1].split("]", 1)
                    buf.extend(rest[0].split())
                    if len(rest) == 2:
                        vals = take(cur, buf)
                        if cur == "shift":
                            shift = vals
                        else:
                            var = vals
                        cur = None
            elif cur:
                rest = line.split("]", 1)
                buf.extend(rest[0].split())
                if len(rest) == 2:
                    vals = take(cur, buf)
                    if cur == "shift":
                        shift = vals
                    else:
                        var = vals
                    cur = None
    return shift, var


class Recognizer:
    def __init__(self, model_path, tokens_path, mvn_path, threads=2,
                 provider="DmlExecutionProvider", frames=WIN_FRAMES):
        self.frames = int(frames)
        self.shift, self.var = parse_mvn(mvn_path)
        self.tokens = {}
        self.token_id = {}
        with open(tokens_path, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split(" ")
                if len(parts) >= 2:
                    self.tokens[int(parts[1])] = parts[0]
                    self.token_id[parts[0]] = int(parts[1])
        # funasr-onnx 官方映射: zh->3, withitn->14, woitn->15
        self.lang_id = np.array([3], dtype=np.int32)
        self.itn_id = np.array([15], dtype=np.int32)
        so = ort.SessionOptions()
        so.log_severity_level = 3
        so.enable_mem_pattern = False      # DirectML 下更稳
        so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        so.intra_op_num_threads = int(threads)
        so.inter_op_num_threads = 1
        # 关掉线程自旋：默认 ort 空闲时线程还在空转，任务管理器里 CPU 一直很高
        for k, v in (("session.intra_op.allow_spinning", "0"),
                     ("session.inter_op.allow_spinning", "0"),
                     # DirectML 等 GPU fence 时默认在 CPU 上自旋，GPU 忙着算的这一整段
                     # 时间 CPU 都被占满。关掉后 GPU 计算期间 CPU 基本不动。
                     ("ep.dml.enable_cpu_sync_spinning", "0")):
            try:
                so.add_session_config_entry(k, v)
            except Exception:
                pass
        providers = [provider] if provider != "CPUExecutionProvider" else [
            "CPUExecutionProvider"]
        self.sess = ort.InferenceSession(model_path, so, providers=providers)
        inp = self.sess.get_inputs()[0].name
        self.in_len = self.sess.get_inputs()[1].name
        self.inp = inp

    def fbank_lfr(self, pcm16k):
        """pcm float32 [-1,1] -> kaldi fbank80 -> LFR(7帧拼接, 帧移6) -> [T,560]"""
        opts = knf.FbankOptions()
        opts.frame_opts.dither = 0.0
        opts.frame_opts.samp_freq = 16000
        opts.frame_opts.frame_shift_ms = 10.0
        opts.frame_opts.frame_length_ms = 25.0
        opts.frame_opts.snip_edges = True
        opts.mel_opts.num_bins = 80
        fb = knf.OnlineFbank(opts)
        fb.accept_waveform(16000, (pcm16k * 32768).astype(np.float32))
        fb.input_finished()
        T = fb.num_frames_ready
        if T <= 0:
            return None
        f = np.stack([fb.get_frame(i) for i in range(T)]).astype(np.float32)
        # LFR: 窗 7 帧、移 6 帧，尾部复制末帧补齐
        idx = (np.arange(0, T, 6)[:, None] + np.arange(7)[None, :])
        idx = np.clip(idx, 0, T - 1)
        lfr = f[idx].reshape(-1, 560)
        return lfr

    def normalize(self, lfr):
        return (lfr + self.shift[None, :]) * self.var[None, :]

    def decode(self, logits):
        ids = np.argmax(logits, axis=-1)
        out = []
        prev = -1
        for i in ids:
            i = int(i)
            if i != prev and i != 0:
                tok = self.tokens.get(i, "")
                if tok and not tok.startswith("<|") and tok != "<unk>":
                    out.append(tok)
            prev = i
        text = "".join(out)
        # SentencePiece 的 ▁ 代表词间空格：中文直接去掉，其他语言换成空格
        if any("\u4e00" <= ch <= "\u9fff" for ch in text):
            text = text.replace("▁", "")
        else:
            text = text.replace("▁", " ").strip()
        return text

    def run(self, pcm16k, frames=None):
        """返回识别文本（空字符串表示无语音内容）。

        frames: 输入固定成这么多 LFR 帧（不足补静音、超出取尾部）。全局只用
        一种形状（WIN_FRAMES=80 → 4.8s），原因见 runner.py 顶部：DirectML 在
        同一会话里只有第一个形状是快的，第二种形状一来所有推理都退化 4~5 倍。

        补齐方式是**补波形静音**再算 fbank，而不是把特征矩阵补零：零特征经过
        CMVN 后并不是「静音」，模型会把它当成有内容的帧，短句会多吐字
        （实测 1.5s 片段补零到 4.8s 会多认出一个字）。补静音后短句/T=40/T=80
        三种情况结果一致。

        关键约束：x_length 必须等于实际喂进去的帧数（含补的静音）。若报真实
        帧数，模型里 encoder 的 self_attn/Where 会拿到掩码长度与张量长度不一致
        的输入，DirectML 抛 E_INVALIDARG，pythonw 下表现为进程直接消失。
        """
        T = int(frames or self.frames)
        need = int(round(T * FRAME_SHIFT_S * SR))
        a = np.asarray(pcm16k, dtype=np.float32).reshape(-1)
        if a.shape[0] < need:
            a = np.concatenate([a, np.zeros(need - a.shape[0], dtype=np.float32)])
        else:
            a = a[-need:]
        lfr = self.fbank_lfr(a)
        if lfr is None:
            return ""
        x = self.normalize(lfr)
        if x.shape[0] < T:                     # 极短音频：用首帧填满
            x = np.vstack([np.repeat(x[:1], T - x.shape[0], axis=0), x])
        else:
            x = x[-T:]
        x = x[None, ...]
        n = np.array([x.shape[1]], dtype=np.int32)
        logits = self.sess.run(None, {
            self.inp: x, self.in_len: n,
            "language": self.lang_id, "text_norm": self.itn_id,
        })[0]
        return self.decode(logits[0])

    def warmup(self):
        """启动时把这个形状的图编译掉，避免第一句字幕卡 0.7~1.0 秒。"""
        need = int(round(self.frames * FRAME_SHIFT_S * SR))
        self.run(np.zeros(need, dtype=np.float32))

