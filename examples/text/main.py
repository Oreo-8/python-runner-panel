import argparse
import os
from pathlib import Path
import time

parser = argparse.ArgumentParser()
parser.add_argument("--prefix", default="处理完成")
parser.add_argument("--delay", type=int, default=0)
options = parser.parse_args()
inputs = Path(os.environ["RUN_INPUT_DIR"])
output = Path(os.environ["RUN_OUTPUT_DIR"]) / "result.txt"
print("开始处理文本", flush=True)
time.sleep(max(0, options.delay))
with output.open("w", encoding="utf-8") as stream:
    for source in sorted(inputs.iterdir()):
        stream.write(f"{options.prefix} · {source.name}\n")
        stream.write(source.read_text(encoding="utf-8") + "\n")
    if not any(inputs.iterdir()):
        stream.write(options.prefix + "\n")
print("已生成 result.txt", flush=True)
