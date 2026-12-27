"""同音語の専用モデル（safetensors）を、Koe で使う形（ONNX）に変換する。モデルを替えたときだけ使う。
8ビットにすると188MBになるが、選ぶ結果が変わった（100問中2問）ので、精度は落とさない。
uv run --no-project --python 3.12 --with torch==2.16.0 --with transformers==5.27.1 --with onnx --with onnxscript python tools/make_chooser.py"""
import sys
from pathlib import Path

import torch
from transformers import AutoModelForMaskedLM

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Koe/models/homophone-scorer"


class LogP(torch.nn.Module):
    """隠した場所の、知りたい語の出やすさだけを計算する。"""
    def __init__(self, m): super().__init__(); self.m = m

    def forward(self, input_ids, attention_mask, position, target):
        h = self.m.model(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        h = h.gather(1, position[:, None, None].expand(-1, 1, h.shape[-1])).squeeze(1)
        return self.m.decoder(self.m.head(h)).log_softmax(-1).gather(1, target[:, None]).squeeze(1)


m = LogP(AutoModelForMaskedLM.from_pretrained(SRC, local_files_only=True, dtype=torch.float32, attn_implementation="eager").eval())
ids = torch.randint(10, 5000, (3, 20)); args = (ids, torch.ones_like(ids), torch.tensor([3, 4, 5]), torch.tensor([7, 8, 9]))
R, L = torch.export.Dim("rows", min=1, max=256), torch.export.Dim("length", min=4, max=64)
torch.onnx.export(m, args, str(SRC / "chooser.onnx"), input_names=["input_ids", "attention_mask", "position", "target"], output_names=["logp"], dynamo=True, external_data=False, opset_version=20,
                  dynamic_shapes={"input_ids": {0: R, 1: L}, "attention_mask": {0: R, 1: L}, "position": {0: R}, "target": {0: R}})
print("できた", (SRC / "chooser.onnx").stat().st_size // 1_000_000, "MB")
