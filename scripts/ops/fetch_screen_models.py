"""Download the screen's two models at their pinned revisions into SCREEN_MODEL_DIR (SPEC-005-R9).

The agent loads them with local files only, so a question never triggers a download, and a model
that is not here makes the screen refuse (fail closed). Run once: `make screen-models`.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

PINS = Path(__file__).resolve().parents[2] / "services/agent/thalam_agent/screen/models.json"
DEFAULT_DIR = Path(".models/screen")
ALLOW = ["*.json", "*.safetensors", "*.model", "*.txt"]


def fetch(target: Path, pins: dict[str, dict[str, str]]) -> list[Path]:
    got = []
    for name, pin in pins.items():
        if not re.fullmatch(r"[0-9a-f]{40}", pin["revision"]):
            raise SystemExit(f"{name}: pin a full commit in models.json first")
        # Weights, tokenizer and config only: the repos also hold ONNX, OpenVINO and TensorFlow
        # copies of the same model, which would triple the download.
        got.append(Path(snapshot_download(pin["repo"], revision=pin["revision"],
                                          local_dir=target / name, allow_patterns=ALLOW,
                                          ignore_patterns=["onnx/*", "openvino/*", "*.h5", "*.ot",
                                                           "pytorch_model.bin"])))
    return got


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR
    pins = json.loads(PINS.read_text(encoding="utf-8"))
    for path in fetch(target, pins):
        print(f"ok {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
