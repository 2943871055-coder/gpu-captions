# -*- coding: utf-8 -*-
"""fp16 转换：数值敏感 / 不支持 fp16 的算子留 fp32，IO 留 fp32。"""
import os
import time

import onnx
from onnxruntime.transformers.float16 import convert_float_to_float16

BASE = r"D:\apps\GPUCaptions\model"
SRC = os.path.join(BASE, "model.onnx")
DST = os.path.join(BASE, "model_fp16.onnx")

# Range/Pow/CumSum 等没有 fp16 内核；Softmax/LayerNorm/Reduce 留 fp32 保精度
BLOCK = ["Range", "Pow", "CumSum", "Softmax", "LayerNormalization", "ReduceMean",
         "ReduceSum", "Sqrt", "Div", "Exp", "Log", "Erf", "Where", "NonZero",
         "TopK", "Resize", "Slice", "Gather", "GatherElements"]

t0 = time.time()
m = onnx.load(SRC)
m16 = convert_float_to_float16(m, keep_io_types=True, disable_shape_infer=True,
                               op_block_list=BLOCK)
onnx.save(m16, DST)
print("saved %.1fs size=%d" % (time.time() - t0, os.path.getsize(DST)))
