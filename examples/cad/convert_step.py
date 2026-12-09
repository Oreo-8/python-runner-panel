"""Convert a STEP file into a binary glTF file. Exit nonzero on failure."""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import cascadio
from step_assembly import assembly_input


def convert_step(source: Path, target: Path) -> None:
    if source.suffix.lower() not in {".stp", ".step"} or not source.is_file():
        raise ValueError("Expected an existing .stp or .step file")
    if target.suffix.lower() != ".glb":
        raise ValueError("Output must use the .glb extension")
    # Stage the result so a failed conversion cannot overwrite a prior preview.
    with TemporaryDirectory(dir=target.parent) as work:
        result = Path(work) / "model.glb"
        prepared = assembly_input(source, Path(work))
        cascadio.step_to_glb(str(prepared), str(result))
        with result.open("rb") as model:
            header = model.read(12)
            if (header[:8] != b"glTF\x02\x00\x00\x00"
                    or int.from_bytes(header[8:12], "little") != result.stat().st_size):
                raise ValueError("Converter returned an invalid GLB")
            length = int.from_bytes(model.read(4), "little")
            if model.read(4) != b"JSON":
                raise ValueError("Missing GLB scene description")
            scene = json.loads(model.read(length))
            if not any(mesh.get("primitives") for mesh in scene.get("meshes", [])):
                raise ValueError("STEP contains no renderable geometry")
        os.replace(result, target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    convert_step(args.source, args.target)
