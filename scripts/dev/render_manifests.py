"""Write what the clusters would apply to a folder, ready for a schema check (SPEC-015-R11).

Each folder with a `kustomization.yaml` is built as Flux builds it, the check pods are copied and
the chart is rendered. Standard library only: the CI job runs it with the runner's own Python.

    python scripts/dev/render_manifests.py OUTPUT_FOLDER
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

# A stand-in: the chart refuses to render without a digest, and no kind depends on which one.
DIGEST = "sha256:" + "0" * 64


def _run(*args: str) -> str:
    program = shutil.which(args[0])
    if program is None:
        raise SystemExit(f"FAIL: {args[0]} is not installed")
    done = subprocess.run([program, *args[1:]], capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"FAIL: {' '.join(args[:3])}: {done.stderr.strip()}")
    return done.stdout


def render(root: Path, out: Path) -> None:
    deploy = root / "deploy"
    # `make promote` writes prod's source and release. Until then prod's folders cannot be built,
    # so the files they already hold are checked one by one.
    promoted = (deploy / "apps" / "prod" / "release.yaml").exists()
    out.mkdir(parents=True, exist_ok=True)

    def write(source: Path, text: str) -> None:
        name = "-".join(source.relative_to(root).with_suffix("").parts)
        (out / f"{name}.yaml").write_text(text, encoding="utf-8")

    for marker in sorted(deploy.rglob("kustomization.yaml")):
        folder = marker.parent
        if folder.name == "prod" and not promoted:
            for plain in sorted(folder.glob("*.yaml")):
                if plain != marker:
                    write(plain, plain.read_text(encoding="utf-8"))
            continue
        write(folder, _run("kubectl", "kustomize", str(folder)))
    for pod in sorted((deploy / "platform" / "checks").glob("*.yaml")):
        write(pod, pod.read_text(encoding="utf-8"))
    if (deploy / "chart").is_dir():
        chart = str(deploy / "chart")
        text = _run("helm", "template", "thalam", chart, "--set", f"image.digest={DIGEST}")
        write(deploy / "chart", text)


if __name__ == "__main__":
    render(Path(__file__).resolve().parents[2], Path(sys.argv[1]))
