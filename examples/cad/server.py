"""Loopback-only conversion API."""
import io
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from time import monotonic

from flask import Flask, jsonify, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge

app = Flask(__name__)
MAX_FILE = 20 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE + 64 * 1024  # Multipart headers
CONVERTER = Path(__file__).with_name("convert_step.py").resolve()
SLOTS = BoundedSemaphore(2)


@app.errorhandler(RequestEntityTooLarge)
def too_large(_error=None):
    return jsonify(error="单个文件上限为 20 MiB。"), 413


@app.post("/api/convert")
def convert():
    part = request.files.get("file")
    if part is None or not part.filename:
        return jsonify(error="请选择一个 STEP 文件。"), 400
    suffix = Path(part.filename).suffix.lower()
    if suffix not in {".step", ".stp"}:
        return jsonify(error="请选择 .step 或 .stp 文件。"), 400
    if not SLOTS.acquire(blocking=False):
        return jsonify(error="转换器正忙，请稍后重新选择文件。"), 429
    try:
        with TemporaryDirectory(prefix="cascadio-") as work:
            source = Path(work) / ("source" + suffix)
            target = Path(work) / "preview.glb"
            part.save(source)
            size = source.stat().st_size
            if size > MAX_FILE:
                return too_large()
            if not size:
                return jsonify(error="文件为空，请重新选择。"), 400
            start = monotonic()
            try:
                result = subprocess.run(
                    [sys.executable, str(CONVERTER), str(source), str(target)],
                    cwd=work, timeout=120, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, check=False,
                )
            except subprocess.TimeoutExpired:
                return jsonify(error="转换超过 120 秒，请使用更小的模型重试。"), 504
            if result.returncode or not target.is_file():
                return jsonify(error="转换失败，请确认文件是包含三维几何的有效 STEP。"), 422
            # Keep only independent response bytes, so Windows can remove the temp files now.
            response = send_file(io.BytesIO(target.read_bytes()), mimetype="model/gltf-binary",
                                 download_name="preview.glb", conditional=False)
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Conversion-Ms"] = str(round((monotonic() - start) * 1000))
            return response
    finally:
        SLOTS.release()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5058, debug=False, use_reloader=False)
